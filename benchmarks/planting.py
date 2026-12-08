"""Forward evaluation of overlapping planting plans in a single session."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import ClassVar

from test_support.planting import plans, runner


class PlantingSuite:
    """Measure one unpublished evaluation per prepared session."""

    version = "2"
    params: ClassVar = [[100, 1000], ["cold", "repeat", "swap"]]
    param_names: ClassVar = ["sites", "case"]
    number = 1
    repeat = 1
    rounds = 1
    warmup_time = 0
    timeout = 600

    def setup(self, sites: int, case: str) -> None:
        """Prepare both interventions and prime only the repeat and swap sessions."""
        original, swap = plans(sites)
        self.directory = TemporaryDirectory(prefix="lyra-planting-")
        self.session = runner(Path(self.directory.name) / "results.sqlite").session()
        if case != "cold":
            original.evaluate(self.session)
        self.plan = swap if case == "swap" else original

    def time_evaluate(self, _sites: int, _case: str) -> None:
        """Evaluate the selected plan with session reuse enabled."""
        self.plan.evaluate(self.session)

    def peakmem_evaluate(self, sites: int, case: str) -> None:
        """Include preparation and evaluation in whole-process peak RSS."""
        self.time_evaluate(sites, case)

    def teardown(self, _sites: int, _case: str) -> None:
        """Close the session and discard its private store."""
        try:
            self.session.close()
        finally:
            self.directory.cleanup()
