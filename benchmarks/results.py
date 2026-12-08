"""Worker execution and bounded public result projections."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import ClassVar
from unittest.mock import Mock, patch

from lyra.contracts.config import LyraConfig, WorkerConfig
from lyra.contracts.references import new_job_id
from lyra.server import worker
from lyra.server.result_projection import project_observation
from test_support.worker_workloads import result_workload


class ResultSuite:
    """Execute queued contracts and inspect complete retained native results."""

    version = "5"
    params: ClassVar[list[int]] = [1000, 10000]

    def setup(self, rows: int) -> None:
        """Prepare the worker workload and isolate its registry and relational store."""
        self.temporary = TemporaryDirectory()
        self.fixture = result_workload(
            rows, Path(self.temporary.name) / "results.sqlite3"
        )
        config = Mock(
            spec=LyraConfig,
            worker=WorkerConfig(),
            jobs=Mock(),
            result_store_path=Path(self.temporary.name) / "results.sqlite3",
            resources={},
        )
        self.registry_patch = patch.object(
            worker,
            "_WORKER_RUNTIME",
            worker.WorkerRuntime(self.fixture.catalog, config),
        )
        self.registry_patch.start()

    def time_worker(self, _rows: int) -> None:
        """Validate accepted job bindings, execute, and serialize native outputs."""
        job_id = new_job_id()
        self.fixture.native.id = job_id
        worker.execute_job(
            self.fixture.envelope | {"job_id": job_id}, self.fixture.native
        )

    def peakmem_worker(self, rows: int) -> None:
        """Measure process memory including worker persistence and fixtures."""
        self.time_worker(rows)

    def time_preview(self, _rows: int) -> None:
        """Build bounded MCP previews and output summaries."""
        project_observation(
            self.fixture.observation.snapshot.job_id, self.fixture.observation
        ).model_dump_json()

    def track_preview_bytes(self, _rows: int) -> int:
        """Return the size of the bounded public projection."""
        return len(
            project_observation(
                self.fixture.observation.snapshot.job_id, self.fixture.observation
            )
            .model_dump_json()
            .encode()
        )

    def teardown(self, _rows: int) -> None:
        """Restore worker globals after each measurement."""
        self.registry_patch.stop()
        self.temporary.cleanup()
