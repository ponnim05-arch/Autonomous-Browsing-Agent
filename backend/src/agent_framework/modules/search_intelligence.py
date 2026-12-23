"""
Search Intelligence Layer
=========================
Deterministic, rule-based understanding of WHAT the user wants (intent),
WHERE it should be done (destination), and WHETHER a search is required.

Pipeline position: User instruction -> SearchIntelligence -> UnifiedPlanner

Routing strategies:
    NONE                 - pure navigation / interaction, no query needed
    WEB_SEARCH           - search the wider internet (Google/DuckDuckGo)
    WEBSITE_SEARCH       - search inside a specific destination website
    WEBSITE_INTERACTION  - perform an operation on a destination website
"""

from __future__ import annotations

import logging
import re
from typing import Optional

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


# ── Schemas ───────────────────────────────────────────────────────────────────

class Destination(BaseModel):
    name: str = ""
    url: str = ""


class SearchTaskRepresentation(BaseModel):
    raw_instruction: str
    intents: list[str] = Field(default_factory=list)
    destination: Destination = Field(default_factory=Destination)
    search_strategy: str = "NONE"
    search_required: bool = False
    web_search_query: str = ""
    website_search_subject: str = ""
    interaction_prompt: str = ""
    success_criteria: list[str] = Field(default_factory=list)
    risk_level: str = "low"

    def routing_hint(self) -> str:
        """Compact deterministic hint injected into the planner prompt."""
        parts: list[str] = []
        if self.destination.url:
            parts.append(
                f"MUST navigate DIRECTLY to {self.destination.url} "
                f"({self.destination.name}). NEVER navigate to Google for this task."
            )
        if self.search_strategy == "NONE":
            parts.append("NO search query is needed at all.")
            if self.interaction_prompt:
                parts.append(
                    f"On the destination site, perform the interaction by typing: "
                    f"\"{self.interaction_prompt}\""
                )
        elif self.search_strategy == "WEBSITE_SEARCH":
            parts.append(
                f"Do NOT use Google web search. Navigate to the destination and use "
                f"ITS OWN search box with only: \"{self.website_search_subject}\""
            )
        elif self.search_strategy == "WEB_SEARCH" and self.web_search_query:
            parts.append(f"Web search query ONLY: \"{self.web_search_query}\"")
        return " ".join(parts)


# ── Trusted destination map (never invent URLs — only known domains) ─────────

_DESTINATIONS: dict[str, tuple[str, str]] = {
    "chatgpt":          ("ChatGPT",       "https://chatgpt.com/"),
    "chat gpt":         ("ChatGPT",       "https://chatgpt.com/"),
    "openai":           ("OpenAI",        "https://openai.com/"),
    "youtube":          ("YouTube",       "https://www.youtube.com/"),
    "gmail":            ("Gmail",         "https://mail.google.com/"),
    "google drive":     ("Google Drive",  "https://drive.google.com/"),
    "google maps":      ("Google Maps",   "https://www.google.com/maps"),
    "news":             ("Google News",   "https://news.google.com/"),
    "amazon":           ("Amazon",        "https://www.amazon.in/"),
    "amazon.com":       ("Amazon",        "https://www.amazon.com/"),
    "amazon.in":        ("Amazon",        "https://www.amazon.in/"),
    "flipkart":         ("Flipkart",      "https://www.flipkart.com/"),
    "github":           ("GitHub",        "https://github.com/"),
    "git hub":          ("GitHub",        "https://github.com/"),
    "reddit":           ("Reddit",        "https://www.reddit.com/"),
    "wikipedia":        ("Wikipedia",     "https://www.wikipedia.org/"),
    "stackoverflow":    ("StackOverflow", "https://stackoverflow.com/"),
    "stack overflow":   ("StackOverflow", "https://stackoverflow.com/"),
    "linkedin":         ("LinkedIn",      "https://www.linkedin.com/"),
    "twitter":          ("X (Twitter)",   "https://x.com/"),
    " x.com":           ("X (Twitter)",   "https://x.com/"),
    "facebook":         ("Facebook",      "https://www.facebook.com/"),
    "instagram":        ("Instagram",     "https://www.instagram.com/"),
    "netflix":          ("Netflix",       "https://www.netflix.com/"),
    "spotify":          ("Spotify",       "https://open.spotify.com/"),
    "hotstar":          ("Hotstar",       "https://www.hotstar.com/"),
    "makemytrip":       ("MakeMyTrip",    "https://www.makemytrip.com/"),
    "irctc":            ("IRCTC",         "https://www.irctc.co.in/"),
    "booking.com":      ("Booking",       "https://www.booking.com/"),
    "swiggy":           ("Swiggy",        "https://www.swiggy.com/"),
    "zomato":           ("Zomato",        "https://www.zomato.com/"),
    "bookmyshow":       ("BookMyShow",    "https://in.bookmyshow.com/"),
    "naukri":           ("Naukri",        "https://www.naukri.com/"),
    "cricbuzz":         ("Cricbuzz",      "https://www.cricbuzz.com/"),
    "quora":            ("Quora",         "https://www.quora.com/"),
    "medium":           ("Medium",        "https://medium.com/"),
    "notion":           ("Notion",        "https://www.notion.so/"),
    "claude":           ("Claude",        "https://claude.ai/"),
    "gemini":           ("Gemini",        "https://gemini.google.com/"),
    "perplexity":       ("Perplexity",    "https://www.perplexity.ai/"),
    "copilot":          ("Copilot",       "https://copilot.microsoft.com/"),
}

