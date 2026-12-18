"""Encrypted backups: round trip, wrong key, tampering, truncation and reordering."""

import io

import pytest

from src.security import backup_crypto
from src.security.backup_crypto import BackupError, decrypt_stream, encrypt_stream, load_key, main


@pytest.fixture
def small_chunks(monkeypatch):
    monkeypatch.setattr(backup_crypto, "CHUNK", 64)


def seal(data, key):
    out = io.BytesIO()
    encrypt_stream(io.BytesIO(data), out, key)
    return out.getvalue()


def open_(blob, key):
    out = io.BytesIO()
    decrypt_stream(io.BytesIO(blob), out, key)
    return out.getvalue()


def test_round_trip_and_wrong_key(small_chunks):
    key, other = bytes(range(32)), bytes(32)
    data = b"pg_dump output " * 50
    blob = seal(data, key)
    assert data not in blob and b"pg_dump" not in blob
    assert open_(blob, key) == data
    assert open_(seal(b"", key), key) == b""
    with pytest.raises(BackupError, match="wrong key"):
        open_(blob, other)


def test_changes_are_detected(small_chunks):
    key = bytes(range(32))
    blob = seal(b"x" * 300, key)  # 5 chunks of 64 bytes, then the remainder
    record = 12 + 4 + 64 + 16
    head = len(backup_crypto.MAGIC)
    flipped = bytearray(blob)
    flipped[head + 40] ^= 1
    first, second = blob[head : head + record], blob[head + record : head + 2 * record]
    swapped = blob[:head] + second + first + blob[head + 2 * record :]
    cases = {
        "flipped": bytes(flipped),
        "truncated": blob[:-10],
        "last chunk dropped": blob[: head + record],
        "reordered": swapped,
        "extra data": blob + b"!",
        "not a backup": b"hello",
    }
    for name, damaged in cases.items():
        with pytest.raises(BackupError):
            open_(damaged, key)
        assert name


def test_command_line_refuses_to_overwrite(tmp_path):
    key = tmp_path / "backup.key"
    main(["new-key", "--key", str(key)])
    assert len(load_key(key)) == 32
    with pytest.raises(FileExistsError):
        main(["new-key", "--key", str(key)])
    source, sealed, restored = tmp_path / "db.dump", tmp_path / "db.enc", tmp_path / "db.out"
    source.write_bytes(b"synthetic dump")
    main(["encrypt", "--key", str(key), "--input", str(source), "--output", str(sealed)])
    main(["decrypt", "--key", str(key), "--input", str(sealed), "--output", str(restored)])
    assert restored.read_bytes() == b"synthetic dump"
    with pytest.raises(SystemExit):
        main(["encrypt", "--key", str(key), "--input", str(source), "--output", str(sealed)])
