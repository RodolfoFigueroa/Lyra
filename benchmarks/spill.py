"""Cost of supplying one large full-invocation table to successive targets."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import ClassVar

from lyra.runtime.local import LocalRunner
from lyra.runtime.result_store import ResultStore
from test_support.retained_input_workloads import retained_inputs, retained_workload
from test_support.spill import BUDGETS, STOPS, TravelTrace, runner


class SpillSuite:
    """Time one target of each unpublished pair in a fresh session per sample."""

    version = "1"
    params: ClassVar = [list(BUDGETS), ["longest", "adjacent"]]
    param_names: ClassVar = ["budget", "target"]
    rounds = 5
    repeat = 1
    number = 1
    warmup_time = 0

    def setup(self, budget: str, target: str) -> None:
        """Prime the shared table only when measuring the second target."""
        self.directory = TemporaryDirectory(prefix="lyra-transit-")
        self.path = Path(self.directory.name) / "results.sqlite"
        self.trace = TravelTrace()
        self.session = runner(self.path, BUDGETS[budget], self.trace).session()
        if target == "adjacent":
            self.first = self.session.evaluate("longest")

    def time_evaluate(self, _budget: str, target: str) -> None:
        """Evaluate and retain the selected result."""
        self.measured = self.session.evaluate(target)

    def teardown(self, _budget: str, target: str) -> None:
        """Finish the pair and verify both summaries and reuse outside timing.

        Raises:
            AssertionError: If either target or the invocation count is incorrect.
        """
        try:
            if target == "longest":
                first, second = self.measured, self.session.evaluate("adjacent")
            else:
                first, second = self.first, self.measured
            if (
                self.trace.invocations != 1
                or first.tables["summary"].value.item() != STOPS - 1
                or second.tables["summary"].value.item() != 2 * (STOPS - 1)
            ):
                msg = "Incorrect travel-time invocation count or target summary"
                raise AssertionError(msg)
        finally:
            self.session.close()
            self.directory.cleanup()


class PartitionSpillSuite:
    """Evaluate, reuse and publish partitions with a shared reference input."""

    version = "1"
    rounds = 2
    repeat = 1
    number = 1
    warmup_time = 0

    def setup(self) -> None:
        """Start a fresh session that spills all retained entries."""
        self.directory = TemporaryDirectory(prefix="lyra-partition-spill-")
        self.path = Path(self.directory.name) / "results.sqlite"
        self.work = retained_workload(derived=False)
        self.inputs = retained_inputs(100, 1000)
        self.session = LocalRunner.from_definitions(
            {"bench": self.work.plugin},
            result_store_path=self.path,
            session_cache_bytes=0,
        ).session()

    def time_evaluate_reuse_publish(self) -> None:
        """Publish the first evaluation after reusing its work in a second."""
        first = self.session.evaluate("root", inputs=self.inputs)
        self.reused = self.session.evaluate("root", inputs=self.inputs)
        self.saved = self.session.publish(first)

    def teardown(self) -> None:
        """Verify handler reuse and the independently readable result.

        Raises:
            AssertionError: If the result or its retained inputs differ.
        """
        try:
            self.session.close()
            job_id = self.saved.metadata.job_id
            with ResultStore.open(self.path) as store:
                rows = store.read_table(job_id, "data")
                owners = store.read_location_input(job_id, "main")
                references = store.read_location_input(job_id, "reference")
            if sum(name == "root" for name, _ in self.work.calls) != 1:
                msg = "Shared partition handler ran more than once"
                raise AssertionError(msg)
            expected_rows = sorted((f"s{i}", "one", 1000) for i in range(100))
            if (
                sorted(rows.itertuples(index=False, name=None)) != expected_rows
                or sorted(self.reused.tables["data"].itertuples(index=False, name=None))
                != expected_rows
                or set(owners.location_id) != set(rows.location_id)
                or set(references.location_id) != {f"r{i}" for i in range(1000)}
            ):
                msg = "Spilled partition results or shared inputs differ"
                raise AssertionError(msg)
        finally:
            self.directory.cleanup()
