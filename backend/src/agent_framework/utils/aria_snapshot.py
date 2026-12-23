"""
utils/aria_snapshot.py — Page reading
=====================================
Turns Playwright's AI-mode ARIA snapshot (YAML text) into the node tree that
dom_pruner consumes: {"role", "name", "value", "ref", "children"}.

Each node keeps Playwright's own `ref`, which `page.locator("aria-ref=<ref>")`
resolves back to exactly that element.
"""

from __future__ import annotations

import json
import re
from typing import Any

import yaml

# Matches the element IDs the model is shown: e5, f1e2 (inside a frame), [e5]
REF_PATTERN = re.compile(r"^\[?((?:f\d+)?e\d+)\]?$")

_NODE_KEY = re.compile(r'^(?P<role>[\w-]+)(?:\s+(?P<name>"(?:\\.|[^"\\])*"))?(?P<rest>.*)$', re.S)
_REF_ATTR = re.compile(r"\[ref=(\w+)\]")

# Roles that may take their label from their contents when they have no name
_NAMED_BY_CONTENT = {"button", "link", "tab", "menuitem", "option", "checkbox", "radio"}


async def capture_tree(page: Any, timeout_ms: int = 5000) -> dict[str, Any]:
    """Snapshot the live page as a node tree. Raises if Playwright cannot."""
    return parse_aria_snapshot(await page.aria_snapshot(mode="ai", timeout=timeout_ms))


def parse_aria_snapshot(text: str) -> dict[str, Any]:
    # BaseLoader keeps every scalar a string ("yes" must not become True)
    entries = yaml.load(text, Loader=yaml.BaseLoader) or []
    return {"role": "document", "children": _parse_entries(entries)}


def _parse_entries(entries: Any) -> list[dict[str, Any]]:
    if not isinstance(entries, list):
        return []
    nodes = []
    for entry in entries:
        items = entry.items() if isinstance(entry, dict) else [(entry, None)]
        for key, body in items:
            node = _parse_node(str(key), body)
            if node:
                nodes.append(node)
    return nodes


def _parse_node(key: str, body: Any) -> dict[str, Any] | None:
    if key == "text":
        return {"role": "text", "name": str(body or ""), "children": []}
    match = _NODE_KEY.match(key)
    if not match:  # properties such as "/url"
        return None

    role = match["role"]
    name = json.loads(match["name"]) if match["name"] else ""
    ref = _REF_ATTR.search(match["rest"])
    node: dict[str, Any] = {
        "role": role,
        "name": name,
        "ref": ref[1] if ref else None,
        "value": body if isinstance(body, str) else "",
        "children": _parse_entries(body),
    }

    if not node["name"] and role in _NAMED_BY_CONTENT:
        node["name"] = node["value"] or _content_text(node["children"])
    if role == "combobox":
        # <option>s have no ref of their own, so list them on the dropdown
        options = [c["name"] for c in node["children"] if c["role"] == "option" and c["name"]]
        if options:
            node["name"] = f"{node['name']} (options: {', '.join(options)})".strip()
    return node


def _content_text(children: list[dict[str, Any]]) -> str:
    parts = [c["name"] or c.get("value") or _content_text(c["children"]) for c in children]
    return " ".join(p for p in parts if p).strip()
