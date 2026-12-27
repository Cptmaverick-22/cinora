"""Tests for the App Updater (including same-version modified asset detection)."""
from __future__ import annotations

import hashlib
import io
import json

import pytest

from cinora.database.repositories import SettingsRepository
from cinora.services import updater
from cinora.services.updater import (
    SETTING_INSTALLED_FP,
    SETTING_PENDING_FP,
    BuildInfo,
    UpdateCancelled,
    UpdateError,
    UpdateStatus,
    compare_release,
    download_update,
    parse_release_payload,
    parse_version,
    promote_pending_fingerprint,
    read_fingerprint,
    save_fingerprint,
)


def _sample_payload(
    *,
    tag: str = "v2.1.0",
    release_id: int = 100,
    asset_id: int = 200,
    asset_size: int = 1000,
    updated_at: str = "2026-12-28T00:00:00Z",
    digest: str | None = None,
    body: str = "",
) -> dict:
    asset = {
        "id": asset_id,
        "name": f"Cinora-Setup-{tag}.exe",
        "size": asset_size,
        "updated_at": updated_at,
        "browser_download_url": f"https://github.com/Cptmaverick-22/cinora/releases/download/{tag}/Cinora-Setup-{tag}.exe",
    }
    if digest is not None:
        asset["digest"] = digest
    return {
        "id": release_id,
        "tag_name": tag,
        "html_url": f"https://github.com/Cptmaverick-22/cinora/releases/tag/{tag}",
        "body": body,
        "published_at": updated_at,
        "assets": [asset],
    }


def test_parse_version_handles_prefixes_and_tuples():
    assert parse_version("v2.1.0") == (2, 1, 0)
    assert parse_version("2.1") == (2, 1, 0)
    assert parse_version("v2.10.0") > parse_version("2.9.9")


def test_compare_release_detects_newer_and_older_versions():
    newer = parse_release_payload(_sample_payload(tag="v2.2.0"))
    res = compare_release("2.1.0", newer)
    assert res.status is UpdateStatus.UPDATE_AVAILABLE
    assert res.has_update is True

    older = parse_release_payload(_sample_payload(tag="v2.0.0"))
    res2 = compare_release("2.1.0", older)
    assert res2.status is UpdateStatus.UP_TO_DATE
    assert res2.has_update is False


def test_same_version_modified_assets_detected_by_every_fingerprint_signal():
    sha_a = "a" * 64
    sha_b = "b" * 64
    base_latest = parse_release_payload(
        _sample_payload(digest=f"sha256:{sha_a}", body=f"**SHA-256:** `{sha_a}`")
    )
    fp = base_latest.to_fingerprint()
    assert compare_release("2.1.0", base_latest, installed_fingerprint=fp).status is UpdateStatus.UP_TO_DATE

    # 1. Changed SHA-256
    mod_sha = parse_release_payload(_sample_payload(digest=f"sha256:{sha_b}"))
    assert compare_release("2.1.0", mod_sha, installed_fingerprint=fp).status is UpdateStatus.ASSET_UPDATED

    # 2. Replaced asset (different asset_id)
    mod_id = parse_release_payload(_sample_payload(asset_id=201, digest=f"sha256:{sha_a}"))
    assert compare_release("2.1.0", mod_id, installed_fingerprint=fp).status is UpdateStatus.ASSET_UPDATED

    # 3. Updated timestamp
    mod_ts = parse_release_payload(_sample_payload(updated_at="2026-12-28T01:00:00Z", digest=f"sha256:{sha_a}"))
    assert compare_release("2.1.0", mod_ts, installed_fingerprint=fp).status is UpdateStatus.ASSET_UPDATED

    # 4. Changed size
    mod_sz = parse_release_payload(_sample_payload(asset_size=1024, digest=f"sha256:{sha_a}"))
    assert compare_release("2.1.0", mod_sz, installed_fingerprint=fp).status is UpdateStatus.ASSET_UPDATED

    # 5. Republished release_id
    mod_rel = parse_release_payload(_sample_payload(release_id=101, digest=f"sha256:{sha_a}"))
    assert compare_release("2.1.0", mod_rel, installed_fingerprint=fp).status is UpdateStatus.ASSET_UPDATED

    # 6. First check with no stored fingerprint but differing commit SHA from build_info.json
    rem_commit = parse_release_payload(
        _sample_payload(body="**Commit:** `deadbee`  \n**Built:** `2026-12-28T00:00:00Z`")
    )
    local_build = BuildInfo(version="2.1.0", commit_sha="1234567abcdef", built_at="2026-12-28T00:00:00Z")
    assert compare_release("2.1.0", rem_commit, local_build=local_build).status is UpdateStatus.ASSET_UPDATED

    # 7. First check with same commit SHA but significantly newer rebuild timestamp
    rem_rebuilt = parse_release_payload(
        _sample_payload(body="**Commit:** `1234567`  \n**Built:** `2026-12-28T02:00:00Z`")
    )
    assert compare_release("2.1.0", rem_rebuilt, local_build=local_build).status is UpdateStatus.ASSET_UPDATED


def test_parse_release_payload_extracts_sha256_fallback_from_body():
    sha = "c" * 64
    info = parse_release_payload(_sample_payload(body=f"**SHA-256:** `{sha}`"))
    assert info.sha256 == sha


def test_promote_pending_fingerprint_after_upgrade(db):
    settings = SettingsRepository(db)
    pending_fp = {"version": "2.1.0", "asset_id": 999, "sha256": "d" * 64}
    save_fingerprint(settings, SETTING_PENDING_FP, pending_fp)

    assert promote_pending_fingerprint(settings, "2.1.0") is True
    assert read_fingerprint(settings, SETTING_INSTALLED_FP) == pending_fp
    assert settings.get(SETTING_PENDING_FP) == ""


def test_download_update_verifies_sha256_and_cleans_up_on_mismatch(tmp_path, monkeypatch):
    payload = b"fake-setup-installer-bytes"
    good_sha = hashlib.sha256(payload).hexdigest()

    class _FakeResp:
        def __init__(self, data: bytes):
            self._buf = io.BytesIO(data)
            self.headers = {"Content-Length": str(len(data))}

        def read(self, n: int = -1) -> bytes:
            return self._buf.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(updater, "_open_url", lambda url, accept="application/octet-stream": _FakeResp(payload))

    good_info = parse_release_payload(
        _sample_payload(asset_size=len(payload), digest=f"sha256:{good_sha}")
    )
    out = download_update(good_info, tmp_path / "updates")
    assert out.read_bytes() == payload

    bad_info = parse_release_payload(
        _sample_payload(asset_size=len(payload), digest=f"sha256:{'0' * 64}")
    )
    with pytest.raises(UpdateError, match="SHA-256"):
        download_update(bad_info, tmp_path / "bad_updates")
    assert list((tmp_path / "bad_updates").iterdir()) == []

    with pytest.raises(UpdateCancelled):
        download_update(good_info, tmp_path / "cancel_updates", cancel=lambda: True)
    assert list((tmp_path / "cancel_updates").iterdir()) == []


def test_download_update_rejects_untrusted_hosts():
    bad = _sample_payload()
    bad["assets"][0]["browser_download_url"] = "https://evil.example.com/Cinora-Setup-v2.1.0.exe"
    with pytest.raises(UpdateError, match="host"):
        parse_release_payload(bad)

    bad["assets"][0]["browser_download_url"] = "http://github.com/Cptmaverick-22/cinora/releases/download/v2.1.0/Cinora-Setup-v2.1.0.exe"
    with pytest.raises(UpdateError, match="HTTPS"):
        parse_release_payload(bad)
