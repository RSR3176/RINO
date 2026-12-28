"""Configurable file filters for the repository scanner."""

from __future__ import annotations

from pathlib import PurePosixPath

import config

SUPPORTED_EXTENSIONS = frozenset({
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".c", ".cpp", ".h", ".hpp",
    ".go", ".rs", ".php", ".rb", ".swift", ".kt", ".kts", ".cs", ".sql",
    ".html", ".css", ".scss", ".json", ".yaml", ".yml", ".toml", ".xml",
    ".md", ".sh", ".dockerfile", ".ipynb",
})

IGNORED_DIRECTORIES = frozenset({
    ".git",
    "node_modules",
    "venv",
    ".venv",
    "__pycache__",
    "dist",
    "build",
    "coverage",
    ".next",
    "vendor",
})

# Git file modes
SYMLINK_MODE = "120000"
SUBMODULE_MODE = "160000"

GENERATED_SUFFIXES = (".min.js", ".min.css", ".map")

SPECIAL_FILENAMES = frozenset({"dockerfile", "containerfile"})

EXTENSION_LANGUAGE = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".java": "Java",
    ".c": "C",
    ".cpp": "C++",
    ".h": "C",
    ".hpp": "C++",
    ".go": "Go",
    ".rs": "Rust",
    ".php": "PHP",
    ".rb": "Ruby",
    ".swift": "Swift",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".cs": "C#",
    ".sql": "SQL",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".json": "JSON",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".xml": "XML",
    ".md": "Markdown",
    ".sh": "Shell",
    ".dockerfile": "Dockerfile",
    ".ipynb": "Jupyter Notebook",
}


def max_file_bytes() -> int:
    return config.SCAN_MAX_FILE_BYTES


def file_name(path: str) -> str:
    return PurePosixPath(path).name


def file_extension(path: str) -> str | None:
    name = file_name(path)
    suffix = PurePosixPath(name).suffix.lower()
    if suffix:
        return suffix[:20]
    if name.lower() in SPECIAL_FILENAMES:
        return ".dockerfile"
    return None


def language_for(path: str) -> str | None:
    ext = file_extension(path)
    if ext is None:
        return None
    if file_name(path).lower() in SPECIAL_FILENAMES:
        return "Dockerfile"
    return EXTENSION_LANGUAGE.get(ext)


def path_has_ignored_directory(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return any(part in IGNORED_DIRECTORIES for part in parts[:-1])


def is_generated_file(path: str) -> bool:
    lowered = path.lower()
    return lowered.endswith(GENERATED_SUFFIXES)


def is_supported_path(path: str) -> bool:
    name = file_name(path)
    if name.lower() in SPECIAL_FILENAMES:
        return True
    ext = PurePosixPath(name).suffix.lower()
    return ext in SUPPORTED_EXTENSIONS


def skip_reason(entry: dict, *, max_bytes: int | None = None) -> str | None:
    """Return why a tree entry should be skipped, or None if it is a candidate."""
    path = entry.get("path") or ""
    entry_type = entry.get("type")
    mode = str(entry.get("mode") or "")

    if entry_type != "blob":
        return "not_a_file"
    if mode == SYMLINK_MODE:
        return "symlink"
    if mode == SUBMODULE_MODE:
        return "submodule"
    if path_has_ignored_directory(path):
        return "ignored_directory"
    if is_generated_file(path):
        return "generated"
    if not is_supported_path(path):
        return "unsupported_extension"

    size = entry.get("size")
    limit = max_file_bytes() if max_bytes is None else max_bytes
    if isinstance(size, int) and size > limit:
        return "oversized"
    return None


def is_binary_bytes(data: bytes) -> bool:
    if b"\x00" in data:
        return True
    # High proportion of non-text bytes is treated as binary.
    if not data:
        return False
    sample = data[:8192]
    nontext = sum(1 for b in sample if b < 9 or (13 < b < 32) or b == 127)
    return (nontext / len(sample)) > 0.30
