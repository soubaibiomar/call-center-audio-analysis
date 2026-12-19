"""Encrypted PostgreSQL backup and restore drill (STEP_40).

Dumps a database with ``pg_dump`` inside the PostgreSQL container, encrypts the dump with
``src.security.backup_crypto``, proves tampering is refused, decrypts, restores into a new
database and compares every table (row count and an order-independent content digest),
the triggers that keep audit tables append-only, and the row-level security policies.
Only the database this script creates is dropped at the end.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.security.backup_crypto import BackupError, decrypt_stream, encrypt_stream, new_key

NAME = re.compile(r"^[a-z0-9_]{1,63}$")


def run(container: str, args: list[str], data: bytes | None = None) -> bytes:
    return subprocess.run(
        ["docker", "exec", "-i", container, *args],
        input=data,
        capture_output=True,
        check=True,
        timeout=600,
    ).stdout


def sql(container: str, user: str, database: str, query: str) -> str:
    out = run(container, ["psql", "-U", user, "-d", database, "-Atq", "-v", "ON_ERROR_STOP=1",
                          "-c", query])  # fmt: skip
    return out.decode().strip()


def fingerprint(container: str, user: str, database: str) -> dict[str, Any]:
    tables = sql(
        container,
        user,
        database,
        "select tablename from pg_tables where schemaname='public' order by 1",
    ).split()
    digest = {}
    for table in tables:
        digest[table] = sql(
            container, user, database,
            f'select count(*) || \':\' || coalesce(md5(string_agg(t::text, \'|\' order by '
            f't::text)), \'-\') from public."{table}" t',
        )  # fmt: skip
    return {
        "tables": digest,
        "triggers": sql(container, user, database,
                        "select string_agg(tgrelid::regclass || '.' || tgname, ',' "
                        "order by tgrelid::regclass::text, tgname) "
                        "from pg_trigger where not tgisinternal"),
        "policies": sql(container, user, database,
                        "select string_agg(tablename || '.' || policyname, ',' "
                        "order by tablename, policyname) "
                        "from pg_policies"),
        "forced_rls": sql(container, user, database,
                          "select count(*) from pg_class where relforcerowsecurity"),
    }  # fmt: skip


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", default="project28-step27-pg")
    parser.add_argument("--user", default="project28")
    parser.add_argument("--source", required=True)
    parser.add_argument("--workdir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if not NAME.match(args.source):
        raise SystemExit("invalid source database name")
    args.workdir.mkdir(parents=True, exist_ok=False)  # a fresh folder per drill
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    target = f"project28_restore_drill_{stamp}"
    timings: dict[str, float] = {}

    started = time.perf_counter()
    dump = run(args.container, ["pg_dump", "-U", args.user, "-Fc", "-d", args.source])
    timings["dump_seconds"] = time.perf_counter() - started
    key_path = args.workdir / "backup.key"
    new_key(key_path)
    key = key_path.read_bytes()

    started = time.perf_counter()
    sealed = io.BytesIO()
    encrypt_stream(io.BytesIO(dump), sealed, _key(key_path))
    timings["encrypt_seconds"] = time.perf_counter() - started
    (args.workdir / "db.dump.p28").write_bytes(sealed.getvalue())

    tampered = bytearray(sealed.getvalue())
    tampered[len(tampered) // 2] ^= 0x01
    try:
        decrypt_stream(io.BytesIO(bytes(tampered)), io.BytesIO(), _key(key_path))
        tamper_refused = False
    except BackupError:
        tamper_refused = True
    truncated_refused = False
    try:
        decrypt_stream(io.BytesIO(sealed.getvalue()[:-20]), io.BytesIO(), _key(key_path))
    except BackupError:
        truncated_refused = True

    recovery_started = time.perf_counter()
    plain = io.BytesIO()
    decrypt_stream(io.BytesIO((args.workdir / "db.dump.p28").read_bytes()), plain, _key(key_path))
    restored_dump = plain.getvalue()
    timings["decrypt_seconds"] = time.perf_counter() - recovery_started
    started = time.perf_counter()
    run(args.container, ["createdb", "-U", args.user, target])
    run(args.container, ["pg_restore", "-U", args.user, "-d", target, "--exit-on-error"],
        restored_dump)  # fmt: skip
    timings["restore_seconds"] = time.perf_counter() - started
    started = time.perf_counter()
    before, after = (fingerprint(args.container, args.user, db) for db in (args.source, target))
    timings["verify_seconds"] = time.perf_counter() - started
    timings["recovery_seconds"] = time.perf_counter() - recovery_started

    append_only = {}
    for table in ("call_annotation_events", "model_decisions", "training_permissions",
                  "coaching_plan_events"):  # fmt: skip
        if before["tables"].get(table, "0:").startswith("0:"):
            continue
        try:
            sql(args.container, args.user, target,
                f'update public."{table}" set created_at = created_at')  # fmt: skip
            append_only[table] = "update allowed"
        except subprocess.CalledProcessError:
            append_only[table] = "update refused"
    mismatched = [t for t in before["tables"] if before["tables"][t] != after["tables"].get(t)]
    run(args.container, ["dropdb", "-U", args.user, target])
    report = {
        "source": args.source,
        "dump_bytes": len(dump),
        "encrypted_bytes": len(sealed.getvalue()),
        "dump_sha256": hashlib.sha256(dump).hexdigest(),
        "restored_sha256_equal": hashlib.sha256(restored_dump).hexdigest()
        == hashlib.sha256(dump).hexdigest(),
        "tamper_refused": tamper_refused,
        "truncation_refused": truncated_refused,
        "tables": len(before["tables"]),
        "rows": sum(int(v.split(":")[0]) for v in before["tables"].values()),
        "tables_mismatched": mismatched,
        "triggers_equal": before["triggers"] == after["triggers"],
        "policies_equal": before["policies"] == after["policies"],
        "forced_rls_tables": after["forced_rls"],
        "append_only_after_restore": append_only,
        "timings": {k: round(v, 3) for k, v in timings.items()},
        "restore_database_dropped": target,
        "key_bytes": len(key),
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


def _key(path: Path) -> bytes:
    from src.security.backup_crypto import load_key

    return load_key(path)


if __name__ == "__main__":
    main()