# Longest first so "amazon.in" wins over "amazon", "google maps" over "google"
_DESTINATION_KEYS = sorted(_DESTINATIONS, key=len, reverse=True)

_NAV_VERBS = r"(?:open|go\s+to|goto|navigate\s+to|visit|launch|start|browse)\b"
_SEARCH_VERBS = r"(?:search|look\s+up|find|show\s+me|get\s+me)\b"

# Stripping patterns for pure web-search queries (removed navigation/destination wording)
# Verbs that are a command wherever they appear.
_PLAIN_VERBS = (
    r"create|write|generate|compose|produce|summarize|summarise|translate|explain|"
    r"add\s+to\s+cart"
)
# Verbs that are just as often nouns ("the first book", "source code"): these
# only count where a command starts.
_NOUNLIKE_VERBS = (
    r"make|build|develop|design|code|draft|edit|upload|download|send|reply|submit|"
    r"fill|sign\s*up|log\s*in|login|book|buy"
)
_COMMAND_START = r"(?:^\W*|[.,;:!?]\s+|\b(?:and|then|to|please|also|now|you|me|just)\s+)"
_INTERACTION_VERB = re.compile(
    rf"(?:\b(?=(?:{_PLAIN_VERBS})\b)|{_COMMAND_START})"
    rf"(?P<verb>{_PLAIN_VERBS}|(?:{_NOUNLIKE_VERBS}))\b(?!\.\w)",
    re.IGNORECASE,
)

_WEB_QUERY_STRIP = [
    r"^\s*(?:please\s+)?(?:search\s+(?:for\s+)?|look\s+up\s+|find\s+(?:me\s+)?|show\s+me\s+|get\s+me\s+)",
    r"\b(?:on|in|from|using|via|with)\s+(?:google|bing|duckduckgo|ddg|yahoo)\b",
]




