"""Parquet store and command line. Needs PyArrow (the dataset runner image)."""

import json

import pytest

pytest.importorskip("pyarrow")

from ml.datasets import store  # noqa: E402
from ml.datasets.__main__ import main  # noqa: E402
from ml.datasets.fixture import synthetic_records  # noqa: E402
from tests.dataset_versions.test_snapshot import made  # noqa: E402


def test_parquet_round_trip_is_exact_immutable_and_tamper_evident(tmp_path):
    snapshot = made()
    store.save(snapshot, tmp_path / "v1")
    store.save(snapshot, tmp_path / "again")
    assert store.load(tmp_path / "v1") == snapshot
    table = (tmp_path / "v1" / store.TABLE).read_bytes()
    assert table == (tmp_path / "again" / store.TABLE).read_bytes()
    with pytest.raises(FileExistsError):
        store.save(snapshot, tmp_path / "v1")
    header = tmp_path / "v1" / store.HEADER
    data = json.loads(header.read_text())
    header.write_text(json.dumps(data | {"as_of": "2026-12-15"}))
    with pytest.raises(ValueError, match="dataset hash mismatch"):
        store.load(tmp_path / "v1")


def test_command_line_builds_revokes_and_refuses(tmp_path, capsys):
    records, revoked = tmp_path / "records.json", tmp_path / "revoked.txt"
    main(["fixture", "--out", str(records)])
    revoked.write_text("synthetic-001\n")
    common = ["--source", str(records), "--name", "demo", "--seed", "s1", "--as-of", "2026-12-16"]
    v1, v2, ids = str(tmp_path / "v1"), str(tmp_path / "v2"), str(revoked)
    main(["build", *common, "--out", v1, "--card", f"{v1}.json"])
    main(["build", *common, "--out", v2, "--card", f"{v2}.json", "--parent", v1, "--revoked", ids])
    main(["verify", v2, "--today", "2026-12-16", "--revoked", ids])
    with pytest.raises(SystemExit, match="revoked"):
        main(["verify", v1, "--today", "2026-12-16", "--revoked", str(revoked)])
    capsys.readouterr()
    main(["impact", "--revoked", str(revoked), v1, v2])
    assert json.loads(capsys.readouterr().out) == {store.load(tmp_path / "v1").sha256(): 1}


def test_command_line_does_not_echo_rejected_input(tmp_path):
    bad = tmp_path / "bad.json"
    row = synthetic_records(1)[0].model_dump(mode="json") | {"sample_id": "PRIVATE NAME"}
    common = ["--name", "d", "--seed", "s", "--as-of", "2026-12-16", "--out", str(tmp_path / "v"),
              "--card", str(tmp_path / "c.json"), "--source", str(bad)]  # fmt: skip
    for content in ([row], {"records": [], "truncated": True}):
        bad.write_text(json.dumps(content))
        with pytest.raises(SystemExit) as caught:
            main(["build", *common])
        assert "PRIVATE" not in str(caught.value) and "Refused" in str(caught.value)
