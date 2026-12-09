import io
import json
import tomllib
import urllib.request
from pathlib import Path

import pytest
from yaml import safe_load

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_DEPLOYMENT = ROOT / "examples" / "lyra-deployment"
COMPOSE_FILES = [
    EXAMPLE_DEPLOYMENT / "compose.yml",
]
DOCKERFILES = [
    ROOT / "Dockerfile",
    EXAMPLE_DEPLOYMENT / "Dockerfile",
]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_compose_uses_single_lyra_data_volume() -> None:
    for compose_file in COMPOSE_FILES:
        contents = _read(compose_file)
        parsed = safe_load(contents)
        services = parsed["services"]

        assert "lyra_data" in parsed["volumes"]
        for name in ("api", "worker"):
            assert "lyra_data:/lyra_data" in services[name]["volumes"]
        assert "lyra_plugin_catalog" not in contents
        assert "lyra_plugins_" not in contents
        assert "/lyra_cache" not in contents


def test_compose_mounts_config_as_read_only_file() -> None:
    for compose_file in COMPOSE_FILES:
        contents = _read(compose_file)
        services = safe_load(contents)["services"]

        for name in ("api", "worker"):
            volumes = services[name]["volumes"]
            assert any(
                volume.endswith(":/lyra_data/config/lyra.toml:ro")
                and "${LYRA_CONFIG_FILE" in volume
                for volume in volumes
            )
        assert "/lyra_data/state/plugins.toml:" not in contents
        assert "postgres_password" not in contents
        assert "admin_api_key" not in contents


def test_compose_passes_env_backed_runtime_settings() -> None:
    for compose_file in COMPOSE_FILES:
        services = safe_load(_read(compose_file))["services"]
        api_env = services["api"]["environment"]

        assert api_env == {
            "LYRA_AGENT_API_KEY": "${LYRA_AGENT_API_KEY}",
            "LYRA_ADMIN_API_KEY": "${LYRA_ADMIN_API_KEY}",
        }
        assert "environment" not in services["worker"]


def test_compose_launches_shared_worker_with_stop_grace_period() -> None:
    for compose_file in COMPOSE_FILES:
        contents = _read(compose_file)
        services = safe_load(contents)["services"]

        commands = [
            service["command"] for service in services.values() if "command" in service
        ]
        assert commands == ["python -m lyra.server.worker_launcher"]
        assert services["worker"]["stop_grace_period"] == "5h5m"
        assert "LYRA_RUNNER_QUEUES" not in contents
        assert "CELERY_BROKER_URL" not in contents
        assert "LYRA_PLUGIN_REPOS" not in contents
        assert "env_file:" not in contents


def test_compose_workers_start_independently_of_api() -> None:
    for compose_file in COMPOSE_FILES:
        contents = _read(compose_file)
        services = safe_load(contents)["services"]

        assert "healthcheck" in services["api"]
        assert "condition: service_healthy" not in contents
        assert services["worker"]["depends_on"] == {
            "valkey": {"condition": "service_started"}
        }


@pytest.mark.parametrize(
    ("status", "expected_exit"),
    [
        ("ready", 0),
        ("degraded", 1),
        ("not_ready", 1),
    ],
)
def test_compose_api_healthcheck_requires_ready_status(
    monkeypatch: pytest.MonkeyPatch,
    status: str,
    expected_exit: int,
) -> None:
    compose = safe_load(_read(EXAMPLE_DEPLOYMENT / "compose.yml"))
    test_command = compose["services"]["api"]["healthcheck"]["test"]
    assert test_command[:3] == ["CMD", "python", "-c"]
    script = test_command[3]

    captured_urls: list[str] = []

    def fake_urlopen(url: str, *, timeout: float) -> io.BytesIO:
        captured_urls.append(url)
        assert timeout > 0
        return io.BytesIO(json.dumps({"status": status}).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(SystemExit) as exc:
        exec(script, {})  # ruff: ignore[exec-builtin] - executes Compose healthcheck probe

    assert exc.value.code == expected_exit
    assert captured_urls == ["http://localhost:5219/ready"]


def test_example_deployment_declares_client_extra_for_admin_cli() -> None:
    pyproject = tomllib.loads(_read(EXAMPLE_DEPLOYMENT / "pyproject.toml"))
    dependencies = pyproject["project"]["dependencies"]

    assert "lyra[server,client]" in dependencies


def test_env_example_defines_host_mount_paths_and_runtime_env() -> None:
    for env_path, expected_config in [
        (ROOT / ".env.example", "LYRA_CONFIG_FILE=./lyra_data/config/lyra.toml"),
        (EXAMPLE_DEPLOYMENT / ".env.example", "LYRA_CONFIG_FILE=./lyra.toml"),
    ]:
        contents = _read(env_path)

        assert expected_config in contents
        assert "LYRA_AGENT_API_KEY=replace-with-a-random-agent-secret" in contents
        assert "LYRA_ADMIN_API_KEY=replace-with-a-different-admin-secret" in contents
        assert "LYRA_PLUGIN_REPOS" not in contents


@pytest.mark.parametrize(
    "dockerfile",
    DOCKERFILES,
    ids=lambda path: str(path.relative_to(ROOT)),
)
def test_dockerfiles_declare_lyra_data_layout_and_runtime_packages(
    dockerfile: Path,
) -> None:
    contents = _read(dockerfile)
    runtime_stage = contents.split("FROM python:3.11-slim")[-1]

    assert "VOLUME /lyra_data" in contents
    for directory in (
        "/lyra_data/config",
        "/lyra_data/secrets",
        "/lyra_data/cache/jobs",
        "/lyra_data/logs",
    ):
        assert directory in runtime_stage
    assert "/lyra_data/artifacts" not in contents
    assert "/lyra_data/state" not in contents
    assert "VOLUME /lyra_plugin_catalog" not in contents
    assert "VOLUME /lyra_plugins" not in contents
    assert "LYRA_PLUGIN_REPOS" not in contents
    assert "--no-editable" in contents
    assert "PYTHONPATH" not in contents
    assert "ca-certificates" in runtime_stage
    assert "libpq5" in runtime_stage
    assert "/app/.venv /app/.venv" in runtime_stage
    assert "LICENSE" in runtime_stage
    assert 'CMD ["python", "-m", "lyra.server.main"]' in runtime_stage
    assert "COPY src" not in runtime_stage
    assert "git" not in runtime_stage
    assert "/uv" not in runtime_stage


def test_dockerfile_caches_third_party_dependencies_separately() -> None:
    contents = _read(ROOT / "Dockerfile")

    dependency_sync = "uv sync --frozen --no-dev --no-cache --no-install-project"
    assert contents.index(dependency_sync) < contents.index("COPY src/lyra ./src/lyra")


def test_publish_workflows_build_supported_platforms_natively() -> None:
    workflows = [
        ROOT / ".github" / "workflows" / "publish-release.yml",
    ]

    for workflow in workflows:
        contents = _read(workflow)

        assert "uses: docker/github-builder/.github/workflows/build.yml@" in contents
        assert "platforms: linux/amd64,linux/arm64" in contents
        assert "default=ubuntu-24.04" in contents
        assert "linux/arm64=ubuntu-24.04-arm" in contents
        assert "uses: docker/setup-qemu-action" not in contents
