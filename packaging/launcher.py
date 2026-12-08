"""PyInstaller entry point for the RingForge desktop application."""

import sys
from pathlib import Path

WORKER_FLAG = "--ringforge-worker"


def default_workspace() -> Path:
    """A persistent, writable workspace for a double-clicked packaged app."""
    documents = Path.home() / "Documents"
    base = documents if documents.is_dir() else Path.home()
    return base / "RingForge"


def ensure_workspace_argument() -> None:
    """Give the frozen app a user-data workspace instead of its install folder."""
    if not getattr(sys, "frozen", False):
        return
    for arg in sys.argv[1:]:
        if arg == "--workspace" or arg.startswith("--workspace="):
            return
    workspace = default_workspace()
    try:
        workspace.mkdir(parents=True, exist_ok=True)
    except OSError:
        workspace = Path.home()
    sys.argv.extend(["--workspace", str(workspace)])


if __name__ == "__main__":
    if WORKER_FLAG in sys.argv[1:]:
        sys.argv.remove(WORKER_FLAG)
        from ringforge.solver_worker import main as worker_main

        worker_main()
    else:
        from ringforge.desktop.application import main

        ensure_workspace_argument()
        main()
