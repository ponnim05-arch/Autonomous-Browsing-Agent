"""
system_automation — Local system add-on for the Unified Autonomous Computer Agent.
==================================================================================

Adds approved-root file discovery, search, metadata, open/reveal operations and
an environment router for local system tasks, plus a desktop application
launcher (allowlist-based app launch + text input). Web tasks stay in the
browser engine; OS tasks never touch it.
"""

from .app_launcher import launch_and_type
from .permissions import SystemPermissions, get_permissions
from .system_router import SystemAutomationRouter, get_system_router
from .task_classifier import AppIntent, FilesystemIntent, detect_app_intent, detect_filesystem_intent

__all__ = [
    "SystemPermissions",
    "get_permissions",
    "SystemAutomationRouter",
    "get_system_router",
    "FilesystemIntent",
    "detect_filesystem_intent",
    "AppIntent",
    "detect_app_intent",
    "launch_and_type",
]
