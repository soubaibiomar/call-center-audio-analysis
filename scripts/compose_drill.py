"""Fresh boot, persistence, upgrade and shutdown drill for compose.yaml (STEP_41).

Runs a separate Compose project (``project28-drill``, its own volumes and ports) so it never
touches another stack, and removes that project's containers and volumes at the end. Writes a
JSON report with timings, image sizes, memory footprint and every check.

    python -m scripts.compose_drill --output <file.json>
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import re
import socket
import struct
import subprocess
import time
import urllib.error
import urllib.request
import uuid
import wave
from pathlib import Path

PROJECT = "project28-drill"
API = "http://127.0.0.1:18000"
ENV = {**os.environ, "PROJECT28_API_PORT": "18000", "PROJECT28_POSTGRES_PORT": "25432"}


def compose(*args: str, check: bool = True, timeout: int = 900) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", "-p", PROJECT, *args],
        env=ENV,
        capture_output=True,
        text=True,
        check=check,
        timeout=timeout,
    )


def http(
    method: str,
    path: str,
    token: str = "",
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, bytes, dict[str, str]]:
    request = urllib.request.Request(API + path, data=body, method=method)
    for key, value in ({"Authorization": f"Bearer {token}"} if token else {}).items():
        request.add_header(key, value)
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as error:
        return error.code, error.read(), dict(error.headers)


def wav_bytes(seconds: float = 1.0) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        frames = (
            int(3000 * math.sin(2 * math.pi * 440 * i / 16000)) for i in range(int(16000 * seconds))
        )
        out.writeframes(b"".join(struct.pack("<h", f) for f in frames))
    return buffer.getvalue()


def multipart(data: bytes) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    body = (
        (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="audio"; filename="drill.wav"\r\n'
            "Content-Type: audio/wav\r\n\r\n"
        ).encode()
        + data
        + f"\r\n--{boundary}--\r\n".encode()
    )
    return body, f"multipart/form-data; boundary={boundary}"


def token(role: str = "admin") -> str:
    from scripts.local_identity import token as issue

    return issue(Path(".local/compose"), role, 30)


def wait_ready(limit: float = 300) -> float:
    started = time.perf_counter()
    compose("up", "-d", "--wait", "--wait-timeout", str(int(limit)), timeout=int(limit) + 120)
    return time.perf_counter() - started


def footprint() -> dict[str, str]:
    names = compose("ps", "--format", "{{.Name}}").stdout.split()
    if not names:
        return {}
    out = subprocess.run(
        [
            "docker",
            "stats",
            "--no-stream",
            "--format",
            "{{.Name}} {{.MemUsage}} {{.CPUPerc}}",
            *names,
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return {
        line.split()[0].replace(PROJECT + "-", ""): " ".join(line.split()[1:])
        for line in out.strip().splitlines()
    }


def ollama_listening() -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", 11434)) == 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--keep", action="store_true", help="leave the stack running at the end")
    args = parser.parse_args(argv)
    report: dict[str, object] = {"checks": {}, "timings": {}}
    checks: dict[str, object] = report["checks"]  # type: ignore[assignment]
    timings: dict[str, float] = report["timings"]  # type: ignore[assignment]
    checks["ollama_listening_before"] = ollama_listening()
    compose("down", "-v", "--remove-orphans", check=False)
    try:
        timings["fresh_boot_seconds"] = wait_ready()
        boot = compose(
            "run",
            "--rm",
            "--no-deps",
            "migrate",
            "python",
            "-m",
            "scripts.local_identity",
            "bootstrap",
        )
        checks["identity_bootstrap"] = boot.stdout.strip().split(" with ")[-1]
        admin = token()
        status, body, _ = http("GET", "/ready")
        checks["ready"] = status
        status, body, _ = http("GET", "/api/v1/me", admin)
        checks["me_admin"] = (status, json.loads(body).get("role"))
        checks["unauthenticated_calls"] = http("GET", "/api/v1/calls")[0]
        status, page, _ = http("GET", "/workspace/")
        assets = re.findall(r'(?:src|href)="(/workspace/[^"]+)"', page.decode())
        checks["workspace_index"] = status
        checks["workspace_assets"] = {a: http("GET", a)[0] for a in assets}
        css = [a for a in assets if a.endswith(".css")]
        external = re.findall(
            r"https?://[^\"')\s]+", page.decode() + "".join(http("GET", a)[1].decode() for a in css)
        )
        checks["external_urls_in_index_and_css"] = [u for u in external if "w3.org" not in u]
        checks["review_ui"] = http("GET", "/review-ui/")[0]
        body, content_type = multipart(wav_bytes())
        status, data, _ = http(
            "POST",
            "/api/v1/jobs",
            admin,
            body,
            {"Content-Type": content_type, "Idempotency-Key": "drill-1"},
        )
        job = json.loads(data)
        checks["job_submitted"] = (status, job.get("status"))
        deadline = time.time() + 240
        while time.time() < deadline:
            job = json.loads(http("GET", f"/api/v1/jobs/{job['id']}", admin)[1])
            if job["status"] in {"finished", "failed", "cancelled"}:
                break
            time.sleep(3)
        checks["job_after_processing"] = {
            k: job.get(k) for k in ("status", "error_code", "attempts")
        }
        report["footprint_running"] = footprint()
        started = time.perf_counter()
        compose("restart")
        compose("up", "-d", "--wait", "--wait-timeout", "300")
        timings["restart_seconds"] = time.perf_counter() - started
        again = json.loads(http("GET", f"/api/v1/jobs/{job['id']}", token())[1])
        checks["job_survives_restart"] = (
            again.get("status") == job["status"] and again.get("id") == job["id"]
        )
        checks["idempotent_resubmit_after_restart"] = (
            json.loads(
                http(
                    "POST",
                    "/api/v1/jobs",
                    token(),
                    body,
                    {"Content-Type": content_type, "Idempotency-Key": "drill-1"},
                )[1]
            ).get("id")
            == job["id"]
        )
        # Upgrade: a new image tag recreates every app container; migrations re-run as a no-op.
        version = os.environ.get("PROJECT28_VERSION", "0.41.0")
        subprocess.run(
            ["docker", "tag", f"project28-app:{version}", "project28-app:0.41.1-drill"], check=True
        )
        ENV["PROJECT28_VERSION"] = "0.41.1-drill"
        started = time.perf_counter()
        compose("up", "-d", "--wait", "--wait-timeout", "300")
        timings["upgrade_seconds"] = time.perf_counter() - started
        images = compose("ps", "--format", "{{.Service}} {{.Image}}").stdout
        checks["upgraded_images"] = sorted(
            {line.split()[1] for line in images.splitlines() if "project28-app" in line}
        )
        checks["job_survives_upgrade"] = (
            json.loads(http("GET", f"/api/v1/jobs/{job['id']}", token())[1]).get("id") == job["id"]
        )
        started = time.perf_counter()
        down = compose("down", timeout=300)
        timings["shutdown_seconds"] = time.perf_counter() - started
        checks["shutdown_output_errors"] = [
            line for line in down.stderr.splitlines() if "error" in line.lower()
        ]
        volumes = subprocess.run(
            ["docker", "volume", "ls", "--format", "{{.Name}}"], capture_output=True, text=True
        ).stdout
        checks["volumes_after_down"] = sorted(v for v in volumes.split() if v.startswith(PROJECT))
        timings["warm_boot_seconds"] = wait_ready()
        checks["job_survives_down_up"] = (
            json.loads(http("GET", f"/api/v1/jobs/{job['id']}", token())[1]).get("id") == job["id"]
        )
        checks["ollama_listening_after"] = ollama_listening()
        checks["ports_bound"] = (
            compose("ps", "--format", "{{.Service}} {{.Ports}}").stdout.strip().splitlines()
        )
    finally:
        logs = compose("logs", "--no-color", "--tail", "200", check=False).stdout
        Path(str(args.output).replace(".json", ".logs.txt")).write_text(logs, encoding="utf-8")
        if not args.keep:
            compose("down", "-v", "--remove-orphans", check=False)
            subprocess.run(
                ["docker", "image", "rm", "project28-app:0.41.1-drill"], capture_output=True
            )
    sizes = subprocess.run(
        ["docker", "image", "ls", "--format", "{{.Repository}}:{{.Tag}} {{.Size}}"],
        capture_output=True,
        text=True,
    ).stdout
    report["image_sizes"] = [
        line
        for line in sizes.splitlines()
        if re.match(
            r"(project28-|postgres:17|public.ecr.aws/docker/library/redis|quay.io/minio)", line
        )
    ]
    report["timings"] = {k: round(v, 1) for k, v in timings.items()}
    args.output.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
