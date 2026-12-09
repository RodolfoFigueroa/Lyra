"""Storage cost and failure isolation of shared metric spill files."""

import tempfile
from pathlib import Path
from unittest.mock import Mock

import pytest

from lyra.runtime import local
from lyra.runtime.execution import MetricUnit
from lyra.runtime.local import LocalRunner
from lyra.runtime.session_memo import MemoOwner, SessionMemo
from test_support.retained_input_workloads import retained_inputs, retained_workload
from tests.sqlite_helpers import database

__all__ = ["database"]

pytestmark = pytest.mark.usefixtures("database")

# Large relative to a single output row. Repeating this ID alone in each
# partition would exceed the byte bound below.
REFERENCE_ID = "r" * 32_768


@pytest.fixture
def units(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[MetricUnit]:
    runner = LocalRunner.from_definitions(
        {"bench": retained_workload(derived=False).plugin},
        result_store_path=tmp_path / "store",
    )
    inputs = retained_inputs(8, 1)
    inputs["reference"] = {"provider": "test_units", "ids": [REFERENCE_ID]}
    memo = SessionMemo(256 * 1024**2)
    admitted = Mock(wraps=memo.put)
    monkeypatch.setattr(memo, "put", admitted)
    monkeypatch.setattr(local, "SessionMemo", lambda _budget: memo)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    with runner.session() as session:
        session.evaluate("root", inputs=inputs)
        return [
            call.args[1]
            for call in admitted.call_args_list
            if isinstance(call.args[1], MetricUnit)
        ]


def test_incremental_spill_bytes_exclude_shared_input(
    tmp_path: Path, units: list[MetricUnit]
) -> None:
    memo = SessionMemo(0)
    try:
        memo.put("first", units[0])
        (directory,) = tmp_path.glob("lyra-spill-*")
        first_bytes = sum(path.stat().st_size for path in directory.iterdir())
        for unit in units[1:]:
            memo.put(unit.header.value_key, unit)
        total = sum(path.stat().st_size for path in directory.iterdir())
        assert len(units) == 8
        assert total - first_bytes < (len(units) - 1) * len(REFERENCE_ID)
    finally:
        memo.clear()
    assert not directory.exists()


@pytest.mark.parametrize(
    ("has_sibling", "fail_write"), [(False, 1), (False, 2), (True, 1)]
)
def test_failed_partition_eviction_can_retry(
    tmp_path: Path,
    units: list[MetricUnit],
    monkeypatch: pytest.MonkeyPatch,
    *,
    has_sibling: bool,
    fail_write: int,
) -> None:
    memo = SessionMemo(0)
    with memo.evaluating(MemoOwner(), Mock()):
        if has_sibling:
            memo.put("sibling", units[0])
        memo.budget = 10_000_000
        memo.put("victim", units[1])
        memo.budget = memo.used
        before = memo.used
        old_files = set(tmp_path.glob("lyra-spill-*/*"))
        writes = 0
        write = Path.write_bytes

        def inject(path: Path, data: bytes | memoryview) -> int:
            nonlocal writes
            writes += 1
            if writes == fail_write:
                write(path, b"partial")
                msg = "disk full"
                raise OSError(msg)
            return write(path, data)

        with monkeypatch.context() as patch:
            patch.setattr(Path, "write_bytes", inject)
            with pytest.raises(OSError, match="disk full"):
                memo.put("new", b"new value")
        assert memo.used == before
        assert memo.get("victim", MetricUnit) is units[1]
        assert memo.get("new", bytes) is None
        assert set(tmp_path.glob("lyra-spill-*/*")) == old_files
        memo.put("new", b"new value")
        for key in ("victim", "sibling") if has_sibling else ("victim",):
            recovered = memo.get(key, MetricUnit)
            assert recovered is not None
            assert recovered.inputs is not None
            assert list(recovered.inputs.locations["reference"].frame.location_id) == [
                REFERENCE_ID
            ]
    memo.clear()


@pytest.mark.parametrize("shared", [False, True])
@pytest.mark.parametrize("missing", [False, True])
def test_damaged_partition_or_shared_file_fails_read(
    tmp_path: Path, units: list[MetricUnit], *, shared: bool, missing: bool
) -> None:
    memo = SessionMemo(0)
    try:
        memo.put("first", units[0])
        (spill,) = (
            path
            for path in tmp_path.glob("lyra-spill-*/*")
            if path.name.startswith("shared-") == shared
        )
        if missing:
            spill.unlink()
            failure = pytest.raises(FileNotFoundError)
        else:
            spill.write_bytes(b"corrupt")
            failure = pytest.raises(OSError, match="contents changed")
        with memo.reading(), failure:
            memo.get("first", MetricUnit)
    finally:
        memo.clear()
    assert not spill.parent.exists()


def test_consecutive_partition_reads_share_one_decode_per_scope(
    tmp_path: Path, units: list[MetricUnit], monkeypatch: pytest.MonkeyPatch
) -> None:
    memo = SessionMemo(0)
    try:
        memo.put("a", units[0])
        memo.put("b", units[1])
        (shared,) = tmp_path.glob("lyra-spill-*/shared-*")
        loads = []
        read = Path.read_bytes

        def record_read(path: Path) -> bytes:
            loads.append(path)
            return read(path)

        monkeypatch.setattr(Path, "read_bytes", record_read)
        with memo.reading():
            for key in ("a", "b"):
                assert memo.get(key, MetricUnit) is not None
        assert loads.count(shared) == 1
        # A new scope must validate its own file contents, even on retry.
        shared.write_bytes(b"changed after first read")
        with memo.reading(), pytest.raises(OSError, match="contents changed"):
            memo.get("b", MetricUnit)
    finally:
        memo.clear()
