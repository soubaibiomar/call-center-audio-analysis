# ruff: noqa: E501 - request bodies are kept on one line each
"""STEP_44 scenario B, driven only through the public HTTP API of a running workspace.

python -m scripts.demo_scenario_b --base http://127.0.0.1:8814 --context .local/step44-ui-context.json \
    --audio .local/step28-speech-fr.wav --out docs/demo/evidence/scenario-b.json

Upload -> transcript correction -> approved reviews with training permission -> dataset
snapshot registered -> the completed training run compared with its baseline -> approval
attempted, refused by the gates, and the candidate rejected. No database access: every step
is a request a client could make, and every response is timed and kept (without transcript
text or tokens).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import requests
from pydantic import TypeAdapter

from ml.datasets.snapshot import SourceRecord, build, card


class Client:
    def __init__(self, base: str, tokens: dict[str, str]) -> None:
        self.base, self.tokens = base.rstrip("/"), tokens
        self.log: list[dict[str, Any]] = []

    def call(
        self, step: str, method: str, path: str, role: str, **kwargs: Any
    ) -> requests.Response:
        started = time.perf_counter()
        response = requests.request(
            method,
            f"{self.base}/api/v1{path}",
            headers={"Authorization": f"Bearer {self.tokens[role]}", "Origin": self.base},
            timeout=300,
            **kwargs,
        )
        self.log.append(
            {
                "step": step,
                "request": f"{method} {path.split('?')[0]}",
                "role": role,
                "status": response.status_code,
                "ms": round((time.perf_counter() - started) * 1000, 1),
            }
        )
        return response


def expect(response: requests.Response, *codes: int) -> Any:
    if response.status_code not in codes:
        raise SystemExit(
            f"{response.request.method} {response.url}: {response.status_code} {response.text[:300]}"
        )
    return response.json() if response.content else None


def run(base: str, context: dict[str, Any], audio: Path) -> dict[str, Any]:
    api = Client(base, context["tokens"])
    started = time.perf_counter()
    out: dict[str, Any] = {"started_at": datetime.now(UTC).isoformat(timespec="seconds")}

    # 1. Upload: real Whisper transcription; the language-model stages have no model here.
    raw = audio.read_bytes()
    upload = api.call(
        "upload", "POST", "/calls/analyze", "agent", files={"audio": (audio.name, raw)}
    )
    out["upload"] = {
        "audio_sha256": hashlib.sha256(raw).hexdigest(),
        "status": upload.status_code,
        "error": (upload.json().get("error", {}) if upload.status_code >= 400 else None),
    }

    # 2. Correction of stored calls: enrol, supervisor edits one segment, submit, admin approves.
    calls = expect(api.call("list calls", "GET", "/calls", "supervisor"), 200)["items"]
    reviewed = []
    for index, row in enumerate(calls[:3]):
        call_id = row["call_id"] if "call_id" in row else row["id"]
        sha = hashlib.sha256(f"demo-audio-{call_id}".encode()).hexdigest()
        item = expect(
            api.call(
                "enrol",
                "POST",
                f"/calls/{call_id}/reviews",
                "admin",
                json={
                    "partition": "train",
                    "audio_sha256": sha,
                    "conversation_key": f"demo-conversation-{index}",
                    "speaker_keys": [f"demo-speaker-{index}"],
                    "consent_to_train": True,
                    "consent_evidence": "Synthetic demo consent recorded for STEP_44, no real person",
                    "source_attested": True,
                    "source_attestation": "Synthetic workspace record created by the demo environment",
                },
            ),
            201,
        )
        payload = item["payload"]
        before = payload["segments"][0]["text"]
        # A reviewer confirms every row: who speaks, and that the text is certain.
        payload["segments"] = [
            seg
            | {
                "uncertain": False,
                "speaker_role": seg["speaker_role"]
                if seg["speaker_role"] != "Unknown"
                else ("Agent" if k % 2 == 0 else "Customer"),
            }
            for k, seg in enumerate(payload["segments"])
        ]
        payload["segments"][0] = payload["segments"][0] | {
            "text": before.rstrip(". ") + " (corrected by supervisor)."
        }
        item = expect(
            api.call(
                "correct",
                "PATCH",
                f"/call-reviews/{item['id']}",
                "supervisor",
                json=payload | {"expected_revision": item["revision"]},
            ),
            200,
        )
        for action, who in (("submit", "supervisor"), ("approve", "admin")):
            item = expect(
                api.call(
                    action,
                    "POST",
                    f"/call-reviews/{item['id']}/decisions",
                    who,
                    json={
                        "action": action,
                        "expected_revision": item["revision"],
                        "rationale": "Demo decision after listening to the synthetic record",
                        "listened_to_audio": True,
                        "observed_audio_sha256": item["source_audio_sha256"],
                        "observed_duration_seconds": item["original"]["duration_seconds"],
                    },
                ),
                200,
            )
        expect(
            api.call(
                "permission",
                "POST",
                "/active-learning/permissions",
                "admin",
                json={
                    "call_id": call_id,
                    "consent_to_train": True,
                    "audio_sha256": sha,
                    "evidence": "Synthetic consent record for the STEP_44 demo",
                },
            ),
            201,
        )
        reviewed.append(
            {
                "call_id": call_id,
                "state": item["state"],
                "eligible_for_training": item["eligible_for_training"],
                "segment_changed": item["payload"]["segments"][0]["text"] != before,
            }
        )
    out["reviews"] = reviewed

    # 3. Snapshot: export permitted records, build a frozen version, register its card.
    body = expect(api.call("export records", "GET", "/training-records", "admin"), 200)
    records = TypeAdapter(list[SourceRecord]).validate_json(json.dumps(body["records"]))
    demo = [
        r for r in records if r.sample_id.removeprefix("call:") in {c["call_id"] for c in reviewed}
    ]
    snapshot = build(records, name="demo-calls", as_of=datetime.now(UTC).date(), seed="step44")
    data = card(snapshot).model_dump(mode="json")
    refused = api.call("register (agent)", "POST", "/dataset-versions", "agent", json=data)
    created = expect(api.call("register", "POST", "/dataset-versions", "admin", json=data), 201)
    out["snapshot"] = {
        "records_exported": len(records),
        "demo_records": len(demo),
        "items": len(snapshot.items),
        "splits": sorted({i.split for i in snapshot.items}),
        "dataset_sha256": data["dataset_sha256"],
        "agent_status": refused.status_code,
        "permitted_percent": created["permitted_percent"],
    }

    # 4. The completed training experiment and its comparison with the baseline.
    runs = expect(api.call("training runs", "GET", "/training-runs", "admin"), 200)["items"]
    out["training_runs"] = [
        {
            k: r.get(k)
            for k in ("id", "status", "verdict", "recommendation", "dataset_sha256", "model_sha256")
            if k in r
        }
        for r in runs
    ]

    # 5. Decision: evaluate, try to approve (the gates must refuse), then reject on the record.
    page = expect(api.call("deployments", "GET", "/model-deployments", "admin"), 200)["items"]
    candidate = next(m for m in page if m["state"] == "candidate")
    evaluated = expect(
        api.call(
            "evaluate",
            "POST",
            f"/model-versions/{candidate['id']}/decisions",
            "admin",
            json={
                "action": "evaluate",
                "expected_sha256": candidate["checksum_sha256"],
                "reason": "STEP_44 demo: compare the trained candidate with its baseline",
            },
        ),
        201,
    )
    approve = api.call(
        "approve (refused)",
        "POST",
        f"/model-versions/{candidate['id']}/decisions",
        "admin",
        json={
            "action": "approve",
            "expected_sha256": candidate["checksum_sha256"],
            "reason": "STEP_44 demo: attempt approval",
        },
    )
    after = next(
        m
        for m in expect(api.call("deployments", "GET", "/model-deployments", "admin"), 200)["items"]
        if m["id"] == candidate["id"]
    )
    rejected = expect(
        api.call(
            "reject",
            "POST",
            f"/model-versions/{candidate['id']}/decisions",
            "admin",
            json={
                "action": "reject",
                "expected_sha256": candidate["checksum_sha256"],
                "reason": "No measurable gain on the frozen test and too few words to judge; kept the current model.",
            },
        ),
        201,
    )
    out["decision"] = {
        "model": {
            "family": candidate["family"],
            "version": candidate["version"],
            "checksum_sha256": candidate["checksum_sha256"],
        },
        "state_after_evaluate": evaluated["state"],
        "gates": evaluated["gates"],
        "approve_status": approve.status_code,
        "approve_blocked_reason": next(
            (b["reason"] for b in after["blocked"] if b["action"] == "approve"), None
        ),
        "state_after_reject": rejected["state"],
        "champion": [
            {"version": m["version"], "state": m["state"]} for m in page if m["state"] == "deployed"
        ],
    }
    out["requests"] = api.log
    out["duration_seconds"] = round(time.perf_counter() - started, 2)
    out["success"] = (
        out["decision"]["approve_status"] == 409
        and out["decision"]["state_after_reject"] == "rejected"
        and out["snapshot"]["agent_status"] == 403
    )
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--context", type=Path, required=True)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if not args.base.startswith(("http://127.0.0.1:", "http://localhost:")):
        raise SystemExit("The demo runs against a local workspace only")
    result = run(args.base, json.loads(args.context.read_text(encoding="utf-8")), args.audio)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(json.dumps(result, indent=2).encode())
    print(
        json.dumps(
            {
                k: result[k]
                for k in ("upload", "snapshot", "decision", "duration_seconds", "success")
            },
            indent=1,
        )[:3000]
    )


if __name__ == "__main__":
    main()
