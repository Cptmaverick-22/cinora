"""App Updater: checks GitHub Releases for newer versions OR modified same-version assets.

Uses Python stdlib only (no new pip dependencies). Offline-first: never contacts
the network unless the user clicks Check for Updates or explicitly enables
startup update checks in Settings.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from cinora.config import APP_VERSION, GITHUB_REPO
from cinora.database.repositories import SettingsRepository

log = logging.getLogger(__name__)

RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
ALLOWED_HOSTS = frozenset(
    {
        "github.com",
        "api.github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
    }
)
REQUEST_TIMEOUT_SECONDS = 15
DOWNLOAD_CHUNK_SIZE = 128 * 1024
_BUILD_TIME_SLACK_SECONDS = 300  # 5 min slack for CI packaging delay

SETTING_INSTALLED_FP = "update_installed_fingerprint"
SETTING_PENDING_FP = "update_pending_fingerprint"
SETTING_CHECK_ON_STARTUP = "check_updates_on_startup"
SETTING_LAST_CHECKED = "update_last_checked"

_SHA256_RE = re.compile(r"SHA-256[*:\s`]*([0-9a-fA-F]{64})")
_COMMIT_RE = re.compile(r"Commit[*:\s`]*([0-9a-fA-F]{7,40})")
_BUILT_RE = re.compile(r"Built[*:\s`]*([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:+-]+Z?)")
_VER_PART_RE = re.compile(r"\d+")


class UpdateError(Exception):
    """Raised when update lookup, download, or verification fails."""


class UpdateCancelled(Exception):
    """Raised when a download is cancelled by the user."""


class UpdateStatus(str, Enum):
    UP_TO_DATE = "UP_TO_DATE"
    UPDATE_AVAILABLE = "UPDATE_AVAILABLE"
    ASSET_UPDATED = "ASSET_UPDATED"


@dataclass(frozen=True)
class BuildInfo:
    version: str
    commit_sha: str | None = None
    built_at: str | None = None


@dataclass(frozen=True)
class ReleaseAssetInfo:
    release_id: int
    tag_name: str
    version: str
    html_url: str
    release_notes: str
    published_at: str
    asset_id: int
    asset_name: str
    asset_size: int
    asset_updated_at: str
    download_url: str
    sha256: str | None = None
    commit_sha: str | None = None
    built_at: str | None = None

    def to_fingerprint(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "release_id": self.release_id,
            "asset_id": self.asset_id,
            "asset_name": self.asset_name,
            "asset_size": self.asset_size,
            "asset_updated_at": self.asset_updated_at,
            "sha256": self.sha256,
            "commit_sha": self.commit_sha,
            "built_at": self.built_at,
        }


@dataclass(frozen=True)
class UpdateCheckResult:
    status: UpdateStatus
    current_version: str
    latest: ReleaseAssetInfo | None = None
    reason: str = ""

    @property
    def has_update(self) -> bool:
        return self.status in (UpdateStatus.UPDATE_AVAILABLE, UpdateStatus.ASSET_UPDATED)


def parse_version(text: str) -> tuple[int, ...]:
    """Parse 'v2.1.0' / '2.1.0' into a comparable integer tuple."""
    cleaned = text.strip().lstrip("vV")
    nums = [int(m.group(0)) for m in _VER_PART_RE.finditer(cleaned.split("-")[0])]
    if not nums:
        return (0, 0, 0)
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:4])


def _parse_iso_utc(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        norm = text.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(norm)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _extract_sha256(asset: dict[str, Any], body: str) -> str | None:
    digest = asset.get("digest")
    if isinstance(digest, str) and digest.lower().startswith("sha256:"):
        candidate = digest.split(":", 1)[1].strip().lower()
        if len(candidate) == 64 and all(c in "0123456789abcdef" for c in candidate):
            return candidate
    match = _SHA256_RE.search(body or "")
    return match.group(1).lower() if match else None


def _extract_regex(pattern: re.Pattern[str], body: str) -> str | None:
    match = pattern.search(body or "")
    return match.group(1).strip() if match else None


def load_local_build_info() -> BuildInfo:
    """Read optional resources/build_info.json stamped during CI/release builds."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
    for rel in ("resources/build_info.json", "src/cinora/build_info.json"):
        path = base / rel
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return BuildInfo(
                    version=str(data.get("version") or APP_VERSION),
                    commit_sha=str(data["commit_sha"]) if data.get("commit_sha") else None,
                    built_at=str(data["built_at"]) if data.get("built_at") else None,
                )
        except (OSError, ValueError, TypeError):
            log.debug("Ignoring unreadable build_info.json at %s", path)
    return BuildInfo(version=APP_VERSION)