class SearchIntelligence:
    """
    Analyzes the raw instruction ONCE, deterministically, before planning.

    Guarantees:
      - A named destination always yields its trusted URL (or nothing).
      - "Open X" NEVER produces a Google query.
      - Web search queries only exist when WEB_SEARCH intent was selected.
      - Website searches use only the subject, never the whole instruction.
    """

    def analyze(self, instruction: str) -> SearchTaskRepresentation:
        rep = SearchTaskRepresentation(raw_instruction=instruction.strip())
        text = instruction.strip()
        low = text.lower()

        # 1. Destination resolution (trusted map only; URLs from user come through planner)
        dest_name, dest_url = self._resolve_destination(low)
        if dest_name:
            rep.destination = Destination(name=dest_name, url=dest_url)
            rep.intents.append("DIRECT_NAVIGATION")

        # 2. URL in the instruction itself is always honored
        url_match = re.search(r"https?://[^\s\"']+", text)
        if url_match:
            rep.intents.append("DIRECT_NAVIGATION")
            dest_name, dest_url = dest_name or _hostname_from_url(url_match.group(0)), url_match.group(0)
            rep.destination = Destination(
                name=dest_name,
                url=dest_url.rstrip(".,;"),
            )

        # 3. Intent + strategy classification
        explicit_web_search = bool(
            re.search(r"\b(?:search|look\s+up|google|find)\b", low) and not dest_name
        ) or bool(re.search(r"\b(?:search)\b", low) and re.search(r"\b(?:on\s+|in\s+|from\s+)?(?:the\s+)?internet\b|world\s*wide\s*web|wide web|on google\b", low))

        website_search = self._extract_website_search(text, dest_name)
        interaction = self._extract_interaction(text, dest_name, bool(website_search))

        if website_search:
            rep.intents.append("WEBSITE_SEARCH")
            rep.website_search_subject = website_search
            rep.search_strategy = "WEBSITE_SEARCH"
            rep.search_required = True

        if interaction:
            for intent in interaction["intents"]:
                if intent not in rep.intents:
                    rep.intents.append(intent)
            rep.interaction_prompt = interaction["prompt"]
            if rep.search_strategy == "NONE":
                rep.search_strategy = "WEBSITE_INTERACTION"

        # Pure web search: search verb present AND no destination interaction/search
        if explicit_web_search and not website_search and not interaction and not rep.destination.url:
            rep.intents.append("WEB_SEARCH")
            rep.search_strategy = "WEB_SEARCH"
            rep.search_required = True
            rep.web_search_query = self._clean_web_query(text)

        if not rep.intents:
            # Nothing recognized: treated as a web search request with a clean query
            rep.intents = ["WEB_SEARCH"]
            rep.search_strategy = "WEB_SEARCH"
            rep.search_required = True
            rep.web_search_query = self._clean_web_query(text)

        rep.success_criteria = self._generate_success_criteria(rep)
        logger.info(
            f"[SearchIntel] '{instruction[:60]}' → strategy={rep.search_strategy} "
            f"dest={rep.destination.url or '-'} subject='{rep.website_search_subject[:40]}' "
            f"query='{rep.web_search_query[:40]}'"
        )
        return rep

    # ── Destination resolution ────────────────────────────────────

    _AMBIGUOUS_KEYS = {"news", "medium"}

    def _resolve_destination(self, low: str) -> tuple[str, str]:
        for key in _DESTINATION_KEYS:
            pattern = r"\b" + re.escape(key).replace(r"\ ", r"\s+")
            if re.search(pattern, low):
                if key in self._AMBIGUOUS_KEYS and not re.search(
                    r"\b(?:open|go\s+to|visit|navigate\s+to|browse|launch)\b[^\n]{0,20}\b"
                    + re.escape(key).replace(r"\ ", r"\s+"),
                    low,
                ):
                    continue
                return _DESTINATIONS[key]
        return ("", "")

    # ── Website search subject extraction ─────────────────────────

    def _extract_website_search(self, text: str, dest_name: str) -> str:
        if not dest_name:
            return ""
        # "... and search(ing)? (for)? X ..." / "search X on <dest>"
        m = re.search(
            r"(?:and|then|&)?\s*(?:search(?:ing)?|find|look\s+(?:up|for))\s+(?:for\s+|up\s+)?"
            r"(.+?)(?=\s*(?:\band\b|\bthen\b|\bos\b|\.|$))",
            text,
            flags=re.IGNORECASE,
        )
        if m:
            subject = m.group(1).strip(" .?!")
        else:
            m2 = re.search(
                r"^\s*(?:search|find|look\s+up)\s+(?:for\s+)?(.+?)\s+(?:on|in|from)\s+\S+",
                text,
                flags=re.IGNORECASE,
            )
            subject = m2.group(1).strip(" .?!") if m2 else ""
        if not subject or not subject.strip():
            return ""
        # Remove leading quantity words like "10 best" → keep but strip filler verbs
        subject = re.sub(
            r"^\s*(?:the\s+|a\s+|an\s+|some\s+)", "", subject, flags=re.IGNORECASE
        )
        return subject or ""

    # ── Interaction extraction (create / write / generate on site) ─

    def _extract_interaction(
        self, text: str, dest_name: str, has_website_search: bool
    ) -> Optional[dict]:
        no_dest = not dest_name
        m = _INTERACTION_VERB.search(text)
        if not m:
            return None
        if no_dest and m.group("verb").lower() not in ("download", "upload"):
            return None

        verb = m.group("verb").lower()
        tail_pos = m.start("verb")
        prompt = text[tail_pos:].strip(" .?!") or text.strip()

        intents = ["WEBSITE_INTERACTION"]
        if verb in ("create", "write", "make", "generate", "build", "develop",
                    "design", "code", "draft", "compose", "produce", "summarize",
                    "summarise", "translate", "explain", "reply", "rewrite", "fix"):
            intents.append("CONTENT_CREATION")
        elif verb in ("download",):
            intents.append("FILE_DOWNLOAD")
        elif verb in ("upload",):
            intents.append("FILE_UPLOAD")
        elif verb in ("send", "submit", "fill", "book", "buy"):
            intents.append("FORM_SUBMISSION")

        return {"intents": intents, "prompt": prompt}

    # ── Query generators ──────────────────────────────────────────

    def _clean_web_query(self, text: str) -> str:
        q = text
        for pat in _WEB_QUERY_STRIP:
            q = re.sub(pat, " ", q, flags=re.IGNORECASE)
        q = re.sub(r"^\s*(?:please|can\s+you|could\s+you)\s+", " ", q, flags=re.IGNORECASE)
        # Remove action/creation clause: "search python tutorials and create a calculator"
        q = re.sub(
            r"\s*(?:and|then)\s+(?:also\s+)?"
            r"(?:open|go\s+to|visit|navigate|create|write|make|generate|build|draft|compose|"
            r"show|get|buy|add|download|upload|send).*$",
            " ",
            q,
            flags=re.IGNORECASE,
        )
        q = " ".join(q.split()).strip(" .?!")
        return q or self._web_subject_fallback(text)

    @staticmethod
    def _web_subject_fallback(text: str) -> str:
        """Keep the instructive nouns of long instructions without action wording."""
        words = [
            w for w in re.findall(r"[A-Za-z0-9+#.]+", text)
        ]
        return " ".join(words[:8])

    # ── Success criteria ──────────────────────────────────────────

    @staticmethod
    def _generate_success_criteria(rep: SearchTaskRepresentation) -> list[str]:
        criteria: list[str] = []
        if "DIRECT_NAVIGATION" in rep.intents:
            criteria.append(
                f"{rep.destination.name or 'The destination site'} is open in the browser"
            )
        if rep.search_strategy == "WEBSITE_SEARCH":
            criteria.append(
                f"Search for \"{rep.website_search_subject}\" was performed inside "
                f"{rep.destination.name or 'the site'}"
            )
            criteria.append("Relevant results from the site are visible")
        elif rep.search_strategy == "WEB_SEARCH":
            criteria.append(f"Web search for \"{rep.web_search_query}\" completed")
            criteria.append("Relevant results are visible and reported")
        if "WEBSITE_INTERACTION" in rep.intents and rep.interaction_prompt:
            criteria.append(f"The interaction was performed and its output is visible: {rep.interaction_prompt}")
        return criteria or ["Complete the user's stated goal"]

    # ── Utility used by the planner fallback ──────────────────────

    def build_fallback_steps(self, rep: SearchTaskRepresentation) -> list[dict]:
        """Return (action, target, value, description) dicts for a no-LLM fallback plan."""
        d = rep.destination.url
        if "DIRECT_NAVIGATION" in rep.intents and d:
            steps = [
                ("navigate", "", d, f"Go to {rep.destination.name}"),
                ("dismiss_popup", "close_popup", "", "Dismiss banners/popups"),
            ]
            if rep.website_search_subject:
                steps += [
                    ("fill", "search_input", rep.website_search_subject,
                     f"Search inside {rep.destination.name} for '{rep.website_search_subject}'"),
                    ("wait", "", "2", "Wait for results"),
                    ("extract", "search results", "5", "Extract results"),
                ]
            elif rep.interaction_prompt:
                steps += [
                    ("fill", "chat_input", rep.interaction_prompt, "Enter the interaction text"),
                    ("click", "send_button", "", "Submit the interaction"),
                    ("wait", "", "3", "Wait for response"),
                ]
            steps.append(("wait", "", "2", "Allow page to settle"))
            return steps
        q = rep.web_search_query or rep.website_search_subject or rep.interaction_prompt or rep.raw_instruction[:60]
        return [
            ("navigate", "", "https://www.google.com", "Go to Google"),
            ("fill", "search_input", q, f"Search for '{q}'"),
            ("wait", "", "2", "Wait for results"),
            ("extract", "search results", "5", "Extract results"),
        ]


def _hostname_from_url(url: str) -> str:
    m = re.search(r"https?://([^/?#]+)", url)
    return m.group(1) if m else url
