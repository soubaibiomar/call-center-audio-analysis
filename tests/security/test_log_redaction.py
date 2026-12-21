"""No token, credential or personal data reaches the logs."""

import logging

import uvicorn.logging

from services.api.security.redaction import install_log_redaction, redact_text

JWT = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJhZG1pbiJ9.c2lnbmF0dXJlLXZhbHVl"  # pragma: allowlist secret
SECRETS = [
    f"Authorization: Bearer {JWT}",
    f"token={JWT}",
    "postgresql+psycopg://project28_app:S3cret-pass@db:5432/project28",  # pragma: allowlist secret
    '{"password": "hunter2-long"}',  # pragma: allowlist secret
    "wss://host/api/v1/live/socket?ticket=AbCdEf123456",
]
PII = ["Rappelez le 06 12 34 56 78", "écrivez à karim.test@example.com"]
HIDDEN = [JWT, "S3cret-pass", "hunter2-long", "AbCdEf123456"]  # pragma: allowlist secret
HIDDEN += ["06 12 34 56 78", "karim.test@example.com"]
LOG_URL = "postgresql://u:pw-very-secret@db/x"  # pragma: allowlist secret


def test_secrets_and_personal_data_are_replaced():
    for line in SECRETS + PII:
        cleaned = redact_text(line)
        for secret in HIDDEN:
            assert secret not in cleaned, (line, cleaned)
    assert redact_text("Job 42 finished in 3.5 s") == "Job 42 finished in 3.5 s"


def test_every_logger_is_covered_including_arguments_and_errors(caplog):
    install_log_redaction()
    install_log_redaction()  # idempotent
    caplog.set_level(logging.DEBUG)
    library = logging.getLogger("some.library")
    library.info("connecting with %s", LOG_URL)
    library.warning("caller said %s", PII[0])
    try:
        raise ValueError(f"bad header Bearer {JWT}")
    except ValueError:
        library.exception("request failed")
    text = caplog.text
    for secret in ("pw-very-secret", "06 12 34 56 78", JWT):
        assert secret not in text
    assert "[REDACTED_CREDENTIALS]" in text and "[REDACTED_PHONE]" in text
    assert "ValueError" in text and "Traceback" not in text


def test_uvicorn_access_5_tuple_is_preserved_and_redacted():
    install_log_redaction()
    logger = logging.getLogger("uvicorn.access")
    record = logger.makeRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        (
            "127.0.0.1:5000",
            "GET",
            "/api/v1/live/socket/abc?ticket=SuperSecret99&x=0612345678",
            "1.1",
            200,
        ),
        None,
    )
    assert isinstance(record.args, tuple) and len(record.args) == 5
    formatter = uvicorn.logging.AccessFormatter(
        '%(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False
    )
    rendered = formatter.formatMessage(record)
    assert "SuperSecret99" not in rendered
    assert "0612345678" not in rendered
    assert "ticket=[REDACTED]" in rendered
    assert "200" in rendered


def test_worker_runtime_installs_log_redaction():
    from pathlib import Path

    source = Path("services/workers/runtime.py").read_text(encoding="utf-8")
    assert "install_log_redaction()" in source


def test_a_rejected_request_does_not_log_its_token(api, caplog):
    install_log_redaction()
    caplog.set_level(logging.DEBUG)
    leaked = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ4In0.bm90LXZhbGlk"  # pragma: allowlist secret
    assert (
        api[0].get("/api/v1/me", headers={"Authorization": f"Bearer {leaked}"}).status_code == 401
    )
    assert api[0].get("/api/v1/me", headers=api[1]("admin")).status_code == 200
    assert leaked not in caplog.text
