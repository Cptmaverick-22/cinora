"""Category definitions and the configurable extension registry."""
from __future__ import annotations

from collections.abc import Iterable, Mapping

from cinora.core.validator import validate_folder_name

OTHERS = "Others"

DEFAULT_CATEGORIES: dict[str, tuple[str, ...]] = {
    "Documents": ("pdf", "doc", "docx", "txt", "rtf", "odt"),
    "Spreadsheets": ("xls", "xlsx", "csv", "ods"),
    "Presentations": ("ppt", "pptx", "odp"),
    "Images": ("jpg", "jpeg", "png", "webp", "gif", "svg", "bmp", "tiff", "ico"),
    "Videos": ("mp4", "mkv", "avi", "mov", "wmv", "webm", "m4v"),
    "Audio": ("mp3", "wav", "flac", "aac", "ogg", "m4a"),
    "Archives": ("zip", "rar", "7z", "tar", "gz", "bz2", "xz"),
    "Installers": ("exe", "msi", "msix", "appx"),
    "Mobile packages": ("apk", "xapk", "apks"),
    "Code": ("py", "js", "ts", "html", "css", "java", "c", "cpp", "go", "rs", "json"),
    OTHERS: (),
}


def normalize_extension(extension: str) -> str:
    """Lower-case an extension and strip leading dots/whitespace."""
    return extension.strip().lstrip(".").lower()


class CategoryRegistry:
    """Mapping of category name -> extensions. Folder name equals category name.

    An extension belongs to at most one category. ``OTHERS`` is the fallback
    category and cannot be removed.
    """

    def __init__(self, categories: Mapping[str, Iterable[str]] | None = None) -> None:
        source = DEFAULT_CATEGORIES if categories is None else categories
        self._categories: dict[str, set[str]] = {}
        self._ext_map: dict[str, str] = {}
        self._fallback = OTHERS
        for name, extensions in source.items():
            self.add_category(name, extensions)
        if self._fallback not in self._categories:
            self._categories[self._fallback] = set()

    @property
    def fallback(self) -> str:
        """Name of the category used for unknown extensions."""
        return self._fallback

    @property
    def names(self) -> list[str]:
        """Category names in definition order."""
        return list(self._categories)

    def extensions(self, category: str) -> frozenset[str]:
        """Extensions assigned to ``category``."""
        return frozenset(self._categories[category])

    def has_category(self, name: str) -> bool:
        return name in self._categories

    def category_for_extension(self, extension: str) -> str:
        """Category for an extension (without dot); fallback if unknown. O(1)."""
        ext = normalize_extension(extension)
        if not ext:
            return self._fallback
        return self._ext_map.get(ext, self._fallback)

    def add_category(self, name: str, extensions: Iterable[str] = ()) -> None:
        """Create a category; its extensions are moved from other categories."""
        clean = validate_folder_name(name)
        if any(clean.lower() == existing.lower() for existing in self._categories):
            raise ValueError(f"Category '{clean}' already exists.")
        self._categories[clean] = set()
        for ext in extensions:
            self.assign_extension(clean, ext)

    def assign_extension(self, category: str, extension: str) -> None:
        """Assign an extension to a category, removing it from any other."""
        ext = normalize_extension(extension)
        if not ext or any(c in ext for c in "./\\ "):
            raise ValueError(f"Invalid extension: {extension!r}")
        if category not in self._categories:
            raise KeyError(category)
        previous = self._ext_map.get(ext)
        if previous is not None and previous != category:
            self._categories[previous].discard(ext)
        self._categories[category].add(ext)
        self._ext_map[ext] = category

    def remove_extension(self, extension: str) -> None:
        """Unassign an extension; it will fall back to the default category."""
        ext = normalize_extension(extension)
        previous = self._ext_map.pop(ext, None)
        if previous is not None:
            self._categories[previous].discard(ext)

    def rename_category(self, old: str, new: str) -> None:
        """Rename a category (and therefore its folder)."""
        if old not in self._categories:
            raise KeyError(old)
        clean = validate_folder_name(new)
        if clean.lower() != old.lower() and any(
            clean.lower() == n.lower() for n in self._categories
        ):
            raise ValueError(f"Category '{clean}' already exists.")
        exts_moved = self._categories[old]
        self._categories = {
            (clean if n == old else n): e for n, e in self._categories.items()
        }
        for ext in exts_moved:
            self._ext_map[ext] = clean
        if self._fallback == old:
            self._fallback = clean

    def remove_category(self, name: str) -> None:
        """Remove a category; its extensions fall back to the default category."""
        if name == self._fallback:
            raise ValueError("The fallback category cannot be removed.")
        removed = self._categories.pop(name)
        for ext in removed:
            if self._ext_map.get(ext) == name:
                del self._ext_map[ext]

    def to_dict(self) -> dict[str, list[str]]:
        """JSON-serialisable snapshot."""
        return {n: sorted(e) for n, e in self._categories.items()}

    @classmethod
    def from_dict(cls, data: Mapping[str, Iterable[str]]) -> "CategoryRegistry":
        return cls(data)
