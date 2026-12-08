import tempfile
from pathlib import Path

import pytest

from test_support.spill import BUDGETS, STOPS, TravelTrace, runner
from tests.sqlite_helpers import Database, database

__all__ = ["database"]


@pytest.mark.parametrize("budget", BUDGETS)
def test_unpublished_table_reused_from_selected_tier(
    budget: str, database: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    trace = TravelTrace()
    with runner(tmp_path / "results", BUDGETS[budget], trace).session() as session:
        longest = session.evaluate("longest")
        files = list(tmp_path.glob("lyra-spill-*/*"))
        if budget == "spill":
            # The complete table alone exceeds the budget before entry overhead.
            assert BUDGETS[budget] < STOPS**2 * 3 * 8
            assert any(file.stat().st_size >= STOPS**2 * 3 * 8 for file in files)
        else:
            assert not files
        adjacent = session.evaluate("adjacent")
        assert longest.tables["summary"].value.item() == 999
        assert adjacent.tables["summary"].value.item() == 1998
        assert trace.invocations == 1
        assert not any(database.rows.values())
