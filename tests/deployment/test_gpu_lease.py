"""The GPU lease lets exactly one of live inference and training run at a time."""

import subprocess
import sys
import time

import pytest

from services.gpu_lease import BUSY, LeaseBusyError, acquire

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="flock is Linux-only")


def wrapper(role, lease, *command):
    return [sys.executable, "-m", "services.gpu_lease", role, "--", *command]


def test_second_holder_is_refused_and_told_who_holds_it(tmp_path):
    path = tmp_path / "lease"
    first = acquire("live", path)
    with pytest.raises(LeaseBusyError) as busy:
        acquire("training", path)
    assert busy.value.holder["role"] == "live"
    first.close()
    acquire("training", path).close()  # released: the other role may now start


def test_training_cannot_start_while_live_inference_runs(tmp_path):
    env = {"PROJECT28_GPU_LEASE": str(tmp_path / "lease"), "PYTHONPATH": "."}
    live = subprocess.Popen(
        wrapper("live", None, sys.executable, "-c", "import time; time.sleep(5)"),
        env=env,
    )
    try:
        time.sleep(1.5)
        training = subprocess.run(
            wrapper("training", None, sys.executable, "-c", "print('trained')"),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert training.returncode == BUSY
        assert "GPU busy: held by live" in training.stderr
        assert "trained" not in training.stdout  # the command never ran
    finally:
        live.terminate()
        live.wait(10)
    after = subprocess.run(
        wrapper("training", None, sys.executable, "-c", "print('trained')"),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert after.returncode == 0 and "trained" in after.stdout


def test_a_crashed_holder_leaves_no_stale_lease(tmp_path):
    env = {"PROJECT28_GPU_LEASE": str(tmp_path / "lease"), "PYTHONPATH": "."}
    crashed = subprocess.run(
        wrapper("live", None, sys.executable, "-c", "import os; os._exit(9)"), env=env, timeout=30
    )
    assert crashed.returncode == 9  # the child's exit code is passed through
    acquire("training", tmp_path / "lease").close()


def test_unknown_role_is_refused(tmp_path):
    with pytest.raises(ValueError):
        acquire("gaming", tmp_path / "lease")
