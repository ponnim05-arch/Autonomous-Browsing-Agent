"""
config.py — Central configuration for the agent framework.

All settings are read from environment variables (via .env) with sensible
defaults. Instantiate AgentConfig() anywhere in the codebase; it is a
frozen dataclass so it stays immutable after construction.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv


def _is_server_environment() -> bool:
    """Detect if running on a headless Linux server (Render, Docker, CI).

    On these environments, launching a headed browser causes the XServer
    error.  The visible-browser experience is delivered by streaming
    screenshots to the frontend, not by running a headed process.
    """
    # Explicit opt-in via env var (set in render.yaml)
    if os.getenv("RENDER") or os.getenv("IS_SERVER", "").lower() in ("1", "true"):
        return True
    # Linux without a display server
    if sys.platform.startswith("linux") and not os.getenv("DISPLAY"):
        return True
    # Docker container heuristic
    if os.path.exists("/.dockerenv"):
        return True
    return False


IS_SERVER = _is_server_environment()

ENV_PATH_BACKEND = Path(__file__).resolve().parents[2] / ".env"
ENV_PATH_ROOT = Path(__file__).resolve().parents[3] / ".env"


def _reload_env() -> None:
    if ENV_PATH_BACKEND.exists():
        load_dotenv(dotenv_path=ENV_PATH_BACKEND, override=False)
    if ENV_PATH_ROOT.exists():
        load_dotenv(dotenv_path=ENV_PATH_ROOT, override=False)
    load_dotenv(override=False)


_reload_env()


def _env_list(key: str, default: str) -> list[str]:
    """Parse a comma-separated env var into a list."""
    _reload_env()
    raw = os.getenv(key, default)
    return [v.strip() for v in raw.split(",") if v.strip()]


@dataclass
class AgentConfig:
    # ── LLM ────────────────────────────────────────────────────────
    llm_provider: str = field(
        default_factory=lambda: os.getenv("LLM_PROVIDER", "nvidia")
    )
    llm_model: str = field(
        default_factory=lambda: os.getenv("LLM_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b")
    )
    llm_temperature: float = 0.2
    llm_thinking: bool = field(
        default_factory=lambda: os.getenv("LLM_THINKING", "false").lower() == "true"
    )
    llm_reasoning_effort: str = field(
        default_factory=lambda: os.getenv("LLM_REASONING_EFFORT", "low")
    )
    max_tokens_per_call: int = 4096
    llm_timeout_sec: float = field(
        default_factory=lambda: float(os.getenv("LLM_TIMEOUT_SEC", "30"))
    )
    token_budget_per_task: int = 100_000

    # ── Model Routing ──────────────────────────────────────────────
    fast_model: str = field(
        default_factory=lambda: os.getenv("FAST_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b")
    )
    reasoning_model: str = field(
        default_factory=lambda: os.getenv("REASONING_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
    )

    fast_model_max_tokens: int = 1024  # a full plan is ~430
    reasoning_model_max_tokens: int = 4096

    # ── Performance ────────────────────────────────────────────────
    enable_batch_execution: bool = field(
        default_factory=lambda: os.getenv("ENABLE_BATCH_EXECUTION", "true").lower() == "true"
    )
    screenshots_at_checkpoints_only: bool = field(
        default_factory=lambda: os.getenv("SCREENSHOTS_AT_CHECKPOINTS", "true").lower() == "true"
    )

    # ── Experiment ─────────────────────────────────────────────────
    experiment_strategy: str = field(
        default_factory=lambda: os.getenv("EXPERIMENT_STRATEGY", "dynamic")
    )
    auto_escalate_on_retry: bool = True

    # ── Browser ────────────────────────────────────────────────────
    # Unified browser mode: "visible" | "headless" | "cdp"
    # This is the primary control. It derives headless + browser_connection_mode.
    browser_mode: str = field(
        default_factory=lambda: os.getenv("BROWSER_MODE", "visible").lower()
    )
    keep_browser_open: bool = field(
        default_factory=lambda: os.getenv("KEEP_BROWSER_OPEN", "false").lower() == "true"
    )
    headless: bool = field(
        default_factory=lambda: os.getenv("HEADLESS", "false").lower() == "true"
    )
    browser_type: str = field(
        default_factory=lambda: os.getenv("BROWSER_TYPE", "msedge")
    )
    browser_connection_mode: str = field(
        default_factory=lambda: os.getenv("BROWSER_CONNECTION_MODE", "playwright").lower()
    )
    cdp_endpoint: str = field(
        default_factory=lambda: os.getenv("CDP_ENDPOINT", "http://127.0.0.1:9222")
    )
    action_timeout_ms: int = 10_000
    page_load_timeout_ms: int = 30_000
    element_lookup_timeout_ms: int = 4000  # waiting shared by all guesses for one element
    reuse_browser: bool = field(
        default_factory=lambda: os.getenv("REUSE_BROWSER", "false").lower() == "true"
    )

    def __post_init__(self):
        """Derive headless and browser_connection_mode from browser_mode for consistency.

        On server environments (Render, Docker, Linux without DISPLAY), headless
        is forced True regardless of browser_mode to prevent XServer errors.
        The frontend viewport still shows the browser via screenshot streaming.
        """
        mode = self.browser_mode.lower()
        if mode == "visible":
            self.headless = False
            self.browser_connection_mode = "playwright"
        elif mode == "headless":
            self.headless = True
            self.browser_connection_mode = "playwright"
        elif mode == "cdp":
            self.headless = False
            self.browser_connection_mode = "cdp"
        # If browser_mode is not one of the above, fall back to
        # whatever HEADLESS / BROWSER_CONNECTION_MODE env vars provide.

        # Server override: force headless on Linux servers to avoid XServer error.
        # The visible browser experience is achieved by streaming screenshots.
        if IS_SERVER:
            self.headless = True
            if mode != "cdp":
                self.browser_connection_mode = "playwright"
            # Default to bundled chromium on servers (Edge/Chrome not available)
            if self.browser_type in ("msedge", "edge", "chrome", "google-chrome"):
                self.browser_type = "chromium"

    # ── Safety ─────────────────────────────────────────────────────
    # PA mode: allow cart/checkout — only block final payment submission
    block_purchase_urls: list[str] = field(
        default_factory=lambda: _env_list(
            "BLOCK_PURCHASE_URLS", "payment/process,order/confirm,pay/submit,payment/complete"
        )
    )

    # ── Pipeline Limits ────────────────────────────────────────────
    max_retries_per_subtask: int = 3
    max_subtasks_per_task: int = 10
    action_history_window: int = 5       # last N actions included in prompt
    max_interactive_elements: int = 50   # DOM pruning limit (reduced from 200 for token efficiency)

    # ── Storage ────────────────────────────────────────────────────
    storage_backend: str = field(
        default_factory=lambda: os.getenv("STORAGE_BACKEND", "dual")
    )
    db_path: str = field(
        default_factory=lambda: os.getenv("DB_PATH", "data/experiments.db")
    )
    log_dir: str = field(
        default_factory=lambda: os.getenv("LOG_DIR", "logs/runs")
    )
    export_csv_on_complete: bool = True

    # ── API Keys (read-only references) ───────────────────────────
    @property
    def nvidia_api_key(self) -> str:
        _reload_env()
        return os.getenv("NVIDIA_API_KEY", "")

    @property
    def nvidia_fast_api_key(self) -> str:
        _reload_env()
        return os.getenv("NVIDIA_FAST_API_KEY", "")

    @property
    def nvidia_reasoning_api_key(self) -> str:
        _reload_env()
        return os.getenv("NVIDIA_REASONING_API_KEY", "")

    @property
    def nvidia_base_url(self) -> str:
        _reload_env()
        return os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")

    @property
    def gemini_api_key(self) -> str | None:
        _reload_env()
        return os.getenv("GEMINI_API_KEY")

    @property
    def openai_api_key(self) -> str | None:
        _reload_env()
        return os.getenv("OPENAI_API_KEY")

    @property
    def anthropic_api_key(self) -> str | None:
        _reload_env()
        return os.getenv("ANTHROPIC_API_KEY")

    @property
    def supabase_url(self) -> str | None:
        _reload_env()
        return os.getenv("SUPABASE_URL")

    @property
    def supabase_key(self) -> str | None:
        _reload_env()
        return os.getenv("SUPABASE_KEY")

    @property
    def serpapi_key(self) -> str | None:
        _reload_env()
        return os.getenv("SERPAPI_KEY")

    @property
    def google_cse_key(self) -> str | None:
        _reload_env()
        return os.getenv("GOOGLE_CSE_KEY")

    @property
    def google_cse_cx(self) -> str | None:
        _reload_env()
        return os.getenv("GOOGLE_CSE_CX")

    @property
    def bing_search_key(self) -> str | None:
        _reload_env()
        return os.getenv("BING_SEARCH_KEY")


# Singleton instance used throughout the package
default_config = AgentConfig()
