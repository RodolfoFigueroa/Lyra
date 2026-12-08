import logging
from pathlib import Path
from typing import Annotated, ClassVar
from unittest.mock import Mock

import pandas as pd
import pandera.pandas as pa
import pytest

from lyra.contracts.errors import ResourceConfigurationError
from lyra.contracts.resources import IOConfig, ResourceConfig, SecretReference
from lyra.runtime.local import LocalRunner
from lyra.runtime.planning.catalog import compile_live_catalog
from lyra.runtime.resources import ResourceScope, resolve_secret, resource_invocation
from lyra.sdk.dependencies import Dependency
from lyra.sdk.plugin import PluginDefinition, PluginDefinitionError, metric
from lyra.sdk.resources import BaseIO, Resource
from tests.job_id_helpers import TEST_JOB_ID


class FileSettings(IOConfig):
    path: Path


class FileIO(BaseIO[FileSettings]):
    config_model = FileSettings
    events: ClassVar[list[str]] = []

    def setup(self) -> None:
        self.events.append("setup")

    def close(self) -> None:
        self.events.append("close")

    def read(self) -> pd.DataFrame:
        with self.operation("read"):
            return pd.DataFrame({"value": [self.config.path.read_text()]})


TABLE = pa.DataFrameSchema(
    {"value": pa.Column(str, description="File value", metadata={"unit": None})},
    strict=True,
)


@metric(
    code_revision="1",
    name="resource_source",
    description="Read a file",
    outputs={"source_table": TABLE},
)
def source(files: Annotated[FileIO, Resource("files")]) -> pd.DataFrame:
    return files.read()


@metric(
    code_revision="1",
    name="resource_root",
    description="Reuse the reader",
    inputs={"table": Dependency("source_table", producer="resource_source")},
    outputs={"answer": TABLE},
)
def root(
    table: pd.DataFrame, files: Annotated[FileIO, Resource("files")]
) -> pd.DataFrame:
    assert files.read().equals(table)
    return table


def test_shared_cross_plugin_resource_and_fresh_runs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "input.txt"
    path.write_text("hello")
    FileIO.events.clear()
    runner = LocalRunner.from_definitions(
        {
            "a": PluginDefinition(metrics=[source], resources={"files": FileIO}),
            "b": PluginDefinition(metrics=[root]),
        },
        resource_config={"files": ResourceConfig(config={"path": path})},
    )
    with caplog.at_level(logging.INFO):
        for count in range(2):
            runner.catalog.graph.nodes["resource_source"].node.code_revision = str(
                count
            )
            assert runner.run("resource_root", inputs={}).tables[
                "answer"
            ].value.tolist() == ["hello"]
    assert FileIO.events == ["setup", "close", "setup", "close"]
    events = [
        record.structured_fields
        for record in caplog.records
        if hasattr(record, "structured_fields")
        and isinstance(record.structured_fields, dict)
    ]
    assert [event["node"] for event in events] == [
        "resource_source",
        "resource_root",
    ] * 2
    assert events[0]["job_id"] != events[2]["job_id"]
    assert all(event["duration_seconds"] >= 0 for event in events)


def test_secret_resolution_and_sanitized_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TEST_RESOURCE_SECRET", "private-token")
    path = tmp_path / "secret"
    path.write_text("private-token\n")
    assert (
        resolve_secret(SecretReference(env="TEST_RESOURCE_SECRET")) == "private-token"
    )
    assert resolve_secret(SecretReference(file=path)) == "private-token"
    with pytest.raises(ValueError, match="exactly one"):
        SecretReference(env="x", file=path)
    with (
        ResourceScope({"files": FileIO}).activate(),
        pytest.raises(ResourceConfigurationError) as error,
    ):
        ResourceScope({"files": FileIO}).get("files")
    assert "files" in str(error.value)
    assert "private-token" not in str(error.value)


def test_cleanup_partial_initialization_and_original_failure() -> None:
    events = []
    original = RuntimeError("setup failed")

    class BrokenIO(BaseIO[IOConfig]):
        def setup(self) -> None:
            events.append(self.resource_name)
            raise original

        def close(self) -> None:
            events.append(self.resource_name + " closed")
            message = "cleanup failed"
            raise ValueError(message)

    scope = ResourceScope({"broken": BrokenIO})
    with pytest.raises(RuntimeError) as error, scope.activate():
        scope.get("broken")
    assert error.value is original
    assert events == ["broken", "broken closed"]
    assert not scope.instances


def test_operation_preserves_results_exceptions_and_ignores_logging_failure() -> None:
    io = BaseIO(IOConfig(), {})
    context = Mock(job_id=TEST_JOB_ID, node="node")
    context.logger.info.side_effect = RuntimeError("logging failed")
    value = pd.DataFrame({"x": [1]})
    error = ValueError("operation failed")
    with ResourceScope({}).activate(), resource_invocation(context):
        with io.operation("read"):
            result = value
        assert result is value
        with (
            pytest.raises(ValueError, match="operation failed") as caught,
            io.operation("read"),
        ):
            raise error
    assert caught.value is error
    assert context.logger.info.call_count == 2


