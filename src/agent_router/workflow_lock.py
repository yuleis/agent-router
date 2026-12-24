"""An OS lock is released on process exit, unlike a persisted running flag."""
from contextlib import contextmanager
import os
from pathlib import Path
import re


@contextmanager
def workflow_lock(database: Path, workflow_id: str):
    if not re.fullmatch(r"wf-[0-9a-f]{12}", workflow_id):
        raise ValueError("invalid workflow id")
    directory = database.resolve().parent / ".workflow-locks"
    directory.mkdir(exist_ok=True)
    with (directory / workflow_id).open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("workflow still active or lock unavailable") from exc
        yield
