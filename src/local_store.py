# SPDX-License-Identifier: MPL-2.0
"""Cross-process guards for the tray, the optional second UI and local agents."""
from __future__ import annotations

import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def exclusive(path: Path, timeout: float = 3):
    # An OS lock, not a PID file: a crashed worker releases the lock automatically.
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            def lock():
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            def lock():
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deadline = time.monotonic() + timeout
        while True:
            try:
                lock()
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise RuntimeError("另一工作台正在处理该任务，请稍后重试。") from exc
                time.sleep(0.05)
        yield


def publish(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".ocs-{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
