"""
file_classifier.py — Maps file extensions to human categories.
=============================================================
"""

from __future__ import annotations

CATEGORY_EXTENSIONS: dict[str, set[str]] = {
    "video": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v"},
    "image": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".ico", ".tif", ".tiff", ".heic"},
    "audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma", ".opus"},
    "document": {
        ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".tex", ".ppt", ".pptx", ".odp",
    },
    "spreadsheet": {".xls", ".xlsx", ".ods", ".csv"},
    "pdf": {".pdf"},
    "archive": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso"},
    "code": {
        ".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".json", ".xml", ".yml",
        ".yaml", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".rb", ".php", ".sh",
        ".ps1", ".bat", ".sql", ".toml", ".ini",
    },
    "executable": {".exe", ".msi", ".lnk", ".apk"},
    "other": set(),
}

_EXTENSION_TO_CATEGORY: dict[str, str] = {
    ext: category for category, exts in CATEGORY_EXTENSIONS.items() for ext in exts
}

CATEGORY_ALIASES: dict[str, str] = {
    "movie": "video",
    "movies": "video",
    "video": "video",
    "videos": "video",
    "film": "video",
    "films": "video",
    "clip": "video",
    "clips": "video",
    "photo": "image",
    "photos": "image",
    "image": "image",
    "images": "image",
    "picture": "image",
    "pictures": "image",
    "song": "audio",
    "songs": "audio",
    "music": "audio",
    "audio": "audio",
    "audio files": "audio",
    "document": "document",
    "documents": "document",
    "doc": "document",
    "docs": "document",
    "word": "document",
    "presentation": "document",
    "presentations": "document",
    "powerpoint": "document",
    "spreadsheet": "spreadsheet",
    "spreadsheets": "spreadsheet",
    "excel": "spreadsheet",
    "sheet": "spreadsheet",
    "sheets": "spreadsheet",
    "csv": "spreadsheet",
    "pdf": "pdf",
    "pdfs": "pdf",
    "archive": "archive",
    "archives": "archive",
    "zip": "archive",
    "compressed": "archive",
    "code": "code",
    "source": "code",
    "script": "code",
    "scripts": "code",
    "python": "code",
    "app": "executable",
    "apps": "executable",
    "application": "executable",
    "applications": "executable",
    "program": "executable",
    "programs": "executable",
    "installer": "executable",
    "installers": "executable",
    "setup": "executable",
    "executable": "executable",
    "exe": "executable",
}


def extension_category(extension: str) -> str:
    """Return the category for a file extension (with or without leading dot)."""
    ext = extension.lower()
    if ext and not ext.startswith("."):
        ext = "." + ext
    return _EXTENSION_TO_CATEGORY.get(ext, "other")


def classify(path: str) -> str:
    """Classify a path/extension into its category."""
    ext = path.rsplit(".", 1)[-1] if "." in path else ""
    return extension_category(ext or "")


def normalize_category_request(category: str | None) -> str | None:
    """Map a natural-language category word ('movies') to the engine category ('video')."""
    if not category:
        return None
    key = category.strip().lower()
    if key in CATEGORY_EXTENSIONS:
        return key
    return CATEGORY_ALIASES.get(key, key if key in CATEGORY_EXTENSIONS else None)
