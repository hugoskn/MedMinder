"""MedMinder ADK agent package. Exposes `root_agent` for `adk web` / `adk run`.

The agent import is tolerant: when google-adk isn't installed (e.g. running the hermetic unit
tests, which only need the pure security/drug modules), importing this package still succeeds and
`root_agent` is None. With ADK installed, `adk web`/`adk run` get the real `root_agent`.
"""
try:
    from . import agent
    from .agent import root_agent
except ModuleNotFoundError:  # google-adk / mcp not installed in this environment
    agent = None
    root_agent = None

__all__ = ["agent", "root_agent"]
