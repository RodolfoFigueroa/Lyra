"""Cold evaluation of a fixed geometry diamond at two concurrency limits."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import ClassVar

from test_support.parallel_diamond import runner


class DiamondSuite:
    """Measure one unpublished evaluation in a fresh session."""

    version = "1"
    params: ClassVar = [1, 2]
    param_names: ClassVar = ["max_parallel_metrics"]
    rounds = 1
    repeat = 1
    number = 1
    warmup_time = 0

    def setup(self, max_parallel_metrics: int) -> None:
        """Prepare the fixed inputs, session and private empty store."""
        self.directory = TemporaryDirectory(prefix="lyra-diamond-")
        self.session = runner(
            Path(self.directory.name) / "results.sqlite", max_parallel_metrics
        ).session()

    def time_evaluate(self, _limit: int) -> None:
        """Evaluate both branches and their join."""
        self.session.evaluate("rings")

    def peakmem_evaluate(self, limit: int) -> None:
        """Measure whole-process peak RSS for the same evaluation."""
        self.time_evaluate(limit)

    def teardown(self, _limit: int) -> None:
        """Release the session and its private directory."""
        try:
            self.session.close()
        finally:
            self.directory.cleanup()
