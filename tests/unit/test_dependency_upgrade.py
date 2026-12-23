"""Contracts the 2026-12 dependency upgrade must keep: pins, Gradio 6 UI and .env loading."""

import os
import runpy
import tomllib
import warnings
from pathlib import Path
from unittest.mock import MagicMock

import gradio as gr
import pytest
from dotenv import load_dotenv

from src.ui.app_builder import build_app

ROOT = Path(__file__).resolve().parents[2]


def components(ui: gr.Blocks, kind: str) -> list[dict]:
    return [c["props"] for c in ui.get_config_file()["components"] if c["type"] == kind]


def test_ci_and_docker_install_the_same_pins():
    # CI audits requirements.txt; the Docker images install from pyproject.toml.
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert (ROOT / "requirements.txt").read_text(encoding="utf-8").split() == project[
        "dependencies"
    ]


def test_interface_builds_without_deprecated_parameters(db_engine):
    with warnings.catch_warnings():
        # Gradio reports moved, renamed and unimplemented parameters as UserWarning.
        warnings.simplefilter("error", UserWarning)
        warnings.simplefilter("error", DeprecationWarning)
        ui = build_app(MagicMock(langchain_project="test"), MagicMock(), db_engine, MagicMock())
    labels = [tab["label"] for tab in components(ui, "tabitem")]
    assert labels == ["Analyze Call", "All MP3 History", "Observability"]
    transcripts = [box for box in components(ui, "textbox") if box["label"] == "Transcript"]
    assert [box["buttons"] for box in transcripts] == [["copy"], ["copy"]]
    history = components(ui, "dataframe")[0]
    assert history["headers"] == ["Timestamp", "File", "Status", "Overall Score", "Resolution"]
    assert history["interactive"] is False


def test_entrypoint_launches_locally_with_the_soft_theme(monkeypatch, tmp_path):
    for name in ("DATABASE_URL", "DATABASE_URL_FILE", "GRADIO_SERVER_NAME", "SPACE_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "calls.db"))
    monkeypatch.setattr("src.agents.transcription._get_whisper_model", MagicMock())
    launch = MagicMock()
    monkeypatch.setattr(gr.Blocks, "launch", launch)
    runpy.run_path(str(ROOT / "app.py"), run_name="__main__")
    launch.assert_called_once()
    options = launch.call_args.kwargs
    assert isinstance(options["theme"], gr.themes.Soft)
    assert options["server_name"] == "127.0.0.1" and options["ssr_mode"] is False


@pytest.mark.parametrize(
    "existing,expected", [(None, "from-file"), ("from-process", "from-process")]
)
def test_dotenv_never_overrides_the_process_environment(monkeypatch, tmp_path, existing, expected):
    # A deployment that sets ALLOW_CLOUD_LLM_EGRESS=false must win over a stray .env file.
    name = "PROJECT28_SYNTHETIC_DOTENV_PROBE"
    monkeypatch.setenv(name, existing or "")  # registers the cleanup in both cases
    if existing is None:
        monkeypatch.delenv(name)
    (tmp_path / ".env").write_text(f"{name}=from-file\n", encoding="utf-8")
    load_dotenv(tmp_path / ".env")
    assert os.environ[name] == expected
