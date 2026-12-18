"""Encrypted backups with AES-256-GCM, in chunks (STEP_38).

File layout: b"P28BAK1\n", then for each chunk: 12-byte random nonce, 4-byte big-endian
ciphertext length, ciphertext (with its 16-byte tag). Each chunk authenticates its index and
whether it is the last one, so chunks cannot be reordered, dropped or cut off unnoticed.

The key is 32 random bytes kept in a file outside the backup (base64). Losing the key means
losing the backup; this is intended.
"""

from __future__ import annotations

import argparse
import base64
import os
import struct
from pathlib import Path
from typing import BinaryIO

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"P28BAK1\n"
CHUNK = 1024 * 1024


class BackupError(ValueError):
    """The backup is damaged, truncated, or was encrypted with another key."""


def new_key(path: Path) -> None:
    if path.exists():
        raise FileExistsError(f"{path} already exists; refusing to replace a backup key")
    path.write_bytes(base64.b64encode(AESGCM.generate_key(bit_length=256)) + b"\n")
    try:
        path.chmod(0o600)
    except OSError:  # Windows keeps its own access rules
        pass


def load_key(path: Path) -> bytes:
    key = base64.b64decode(path.read_bytes().strip(), validate=True)
    if len(key) != 32:
        raise BackupError("a backup key must be 32 bytes")
    return key


def _aad(index: int, last: bool) -> bytes:
    return MAGIC + struct.pack(">Q?", index, last)


def encrypt_stream(source: BinaryIO, target: BinaryIO, key: bytes) -> int:
    aes = AESGCM(key)
    target.write(MAGIC)
    index, chunk = 0, source.read(CHUNK)
    while True:
        following = source.read(CHUNK)
        last = not following
        nonce = os.urandom(12)
        sealed = aes.encrypt(nonce, chunk, _aad(index, last))
        target.write(nonce + struct.pack(">I", len(sealed)) + sealed)
        index += 1
        if last:
            return index
        chunk = following


def decrypt_stream(source: BinaryIO, target: BinaryIO, key: bytes) -> int:
    aes = AESGCM(key)
    if source.read(len(MAGIC)) != MAGIC:
        raise BackupError("not a Project 28 encrypted backup")
    index = 0
    while True:
        head = source.read(16)
        if len(head) != 16:
            raise BackupError("the backup is truncated")
        nonce, (size,) = head[:12], struct.unpack(">I", head[12:])
        if size > CHUNK + 16:
            raise BackupError("invalid chunk size")
        sealed = source.read(size)
        if len(sealed) != size:
            raise BackupError("the backup is truncated")
        for last in (False, True):
            try:
                plain = aes.decrypt(nonce, sealed, _aad(index, last))
                break
            except Exception:  # noqa: BLE001 - try the other flag, then fail
                plain = None
        if plain is None:
            raise BackupError("wrong key, or the backup was changed")
        target.write(plain)
        index += 1
        if last:
            if source.read(1):
                raise BackupError("data after the last chunk")
            return index


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["new-key", "encrypt", "decrypt"])
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.action == "new-key":
        new_key(args.key)
        return
    if args.input is None or args.output is None:
        parser.error("--input and --output are required")
    if args.output.exists():
        parser.error("refusing to overwrite the output file")
    key = load_key(args.key)
    with args.input.open("rb") as source, args.output.open("xb") as target:
        (encrypt_stream if args.action == "encrypt" else decrypt_stream)(source, target, key)


if __name__ == "__main__":
    main()
