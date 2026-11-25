"""Unified tool registry and execution logging.

The registry (``registry.py``) declares every external tool once; the logger
(``executions.py``) wraps calls so each one is attributed and summarized in
``tool_executions``. The cycle services, the MCP server and the UI all go
through these modules.
"""

from app.tools.executions import ToolContext, ToolExecutionLogger, redact
from app.tools.registry import (
    REGISTRY,
    ToolSpec,
    get_tool,
    list_tools,
    register,
)

__all__ = [
    "REGISTRY",
    "ToolContext",
    "ToolExecutionLogger",
    "ToolSpec",
    "get_tool",
    "list_tools",
    "redact",
    "register",
]
