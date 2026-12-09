from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_env_example_defines_host_mount_paths_and_runtime_env() -> None:
    contents = _read(ROOT / ".env.example")
    assert "LYRA_CONFIG_FILE=./lyra_data/config/lyra.toml" in contents
    assert "LYRA_AGENT_API_KEY=replace-with-a-random-agent-secret" in contents
    assert "LYRA_ADMIN_API_KEY=replace-with-a-different-admin-secret" in contents
    assert "LYRA_PLUGIN_REPOS" not in contents


def test_dockerfile_declares_lyra_data_layout_and_runtime_packages() -> None:
    contents = _read(ROOT / "Dockerfile")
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
