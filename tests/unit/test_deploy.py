"""The container files, checked as text. The image itself is built in CI (phase 8)."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")
COMPOSE = (ROOT / "compose.yaml").read_text(encoding="utf-8")
IGNORE = (ROOT / ".dockerignore").read_text(encoding="utf-8").split()


def test_the_image_has_two_stages_and_runs_without_root() -> None:
    assert len(re.findall(r"^FROM ", DOCKERFILE, re.MULTILINE)) == 2
    users = re.findall(r"^USER (\S+)", DOCKERFILE, re.MULTILINE)
    assert users and users[-1] not in {"root", "0"}


def test_dependencies_come_from_the_lock_file() -> None:
    assert "--locked" in DOCKERFILE


def test_the_models_are_not_in_the_image() -> None:
    assert "FASTEMBED_CACHE_PATH" in DOCKERFILE
    assert "--no-dev" in DOCKERFILE


def test_the_port_is_published_on_the_local_machine_only() -> None:
    ports = re.findall(r'^\s*-\s*"([\d.]+:[^"\s]+:\d+)"\s*$', COMPOSE, re.MULTILINE)
    assert ports
    assert all(p.startswith("127.0.0.1:") for p in ports)


def test_compose_has_no_key_in_it() -> None:
    for line in COMPOSE.splitlines():
        if "API_KEY" in line:
            assert "${" in line or line.rstrip().endswith(("API_KEY", "API_KEY:"))


def test_traces_go_to_a_collector_inside_compose() -> None:
    assert "OTEL_EXPORTER_OTLP_ENDPOINT" in COMPOSE
    assert "jaeger" in COMPOSE


def test_secrets_and_local_state_stay_out_of_the_build_context() -> None:
    for name in (".env", ".git", ".venv", ".cache", "data/raw"):
        assert any(entry.rstrip("/") == name or entry.startswith(name) for entry in IGNORE), name
