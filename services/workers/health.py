"""Worker readiness probe for Compose (STEP_41): exit 0 only if the worker can do its job.

A running container is not a ready worker. This checks, with short timeouts, that the
database answers ``SELECT 1``, Redis answers ``PING`` and the object store accepts the runtime
credentials. It prints only which dependency failed, never a URL or credential.
"""

from __future__ import annotations

import sys
from collections.abc import Callable

from services.api.db.settings import database_url
from services.workers.settings import QueueSettings

PROBE_KEY = "tenants/00000000-0000-0000-0000-000000000000/health-probe"


def check_database(url: str) -> None:
    from sqlalchemy import create_engine, text

    engine = create_engine(url, connect_args={"connect_timeout": 3})
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    finally:
        engine.dispose()


def check_redis(settings: QueueSettings) -> None:
    import redis

    redis.Redis.from_url(settings.redis_url, socket_timeout=3).ping()


def check_storage(settings: QueueSettings) -> None:
    """Read a key that never exists: the runtime user may not list the bucket.

    NoSuchKey or AccessDenied prove the store answers and the signature is valid; an unknown
    access key, a bad signature or a missing bucket raise.
    """
    import boto3
    from botocore.config import Config
    from botocore.exceptions import ClientError

    client = boto3.client(
        "s3",
        endpoint_url=settings.endpoint_url,
        aws_access_key_id=settings.access_key,
        aws_secret_access_key=settings.secret_key,
        region_name=settings.region,
        config=Config(
            connect_timeout=3,
            read_timeout=3,
            retries={"max_attempts": 1},
            s3={"addressing_style": "path"},
        ),
    )
    try:
        client.get_object(Bucket=settings.bucket, Key=PROBE_KEY)
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") not in {"NoSuchKey", "AccessDenied"}:
            raise


def main() -> int:
    settings, url = QueueSettings.from_env(), database_url()
    if settings is None or not url:
        print("unready: configuration missing", file=sys.stderr)
        return 1
    queue: QueueSettings = settings
    checks: dict[str, Callable[[], None]] = {
        "database": lambda: check_database(url),
        "redis": lambda: check_redis(queue),
        "object store": lambda: check_storage(queue),
    }
    for name, check in checks.items():
        try:
            check()
        except Exception as error:  # noqa: BLE001 - name the dependency, hide the details
            print(f"unready: {name} ({type(error).__name__})", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
