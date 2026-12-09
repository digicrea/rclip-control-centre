"""Small subprocess helpers (no Qt)."""
from __future__ import annotations

import os
import signal
import subprocess


def terminate_group(proc: subprocess.Popen, grace: float = 5.0) -> None:
    """Stop a process started with start_new_session=True, including its children.

    An AppImage starts the real program as a child, so signalling only the
    parent would leave it running. SIGTERM first, SIGKILL after `grace` seconds.
    """
    def _signal(sig: int) -> None:
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass

    _signal(signal.SIGTERM)
    try:
        proc.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        _signal(signal.SIGKILL)
        proc.wait()