def test_nested_invocation_restores_scope_and_reporting_context(
    caplog: pytest.LogCaptureFixture,
) -> None:
    io = BaseIO(IOConfig(), {})
    outer = ResourceScope({})
    inner = ResourceScope({})
    logger = logging.getLogger("test.resources")
    parent = Mock(job_id="parent-job", node="parent", logger=logger)
    child = Mock(job_id="child-job", node="child", logger=logger)
    failure = ValueError("nested failure")
    with caplog.at_level(logging.INFO):
        with outer.activate(), resource_invocation(parent) as scope:
            assert scope is outer
            with (
                pytest.raises(ValueError, match="nested failure"),
                inner.activate(),
                resource_invocation(child) as nested,
                io.operation("nested"),
            ):
                raise failure
            assert nested is inner
            with io.operation("resumed"):
                pass
            with resource_invocation(parent) as restored:
                assert restored is outer
        with io.operation("standalone"):
            pass
    assert [
        (record.name, fields["operation"], fields["job_id"], fields["node"])
        for record in caplog.records
        if isinstance(fields := getattr(record, "structured_fields", None), dict)
    ] == [
        (logger.name, "nested", "child-job", "child"),
        (logger.name, "resumed", "parent-job", "parent"),
        ("lyra.io", "standalone", None, None),
    ]


def test_unused_resources_and_distinct_bindings(tmp_path: Path) -> None:
    settings = ResourceConfig(config={"path": tmp_path})
    FileIO.events.clear()
    scope = ResourceScope(
        {"a": FileIO, "b": FileIO, "unused": FileIO}, {"a": settings, "b": settings}
    )
    with scope.activate():
        assert FileIO.events == []
        first = scope.get("a")
        assert FileIO.events == ["setup"]
        assert scope.get("a") is first
        assert scope.get("b") is not first
    assert FileIO.events == ["setup", "setup", "close", "close"]


def test_incompatible_override_rejected() -> None:
    with pytest.raises(ResourceConfigurationError, match="override"):
        ResourceScope({"files": FileIO}, overrides={"files": BaseIO})


def test_cleanup_continues_after_failure() -> None:
    closed: list[str] = []

    class ClosingIO(BaseIO[IOConfig]):
        def close(self) -> None:
            closed.append(self.resource_name)
            if self.resource_name == "second":
                message = "close failed"
                raise RuntimeError(message)

    scope = ResourceScope({"first": ClosingIO, "second": ClosingIO})
    with pytest.raises(RuntimeError, match="close failed"), scope.activate():
        assert scope.get("first") is not scope.get("second")
    assert closed.count("first") == closed.count("second") == 1


def test_remote_client_fake_and_credentials_are_initialized_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = Mock()
    client.download.return_value = b"content"
    monkeypatch.setenv("IO_TEST_TOKEN", "private-token")

    class RemoteIO(BaseIO[IOConfig]):
        secret_names = ("token",)

        def setup(self) -> None:
            client.authenticate(self.secrets["token"])

        def download(self) -> bytes:
            with self.operation("download"):
                return client.download()

        def close(self) -> None:
            client.close(self.resource_name)

    scope = ResourceScope(
        {"remote": RemoteIO},
        {
            "remote": ResourceConfig(
                secrets={"token": SecretReference(env="IO_TEST_TOKEN")}
            )
        },
    )
    client.authenticate.assert_not_called()
    with scope.activate():
        resource = scope.get("remote")
        assert isinstance(resource, RemoteIO)
        assert resource.download() == b"content"
        assert scope.get("remote") is resource
    client.authenticate.assert_called_once_with("private-token")
    client.close.assert_called_once_with("remote")


@pytest.mark.parametrize("name", ["files", "database"])
def test_resource_names_require_explicit_registration(name: str) -> None:
    @metric(
        code_revision="1",
        name="read_source",
        description="Read source",
        outputs={"answer": TABLE},
    )
    def read_source(reader: Annotated[FileIO, Resource(name)]) -> pd.DataFrame:
        return reader.read()

    with pytest.raises(PluginDefinitionError, match="resource"):
        compile_live_catalog({"reader": PluginDefinition(metrics=[read_source])})
    plugin = PluginDefinition(metrics=[read_source], resources={name: FileIO})
    assert plugin.resources == {name: FileIO}


@pytest.mark.parametrize(
    "source", ["missing_env", "empty_env", "missing_file", "empty_file", "invalid_utf8"]
)
def test_secret_resolution_failures_are_sanitized(
    source: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = "PRIVATE_RESOURCE_REFERENCE"
    path = tmp_path / "private-resource-reference"
    if source.endswith("env"):
        monkeypatch.delenv(name, raising=False)
        if source == "empty_env":
            monkeypatch.setenv(name, " \n")
        reference = SecretReference(env=name)
    else:
        if source == "empty_file":
            path.write_text(" \n")
        elif source == "invalid_utf8":
            path.write_bytes(b"\xff")
        reference = SecretReference(file=path)
    with pytest.raises(ResourceConfigurationError) as caught:
        resolve_secret(reference)
    assert str(caught.value) == (
        "Empty resource credential"
        if source.startswith("empty")
        else "Cannot resolve resource credential"
    )
    assert caught.value.__cause__ is None
