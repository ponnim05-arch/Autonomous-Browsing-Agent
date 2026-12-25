"""Uses the computer itself: its files, apps, windows, settings and power.

understanding.py  reads the whole task and checks at the end that all of it is done
computer_agent.py the loop: one action, look at the result, next action
computer.py       the tools, and the questions the user must answer first
windows.py        the part that needs Windows
"""

from .permissions import SystemPermissions, get_permissions
from .system_router import SystemAutomationRouter, get_system_router

__all__ = ["SystemPermissions", "get_permissions", "SystemAutomationRouter", "get_system_router"]
