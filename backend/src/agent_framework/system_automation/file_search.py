"""
file_search.py — Filename search over approved roots.
=====================================================
Supports exact, partial (substring), fuzzy and extension/category/date/size
scoping. Matching is done in-process over a direct filesystem scan (Phase 2);
a SQLite catalog can be layered in front of this later without changing the API.
"""

from __future__ import annotations

import difflib
import time
from pathlib import Path
from typing import Any

from .directory_scanner import iter_files
from .file_classifier import normalize_category_request
from .permissions import SystemPermissions


class FileSearchEngine:
    """Search engine over user-approved roots."""

    def __init__(self, permissions: SystemPermissions):
        self.permissions = permissions

    def search(
        self,
        query: str = "",
        *,
        category: str | None = None,
        extensions: list[str] | None = None,
        folder_scope: str | None = None,
        modified_after: float | None = None,
        modified_before: float | None = None,
        min_size_bytes: int | None = None,
        max_size_bytes: int | None = None,
        limit: int = 50,
        max_files_scanned: int = 50_000,
    ) -> dict[str, Any]:
        """Search approved roots. Returns a structured result dict.

        Raises PermissionError when a folder_scope is outside approved roots.
        """
        started = time.time()
        norm_category = normalize_category_request(category)
        ext_filter = {
            (e.lower() if e.startswith(".") else "." + e.lower())
            for e in (extensions or [])
        }
        roots = list(self.permissions.roots)
        if folder_scope:
            scope = self.permissions.require_approved(folder_scope)
            roots = [scope]

        lowered = (query or "").strip().lower()
        scored: list[tuple[float, str, dict]] = []
        scanned = 0

        for meta in iter_files(roots, max_files=max_files_scanned):
            scanned += 1
            if norm_category and meta["category"] != norm_category:
                continue
            if ext_filter and meta["extension"] not in ext_filter:
                continue
            mtime = meta["modified_time"]
            if modified_after is not None and mtime < modified_after:
                continue
            if modified_before is not None and mtime > modified_before:
                continue
            size = meta["size_bytes"]
            if min_size_bytes is not None and size < min_size_bytes:
                continue
            if max_size_bytes is not None and size > max_size_bytes:
                continue

            name_lower = meta["name"].lower()
            if lowered:
                score = self._score(name_lower, lowered)
                if score <= 0.0:
                    continue
            else:
                score = 1.0

            scored.append((score, meta["path"], meta))

        scored.sort(key=lambda t: (-t[0], t[2]["name"].lower()))
        results = [self._result_with_score(m, s) for s, _, m in scored[: max(1, limit)]]

        return {
            "query": query,
            "category": norm_category,
            "extensions": sorted(ext_filter) if ext_filter else None,
            "total_matched": len(scored),
            "scanned_files": scanned,
            "duration_ms": int((time.time() - started) * 1000),
            "results": results,
        }

    @staticmethod
    def _score(name_lower: str, query_lower: str) -> float:
        """Higher is better. 0.0 means no match.

        Exact basename match > startswith > substring > token match > fuzzy.
        """
        stem = name_lower.rsplit(".", 1)[0] if "." in name_lower else name_lower
        if stem == query_lower:
            return 1.0
        if name_lower == query_lower:
            return 0.98
        if name_lower.startswith(query_lower):
            return 0.9
        if query_lower in name_lower:
            return 0.75
        tokens = query_lower.replace(".", " ").replace("_", " ").replace("-", " ").split()
        if tokens and all(t in stem for t in tokens):
            return 0.7
        if tokens and sum(t in stem for t in tokens) >= max(1, len(tokens) - 1):
            return 0.5
        fuzzy = difflib.SequenceMatcher(None, stem, query_lower).ratio()
        return fuzzy if fuzzy >= 0.55 else 0.0

    @staticmethod
    def _result_with_score(meta: dict, score: float) -> dict:
        out = dict(meta)
        out["match_score"] = round(score, 3)
        return out
