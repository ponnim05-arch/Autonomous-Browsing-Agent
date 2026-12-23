"""
task_classifier.py — Detects filesystem tasks in natural-language goals.
=======================================================================
Heuristic, offline classifier (no LLM call) used as the environment router's
first check. When it matches, the run is served by the local filesystem engine
instead of the browser.

Examples that match:
  "Find all movies on my laptop"
  "search my downloads for calculator.py"
  "open the latest PDF in my documents"
  "find my photos and show them in explorer"
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .app_discovery import discover_applications, resolve_alias
from .file_classifier import CATEGORY_ALIASES

# Well-known folder names usable as folder scopes.
_FOLDER_HINTS: dict[str, str] = {
    "desktop": "Desktop",
    "documents": "Documents",
    "document": "Documents",
    "downloads": "Downloads",
    "download": "Downloads",
    "videos": "Videos",
    "video": "Videos",
    "music": "Music",
    "pictures": "Pictures",
    "photos": "Pictures",
    "onedrive": str(Path.home() / "OneDrive"),
}

_OPEN_PATTERNS = re.compile(
    r"\b(open|launch|play|start)\b.*\b(it|them|file|movie|video|song|pdf|photo|music|document|app)\b|\bopen\b",
    re.IGNORECASE,
)
_REVEAL_PATTERNS = re.compile(r"\b(explorer|explorer\.exe|show in|reveal|file location|containing folder)\b", re.IGNORECASE)

# Goal must reference the local machine / files rather than the web.
_LOCAL_HINTS = re.compile(
    r"\b(my (?:laptop|computer|pc|machine|desktop|files?|downloads?|documents?|videos?|photos?|pictures?|music|drive)|"
    r"local (?:files?|folders?|drives?|system)|"
    # "the latest news" is a web question; "the latest pdf" is a file.
    r"my (?:latest|newest|recent) \w+|"
    r"the (?:latest|newest|recent) (?:files?|downloads?|folders?|"
    + "|".join(map(re.escape, CATEGORY_ALIASES)) + r")|"
    r"\.py\b|\.pdf\b|\.mp4\b|\.mkv\b|\.docx\b|\.xlsx\b|\.zip\b)\b",
    re.IGNORECASE,
)

_SEARCH_VERBS = re.compile(r"\b(find|search|locate|look for|list|show|get)\b", re.IGNORECASE)

_CATEGORY_WORDS = sorted(CATEGORY_ALIASES.keys(), key=len, reverse=True)

# Words that never belong in a filename query.
_FILLER_WORDS = [
    "all", "any", "the", "my", "a", "an", "and", "or", "me", "please", "it", "them",
    "latest", "newest", "recent", "recently", "last",
    "find", "search", "locate", "look", "for", "show", "list", "get", "open", "open up",
    "on", "in", "from", "of", "at", "to", "with", "into",
    "laptop", "computer", "pc", "machine", "drive", "hard drive", "disk",
    "folder", "folders", "file", "files", "local", "system",
    # Well-known folder names are scopes, not query text.
    "desktop", "documents", "download", "downloads", "onedrive",
    # Category words are also stripped (added dynamically in _extract_category).
]


@dataclass
class FilesystemIntent:
    """Parsed filesystem request."""

    matched: bool
    action: str = "search"          # search | open | reveal
    query: str = ""                 # filename search text (may be empty for category-only)
    category: str | None = None     # normalized engine category (video, pdf, ...)
    folder_scope: str | None = None # resolved well-known folder path, if mentioned
    limit: int = 50
    raw_goal: str = ""


def _resolve_folder_scope(goal: str) -> str | None:
    lowered = goal.lower()
    for word, folder in _FOLDER_HINTS.items():
        if re.search(rf"\b{re.escape(word)}\b", lowered):
            p = Path(folder)
            if not p.is_absolute():
                p = Path.home() / p
            if p.exists():
                return str(p)
    return None


# Words that denote a specific format rather than a generic category; when the
# user names the exact format it wins over generic words like "document".
_SPECIFIC_FORMATS = {"pdf", "csv", "zip", "exe", "mp4", "mkv", "mp3"}


def _extract_category(goal: str) -> tuple[str | None, str]:
    """Return (category, remaining_query) with all category + filler words stripped."""
    lowered = goal.lower()
    matched: list[tuple[str, str]] = []
    for word in _CATEGORY_WORDS:
        if re.search(rf"\b{re.escape(word)}\b", lowered):
            matched.append((word, CATEGORY_ALIASES[word]))
    if not matched:
        category = None
        matched_words: list[str] = []
    else:
        specific = [w for w, c in matched if w in _SPECIFIC_FORMATS]
        chosen_word = specific[0] if specific else matched[0][0]
        category = CATEGORY_ALIASES[chosen_word]
        matched_words = [w for w, c in matched]

    query = goal
    for w in matched_words + _FILLER_WORDS:
        query = re.sub(rf"\b{re.escape(w)}\b", " ", query, flags=re.IGNORECASE)
    # Extension hints like ".py" stay in the query (exact filenames score highest).
    query = re.sub(r"\s+", " ", query).strip()
    return category, query.strip()


def detect_filesystem_intent(goal: str) -> FilesystemIntent:
    """Return a FilesystemIntent for local-file goals, else matched=False."""
    if not goal or not goal.strip():
        return FilesystemIntent(matched=False)

    lowered = goal.lower()

    if re.search(r"https?://|\bwww\.", lowered):
        return FilesystemIntent(matched=False)  # a web address was given

    has_local_hint = bool(_LOCAL_HINTS.search(lowered))
    has_search_verb = bool(_SEARCH_VERBS.search(lowered))
    mentions_web = any(
        w in lowered
        for w in ("http", "website", "google", "youtube", "amazon", "flipkart", "browser", "online", "internet")
    )

    folder_scope = _resolve_folder_scope(goal)
    category, remaining = _extract_category(goal)

    # A well-known folder mention alone ("open my downloads") qualifies.
    if not has_local_hint and folder_scope is None:
        return FilesystemIntent(matched=False)

    if mentions_web and not folder_scope and not category:
        return FilesystemIntent(matched=False)

    action = "search"
    if _REVEAL_PATTERNS.search(lowered):
        action = "reveal"
    elif _OPEN_PATTERNS.search(lowered) and not has_search_verb:
        action = "open"

    # Query: remaining words after category extraction; for open/reveal,
    # prefer the residual text (e.g. "the latest" -> may be empty -> category only).
    query = remaining.strip(" \"'")

    # "open my downloads" with no file target = open the folder itself.
    if action == "open" and not query and not category and folder_scope:
        action = "open_folder"

    return FilesystemIntent(
        matched=True,
        action=action,
        query=query,
        category=category,
        folder_scope=folder_scope,
        limit=50,
        raw_goal=goal,
    )


# ════════════════════════════════════════════════════════════════════════
# Desktop application intent ("open notepad and type hello") — these tasks
# must be served by the OS app launcher, never by the browser engine.
# ════════════════════════════════════════════════════════════════════════

# Launch verbs at/near the start of the goal.
_APP_VERB = re.compile(r"\b(?:open|launch|start|run)\b", re.IGNORECASE)

# Filler words between the verb and the app name.
_APP_LEADING_FILLER = re.compile(
    r"^(?:please\s+|can\s+you\s+|could\s+you\s+|up\s+|new\s+|a\s+|an\s+|the\s+|my\s+|app\s+)+",
    re.IGNORECASE,
)

# Text after any of these markers ends the app-name portion of the goal.
_APP_STOP_BOUNDARY = re.compile(
    r"[,.;:!?\n]|\b(?:and|then|but|or|also|type|write|enter|input|paste|search|find|go|navigate|open|launch|start|run|switch|with|without|in|on|into|to|at|from|for)\b",
    re.IGNORECASE,
)

# "type hello" / "write hello world" — payload that must be typed into the app.
_TYPE_KEYWORD = re.compile(r"\b(?:type|write|enter|input)\b(?:\s+(?:it|in|into|this))?\s*", re.IGNORECASE)

# Web destinations belong to the browser engine, not the desktop launcher.
_WEB_TARGET = re.compile(
    r"\b(?:http|www\.)|\.com\b|\.org\b|\.net\b|\.io\b|\b(?:website|web\s*page|web\s*site|online|internet|url|youtube|google(?!\s+chrome)|amazon|flipkart|browser)\b",
    re.IGNORECASE,
)


@dataclass
class AppIntent:
    """Parsed desktop-application request."""

    matched: bool
    app: str = ""            # registry alias to launch
    text: str | None = None  # optional text to type into the app window
    raw_goal: str = ""


def _extract_app_candidate(goal: str) -> str:
    """Isolate the words between the launch verb and the next action boundary."""
    m = _APP_VERB.search(goal)
    if not m:
        return ""
    tail = goal[m.end():].strip()
    tail = _APP_LEADING_FILLER.sub("", tail).strip()
    boundary = _APP_STOP_BOUNDARY.search(tail)
    if boundary:
        tail = tail[: boundary.start()]
    return tail.strip().lower()


def _resolve_candidate(candidate: str) -> str | None:
    """Try progressively shorter tails of the candidate against the registry."""
    if not candidate:
        return None
    words = candidate.replace(".exe", "").split()
    registry = discover_applications()
    for n in range(len(words), 0, -1):
        phrase = " ".join(words[:n])
        if phrase in registry:
            return phrase
        # Fuzzy containment is only meaningful for specific-enough phrases —
        # it keeps "the"/"a" from matching arbitrary Start Menu shortcuts.
        if len(phrase.replace(" ", "")) >= 4 and resolve_alias(phrase):
            return phrase
    return None


def detect_app_intent(goal: str) -> AppIntent:
    """Return an AppIntent for desktop-app goals ("open notepad"), else matched=False.

    Routing rules:
    - Filesystem goals (detect_filesystem_intent) win first — they are checked
      by the caller before this classifier.
    - Goals that target a website / web content fall through to the browser
      engine (that is where web tasks belong).
    - Only goals whose app name resolves in the application registry are
      matched; everything else falls through to the browser engine unchanged.
    """
    if not goal or not goal.strip():
        return AppIntent(matched=False)
    lowered = goal.lower().strip()

    # "open the calculator.py file on my computer" is a filesystem task.
    if detect_filesystem_intent(goal).matched:
        return AppIntent(matched=False)

    # Websites / web destinations always belong in the browser.
    if _WEB_TARGET.search(lowered):
        return AppIntent(matched=False)

    candidate = _extract_app_candidate(goal)
    app = _resolve_candidate(candidate)
    if app is None:
        return AppIntent(matched=False)

    # Optional text payload: everything after the LAST type/write keyword.
    text: str | None = None
    type_matches = list(_TYPE_KEYWORD.finditer(lowered))
    if type_matches:
        after = goal[type_matches[-1].end():].strip(" \"'.,")
        text = after or None

    return AppIntent(matched=True, app=app, text=text, raw_goal=goal)