def read_fingerprint(settings: SettingsRepository, key: str) -> dict[str, Any] | None:
    raw = settings.get(key)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except (ValueError, TypeError):
        return None


def save_fingerprint(settings: SettingsRepository, key: str, fp: dict[str, Any]) -> None:
    settings.set(key, json.dumps(fp, sort_keys=True))


def promote_pending_fingerprint(settings: SettingsRepository, current_version: str = APP_VERSION) -> bool:
    """Promote downloaded update fingerprint to installed after an upgrade restart."""
    pending = read_fingerprint(settings, SETTING_PENDING_FP)
    if not pending:
        return False
    pending_ver = str(pending.get("version", ""))
    if parse_version(pending_ver) == parse_version(current_version):
        save_fingerprint(settings, SETTING_INSTALLED_FP, pending)
        settings.set(SETTING_PENDING_FP, "")
        return True
    return False


def _validate_https_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() != "https":
        raise UpdateError(f"Refusing non-HTTPS update URL: {parsed.scheme}")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise UpdateError(f"Refusing unexpected update host: {host}")


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_https_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_url(url: str, *, accept: str = "application/octet-stream"):
    _validate_https_url(url)
    req = urllib.request.Request(
        url,
        headers={
            "Accept": accept,
            "User-Agent": f"Cinora/{APP_VERSION}",
        },
    )
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    return opener.open(req, timeout=REQUEST_TIMEOUT_SECONDS)


def _pick_installer_asset(assets: list[dict[str, Any]]) -> dict[str, Any] | None:
    preferred = [
        a
        for a in assets
        if isinstance(a, dict)
        and isinstance(a.get("name"), str)
        and a["name"].lower().startswith("cinora-setup")
        and a["name"].lower().endswith(".exe")
    ]
    if preferred:
        return preferred[0]
    fallback = [
        a
        for a in assets
        if isinstance(a, dict)
        and isinstance(a.get("name"), str)
        and "setup" in a["name"].lower()
        and a["name"].lower().endswith(".exe")
    ]
    return fallback[0] if fallback else None


