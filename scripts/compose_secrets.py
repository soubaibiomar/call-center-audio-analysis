"""Create the local secret files Compose mounts (STEP_41). Never overwrites an existing file.

Everything goes to ``.local/compose/`` (git-ignored). Passwords are 32 random URL-safe bytes
from ``secrets``. The OIDC key pair is for the local stack only: the API gets the public key;
the private key stays on the host to issue short local tokens (``scripts/local_identity.py``).
"""

from __future__ import annotations

import argparse
import json
import secrets
import uuid
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

FILES = (
    "postgres_password", "app_db_password", "admin_database_url", "app_database_url",
    "redis.conf", "s3_root_user", "s3_root_password", "s3_access_key", "s3_secret_key",
    "queue_config.json", "oidc_private_key.pem", "oidc_public_key.pem", "tenant_id",
)  # fmt: skip


def write(path: Path, text: str) -> bool:
    if path.exists():
        return False
    path.write_bytes(text.encode("utf-8"))  # LF only: a CR would end up inside passwords
    try:
        path.chmod(0o600)
    except OSError:  # Windows keeps its own folder permissions
        pass
    return True


def create(folder: Path) -> list[str]:
    folder.mkdir(parents=True, exist_ok=True)
    existing = {name: (folder / name).read_text(encoding="utf-8").strip()
                for name in FILES if (folder / name).exists()}  # fmt: skip

    def value(name: str, make: str) -> str:
        return existing.get(name) or make

    pg = value("postgres_password", secrets.token_urlsafe(32))
    app = value("app_db_password", secrets.token_urlsafe(32))
    redis = value("redis_password", secrets.token_urlsafe(32))
    if "redis.conf" in existing:
        redis = existing["redis.conf"].split("requirepass ", 1)[1].split()[0]
    access = value("s3_access_key", "project28-runtime")
    secret = value("s3_secret_key", secrets.token_urlsafe(32))
    tenant = value("tenant_id", str(uuid.uuid4()))
    created = []
    files = {
        "postgres_password": pg,
        "app_db_password": app,
        "admin_database_url": f"postgresql+psycopg://project28:{pg}@postgres:5432/project28",
        "app_database_url": f"postgresql+psycopg://project28_app:{app}@postgres:5432/project28",
        # appendonly keeps queued jobs across a restart; the password guards the socket.
        "redis.conf": f"requirepass {redis}\nappendonly yes\nappendfsync everysec\ndir /data\n",
        "s3_root_user": value("s3_root_user", "project28-root"),
        "s3_root_password": value("s3_root_password", secrets.token_urlsafe(32)),
        "s3_access_key": access,
        "s3_secret_key": secret,
        "queue_config.json": json.dumps(
            {
                "redis_url": f"redis://:{redis}@redis:6379/0",
                "endpoint_url": "http://object-store:9000",
                "access_key": access,
                "secret_key": secret,
                "tenants": [tenant],
            },
            indent=2,
        ),  # fmt: skip
        "tenant_id": tenant,
    }
    for name, text in files.items():
        if write(folder / name, text + ("" if text.endswith("\n") else "\n")):
            created.append(name)
    if not (folder / "oidc_private_key.pem").exists():
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
        public = (
            key.public_key()
            .public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
            .decode()
        )
        write(folder / "oidc_private_key.pem", private)
        write(folder / "oidc_public_key.pem", public)
        created += ["oidc_private_key.pem", "oidc_public_key.pem"]
    return created


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path(".local/compose"))
    args = parser.parse_args(argv)
    created = create(args.folder)
    print(f"created {len(created)} file(s): {', '.join(created) or 'none (all present)'}")


if __name__ == "__main__":
    main()
