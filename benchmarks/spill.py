"""Cost of supplying one large full-invocation table to successive targets."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import ClassVar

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
