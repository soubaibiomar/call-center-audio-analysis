"""Static rules for compose.yaml (STEP_41). `docker compose config` checks the syntax; these
check the decisions: loopback only, health and limits, no inline secrets, GPU exclusivity."""

import re
from pathlib import Path

import pytest
import yaml

SPEC = yaml.safe_load(Path("compose.yaml").read_text(encoding="utf-8"))
SERVICES = SPEC["services"]
ONE_SHOT = {name for name, s in SERVICES.items() if s.get("restart") == "no"}
LONG_RUNNING = set(SERVICES) - ONE_SHOT
GPU = {"worker-gpu", "trainer"}


def env(service):
    return SERVICES[service].get("environment", {}) or {}


def test_one_shot_and_long_running_services_are_the_expected_ones():
    assert ONE_SHOT == {
        "storage-permissions",
        "storage-init",
        "migrate",
        "gpu-lease-init",
        "trainer",
    }
    assert LONG_RUNNING == {"postgres", "redis", "object-store", "api", "frontend", "worker-cpu",
                            "worker-gpu", "mlflow"}  # fmt: skip


@pytest.mark.parametrize("name", sorted(SERVICES))
def test_every_port_is_loopback_and_ollama_is_untouched(name):
    for port in SERVICES[name].get("ports", []):
        assert str(port).startswith("127.0.0.1:"), (name, port)
        assert "11434" not in str(port)
    assert "ollama" not in name


@pytest.mark.parametrize("name", sorted(LONG_RUNNING))
def test_long_running_services_have_health_limits_and_hardening(name):
    service = SERVICES[name]
    assert service.get("healthcheck", {}).get("test"), f"{name} has no health check"
    assert service.get("mem_limit"), f"{name} has no memory limit"
    assert service.get("cap_drop") == ["ALL"]
    assert "no-new-privileges:true" in service.get("security_opt", [])


@pytest.mark.parametrize("name", sorted(SERVICES))
def test_no_credential_is_written_inline(name):
    for key, value in env(name).items():
        if re.search(r"PASSWORD|SECRET|TOKEN|ACCESS_KEY|DATABASE_URL", key):
            assert key.endswith("_FILE") and str(value).startswith("/run/secrets/"), (name, key)
        assert not re.search(r"://[^/\s:@]+:[^@\s]+@", str(value)), (name, key)  # user:pw@host


def test_secret_files_live_in_the_git_ignored_local_folder():
    for name, secret in SPEC["secrets"].items():
        assert secret["file"].startswith("./.local/"), name


def test_gpu_services_are_opt_in_profiles_and_share_one_lease():
    assert SERVICES["worker-gpu"]["profiles"] == ["live"]
    assert SERVICES["trainer"]["profiles"] == ["training"]
    for name in set(SERVICES) - GPU:
        assert "deploy" not in SERVICES[name], f"{name} must not reserve the GPU"
    roles = {}
    for name in GPU:
        command = SERVICES[name]["command"]
        start = command.index("services.gpu_lease")
        roles[name] = command[start + 1]
        assert command[start + 2] == "--"
        assert any(str(v).startswith("gpu_lease:") for v in SERVICES[name]["volumes"])
        assert env(name)["PROJECT28_GPU_LEASE"] == "/run/project28-gpu/lease"
    assert roles == {"worker-gpu": "live", "trainer": "training"}


def test_training_has_no_network_and_cannot_start_by_default():
    assert SERVICES["trainer"]["network_mode"] == "none"
    assert SERVICES["trainer"]["restart"] == "no"


def test_api_waits_for_migrations_and_checks_readiness_not_liveness():
    api = SERVICES["api"]
    assert api["depends_on"]["migrate"]["condition"] == "service_completed_successfully"
    assert "/ready" in " ".join(api["healthcheck"]["test"])


def test_default_llm_endpoint_is_unreachable_until_opted_in():
    assert SERVICES["api"]["environment"]["OLLAMA_BASE_URL"].endswith("http://127.0.0.1:11434/v1}")


def test_compose_project_name_and_preserved_volumes():
    assert SPEC["name"] == "call-center-analysis"
    volumes = SPEC["volumes"]
    assert "project28-stack_postgres_data" in volumes["postgres_data"]["name"]
    assert "project28-stack_redis_data" in volumes["redis_data"]["name"]
    assert "project28-stack_audio_data" in volumes["audio_data"]["name"]


def test_frontend_container_is_hardened_and_waits_for_api():
    frontend = SERVICES["frontend"]
    assert frontend["user"] == "101:101"
    assert frontend["read_only"] is True
    assert frontend["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in frontend["security_opt"]
    assert frontend["pids_limit"] <= 256
    assert any(str(t).startswith("/tmp:") for t in frontend.get("tmpfs", []))
    assert frontend["depends_on"]["api"]["condition"] == "service_healthy"
    assert any(str(p).startswith("127.0.0.1:") and ":8080" in str(p) for p in frontend["ports"])
