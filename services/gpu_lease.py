"""One GPU, one owner: a lease that keeps training and live inference apart (STEP_41).

Compose profiles decide what *may* start, but nothing in Compose stops someone from starting
both the ``live`` and the ``training`` profile on a 4-8 GB card. Every GPU service therefore
starts through this wrapper::

    python -m services.gpu_lease live -- python -m services.workers.runtime gpu
    python -m services.gpu_lease training -- python -m ml.training.train_asr ...

The wrapper takes an exclusive, non-blocking ``flock`` on a file in a volume shared by all GPU
services. If another service holds it, the wrapper prints who holds it and exits with 75
(``EX_TEMPFAIL``) before any model is loaded. The kernel releases the lock when the holder
dies, so a crash never leaves a stale lease behind.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import IO

if sys.platform == "win32":  # flock exists only on Linux; GPU services run in Linux containers
    raise ImportError("services.gpu_lease needs Linux")
import fcntl  # noqa: E402

BUSY = 75
ROLES = {"live", "training"}
DEFAULT_PATH = Path(os.environ.get("PROJECT28_GPU_LEASE", "/run/project28-gpu/lease"))


class LeaseBusyError(RuntimeError):
    def __init__(self, holder: dict[str, object]) -> None:
        super().__init__(f"GPU is held by {holder.get('role', 'another service')}")
        self.holder = holder


def acquire(role: str, path: Path = DEFAULT_PATH) -> IO[str]:
    """Return the open lease file (keep it open to keep the lease) or raise LeaseBusyError."""
    if role not in ROLES:
        raise ValueError(f"role must be one of {sorted(ROLES)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    # 0666: the live worker and the trainer may run as different users on the same volume.
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o666)
    try:
        os.fchmod(descriptor, 0o666)
    except PermissionError:  # created earlier by the other service: already 0666
        pass
    handle = os.fdopen(descriptor, "r+", encoding="utf-8")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.seek(0)
        try:
            holder = json.loads(handle.read() or "{}")
        except json.JSONDecodeError:
            holder = {}
        handle.close()
        raise LeaseBusyError(holder) from None
    handle.seek(0)
    handle.truncate()
    handle.write(json.dumps({"role": role, "pid": os.getpid(), "since": int(time.time())}))
    handle.flush()
    return handle


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 3 or args[1] != "--":
        print("usage: python -m services.gpu_lease {live|training} -- COMMAND ...", file=sys.stderr)
        return 2
    role, command = args[0], args[2:]
    try:
        lease = acquire(role)
    except LeaseBusyError as busy:
        print(
            f"GPU busy: held by {busy.holder.get('role', 'unknown')} since "
            f"{busy.holder.get('since', '?')}; refusing to start {role}",
            file=sys.stderr,
        )
        return BUSY
    child = subprocess.Popen(command)  # noqa: S603 - the command comes from compose.yaml
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda sig, _frame: child.send_signal(sig))
    try:
        return child.wait()
    finally:
        lease.close()


if __name__ == "__main__":
    raise SystemExit(main())