def parse_release_payload(payload: dict[str, Any]) -> ReleaseAssetInfo:
    """Extract normalized ReleaseAssetInfo from GitHub /releases/latest JSON."""
    tag = str(payload.get("tag_name") or "").strip()
    if not tag:
        raise UpdateError("Release response did not include a tag name.")
    version = tag.lstrip("vV")
    assets = payload.get("assets")
    if not isinstance(assets, list):
        raise UpdateError("Release response did not include assets.")
    chosen = _pick_installer_asset(assets)
    if chosen is None:
        raise UpdateError(f"Release {tag} does not include a Cinora-Setup installer asset.")

    download_url = str(chosen.get("browser_download_url") or "")
    _validate_https_url(download_url)
    body = str(payload.get("body") or "")

    return ReleaseAssetInfo(
        release_id=int(payload.get("id") or 0),
        tag_name=tag,
        version=version,
        html_url=str(payload.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases"),
        release_notes=body,
        published_at=str(payload.get("published_at") or ""),
        asset_id=int(chosen.get("id") or 0),
        asset_name=Path(str(chosen.get("name"))).name,
        asset_size=int(chosen.get("size") or 0),
        asset_updated_at=str(chosen.get("updated_at") or ""),
        download_url=download_url,
        sha256=_extract_sha256(chosen, body),
        commit_sha=_extract_regex(_COMMIT_RE, body),
        built_at=_extract_regex(_BUILT_RE, body),
    )


def compare_release(
    current_version: str,
    latest: ReleaseAssetInfo,
    *,
    local_build: BuildInfo | None = None,
    installed_fingerprint: dict[str, Any] | None = None,
) -> UpdateCheckResult:
    """Compare local version + build/fingerprint against the latest GitHub release."""
    cur_tuple = parse_version(current_version)
    rem_tuple = parse_version(latest.version)

    if rem_tuple > cur_tuple:
        return UpdateCheckResult(
            UpdateStatus.UPDATE_AVAILABLE,
            current_version,
            latest,
            f"Cinora v{latest.version} is available.",
        )

    if rem_tuple < cur_tuple:
        return UpdateCheckResult(
            UpdateStatus.UP_TO_DATE,
            current_version,
            latest,
            f"You are ahead of the latest published release (v{latest.version}).",
        )

    # Same version: detect modified/rebuilt assets using fingerprint & build metadata.
    if installed_fingerprint and parse_version(str(installed_fingerprint.get("version", ""))) == cur_tuple:
        stored_sha = installed_fingerprint.get("sha256")
        if latest.sha256 and stored_sha and latest.sha256.lower() != str(stored_sha).lower():
            return UpdateCheckResult(
                UpdateStatus.ASSET_UPDATED,
                current_version,
                latest,
                f"Updated installer checksum detected for v{latest.version}.",
            )
        if installed_fingerprint.get("asset_id") and latest.asset_id and int(installed_fingerprint["asset_id"]) != latest.asset_id:
            return UpdateCheckResult(
                UpdateStatus.ASSET_UPDATED,
                current_version,
                latest,
                f"Release installer was replaced for v{latest.version}.",
            )
        if installed_fingerprint.get("asset_updated_at") and latest.asset_updated_at and str(installed_fingerprint["asset_updated_at"]) != latest.asset_updated_at:
            return UpdateCheckResult(
                UpdateStatus.ASSET_UPDATED,
                current_version,
                latest,
                f"Modified release asset uploaded for v{latest.version}.",
            )
        if installed_fingerprint.get("asset_size") and latest.asset_size and int(installed_fingerprint["asset_size"]) != latest.asset_size:
            return UpdateCheckResult(
                UpdateStatus.ASSET_UPDATED,
                current_version,
                latest,
                f"Release installer size changed for v{latest.version}.",
            )
        if installed_fingerprint.get("release_id") and latest.release_id and int(installed_fingerprint["release_id"]) != latest.release_id:
            return UpdateCheckResult(
                UpdateStatus.ASSET_UPDATED,
                current_version,
                latest,
                f"Release v{latest.version} was republished with updated assets.",
            )
        return UpdateCheckResult(
            UpdateStatus.UP_TO_DATE,
            current_version,
            latest,
            f"Cinora v{current_version} is up to date.",
        )

    # First check without a saved fingerprint for this version: check stamped build_info.
    if local_build is not None:
        if local_build.commit_sha and latest.commit_sha:
            loc_c = local_build.commit_sha.lower()
            rem_c = latest.commit_sha.lower()
            if not (loc_c.startswith(rem_c) or rem_c.startswith(loc_c)):
                return UpdateCheckResult(
                    UpdateStatus.ASSET_UPDATED,
                    current_version,
                    latest,
                    f"A newer build is available for v{latest.version}.",
                )
        loc_dt = _parse_iso_utc(local_build.built_at)
        rem_dt = _parse_iso_utc(latest.built_at) or _parse_iso_utc(latest.asset_updated_at)
        if loc_dt and rem_dt and (rem_dt - loc_dt).total_seconds() > _BUILD_TIME_SLACK_SECONDS:
            return UpdateCheckResult(
                UpdateStatus.ASSET_UPDATED,
                current_version,
                latest,
                f"A rebuilt installer is available for v{latest.version}.",
            )

    return UpdateCheckResult(
        UpdateStatus.UP_TO_DATE,
        current_version,
        latest,
        f"Cinora v{current_version} is up to date.",
    )


def check_for_updates(
    current_version: str = APP_VERSION,
    *,
    local_build: BuildInfo | None = None,
    installed_fingerprint: dict[str, Any] | None = None,
    api_url: str = RELEASES_API_URL,
) -> UpdateCheckResult:
    """Query GitHub Releases API and evaluate version + same-version asset updates."""
    try:
        with _open_url(api_url, accept="application/vnd.github+json") as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("No published GitHub release was found.") from exc
        if exc.code == 403:
            raise UpdateError("GitHub API rate limit reached. Try again later.") from exc
        raise UpdateError(f"Update check failed (HTTP {exc.code}).") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpdateError("Could not reach GitHub. Check your internet connection.") from exc

    try:
        payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Expected JSON object.")
    except (ValueError, UnicodeDecodeError) as exc:
        raise UpdateError("Received an invalid release response from GitHub.") from exc

    latest = parse_release_payload(payload)
    build = local_build if local_build is not None else load_local_build_info()
    return compare_release(
        current_version,
        latest,
        local_build=build,
        installed_fingerprint=installed_fingerprint,
    )


def download_update(
    asset: ReleaseAssetInfo,
    updates_dir: Path,
    *,
    progress: Callable[[int, int, str], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> Path:
    """Download and verify ``asset`` into ``updates_dir``; cleans up partial files on failure."""
    updates_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(asset.asset_name).name
    if not safe_name.lower().endswith(".exe"):
        raise UpdateError("Unexpected installer file extension.")
    final_path = updates_dir / safe_name
    part_path = updates_dir / f"{safe_name}.part"
    if part_path.exists():
        try:
            part_path.unlink()
        except OSError:
            pass

    digest = hashlib.sha256()
    written = 0
    total = asset.asset_size
    try:
        with _open_url(asset.download_url) as response, open(part_path, "wb") as handle:
            if total <= 0:
                header_len = response.headers.get("Content-Length")
                if header_len and header_len.isdigit():
                    total = int(header_len)
            while True:
                if cancel is not None and cancel():
                    raise UpdateCancelled("Download cancelled.")
                chunk = response.read(DOWNLOAD_CHUNK_SIZE)
                if not chunk:
                    break
                handle.write(chunk)
                digest.update(chunk)
                written += len(chunk)
                if progress is not None:
                    progress(written, max(total, written, 1), f"Downloading {safe_name}…")
    except UpdateCancelled:
        _safe_unlink(part_path)
        raise
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        _safe_unlink(part_path)
        raise UpdateError(f"Download failed: {exc}") from exc

    if asset.asset_size > 0 and written != asset.asset_size:
        _safe_unlink(part_path)
        raise UpdateError(
            f"Downloaded file size mismatch ({written} vs {asset.asset_size} bytes)."
        )

    actual_sha = digest.hexdigest().lower()
    if asset.sha256 and actual_sha != asset.sha256.lower():
        _safe_unlink(part_path)
        raise UpdateError("Downloaded installer SHA-256 checksum verification failed.")

    os.replace(part_path, final_path)
    return final_path


def _safe_unlink(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        log.debug("Could not delete temp update file %s", path)


def launch_installer(installer_path: Path) -> None:
    """Launch the verified Inno Setup installer so it closes and upgrades Cinora in place."""
    if not installer_path.is_file():
        raise UpdateError(f"Installer not found: {installer_path}")
    subprocess.Popen([str(installer_path), "/CLOSEAPPLICATIONS"])
