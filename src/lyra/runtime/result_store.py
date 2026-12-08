"""Read-only facade over the shared retained-value store."""

from contextlib import closing, contextmanager
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Self, cast

import pyarrow as pa
from shapely.errors import GEOSException
from sqlalchemy.exc import SQLAlchemyError

from lyra.contracts.errors import (
    LocationInputUnavailableError,
    ReportIntegrityError,
    ReportNotFoundError,
    ResultIntegrityError,
    ResultNotFoundError,
    TargetSelectionError,
)
from lyra.contracts.references import (
    validate_job_id,
    validate_retrieval_name,
)
from lyra.contracts.reports import ExecutionReport, NamedExecutionReport
from lyra.contracts.results import NamedJobDescription, ResultDescription
from lyra.data.arrow_tables import table_batch, table_schema
from lyra.data.geoparquet import export_retained_geoparquet
from lyra.runtime.input_selection import InputRows
from lyra.runtime.location_inputs import _input_traversal
from lyra.runtime.result_descriptions import ResultDescriptions, WrongTargetFormError
from lyra.runtime.results import RunMetadata, RunResult
from lyra.runtime.sqlite_store import DamagedDataError, MissingValueError, SQLiteStore

if TYPE_CHECKING:
    from collections.abc import Generator

    import geopandas as gpd
    import pandas as pd
    from sqlalchemy import Connection

    from lyra.contracts.outputs import OutputMetadata
    from lyra.contracts.provider_scope import DatasetScope
    from lyra.contracts.results import LocationInputDescription
    from lyra.data.results import NativeOutputs
    from lyra.runtime.location_inputs import InputSelection
    from lyra.runtime.output_selection import OutputSelection

    InputMetadata = tuple[
        Connection, LocationInputDescription, tuple[InputSelection, ...]
    ]


class ResultStore:
    """Context-managed, plugin-independent access to retained native results."""

    def __init__(self, store: "SQLiteStore") -> None:
        """Own the configured read-only store."""
        self._store = store
        self._closed = False

    @classmethod
    def open(cls, store_path: str | Path) -> "ResultStore":
        """Return read-only access to an existing store without initializing it.

        Raises:
            FileNotFoundError: If the database path does not exist.
        """
        path = Path(store_path).resolve()
        if not path.exists():
            raise FileNotFoundError(path)
        return cls(SQLiteStore(path, read_only=True))

    def __enter__(self) -> Self:
        """Return this owned reader."""
        return self

    def __exit__(self, *_exc: object) -> None:
        """Release connections on normal and exceptional exits."""
        self.close()

    def close(self) -> None:
        """Release connections; previously returned values remain usable."""
        if not self._closed:
            self._store.close()
            self._closed = True

    @contextmanager
    def _lookup(
        self,
        job_id: str,
        output_name: str | None,
        *,
        input_name: str | None = None,
        target: str | None = None,
    ) -> "Generator[ResultDescriptions]":
        if self._closed:
            msg = "Result store is closed"
            raise RuntimeError(msg)
        validate_job_id(job_id)
        try:
            yield ResultDescriptions(self._store, target=target)
        except WrongTargetFormError as error:
            raise TargetSelectionError(
                job_id, output_name, input_name=input_name, target=target
            ) from error
        except MissingValueError as error:
            raise ResultNotFoundError(
                job_id, output_name, input_name=input_name, target=target
            ) from error
        except (
            DamagedDataError,
            SQLAlchemyError,
            ValueError,
            KeyError,
            TypeError,
            GEOSException,
        ) as error:
            raise ResultIntegrityError(
                job_id, output_name, input_name=input_name, target=target
            ) from error

    def describe_job(self, job_id: str) -> ResultDescription | NamedJobDescription:
        """Return descriptions for every target without loading tables or the report."""
        with self._lookup(job_id, None) as lookup:
            return lookup.describe_job(job_id)

    def describe_result(
        self, job_id: str, *, target: str | None = None
    ) -> ResultDescription:
        """Return complete public metadata without reading tables or report bodies."""
        with self._lookup(job_id, None, target=target) as lookup:
            return lookup.describe(job_id)

    def describe(self, job_id: str, *, target: str | None = None) -> ResultDescription:
        """Return the complete description through the description-only reader."""
        return self.describe_result(job_id, target=target)

    def read_result(self, job_id: str, *, target: str | None = None) -> RunResult:
        """Return native outputs, detached metadata, and an eager complete report.

        The attached metadata retains the local store path for reopening.
        """
        with self._lookup(job_id, None, target=target) as lookup:
            description, report, tables = lookup.read_complete(job_id)
            metadata = lookup.metadata(description, job_id)
            return RunResult(
                tables=tables,
                metadata=RunMetadata(
                    **metadata.model_dump(), store_path=self._store.path
                ),
                report=report,
            )

    def job_outputs(
        self, job_id: str, metric: str, *, target: str | None = None
    ) -> tuple["NativeOutputs", dict[str, "OutputMetadata"]]:
        """Return metric outputs and their declarations for a verified job."""
        with self._lookup(job_id, None, target=target) as lookup:
            return lookup.job_outputs(job_id, metric)

    def read_report(self, job_id: str) -> ExecutionReport | NamedExecutionReport:
        """Return a detached complete report without loading stored output tables.

        Raises:
            RuntimeError: If this reader is closed.
            ReportNotFoundError: If no report is retained for the ID.
            ReportIntegrityError: If the report or final description is damaged.
        """
        if self._closed:
            msg = "Result store is closed"
            raise RuntimeError(msg)
        validate_job_id(job_id)
        try:
            return ResultDescriptions(self._store).read_report(job_id)
        except MissingValueError as error:
            raise ReportNotFoundError(job_id) from error
        except (
            DamagedDataError,
            SQLAlchemyError,
            ValueError,
            KeyError,
            TypeError,
        ) as error:
            raise ReportIntegrityError(job_id) from error

    def read_table(
        self, job_id: str, output_name: str, *, target: str | None = None
    ) -> "pd.DataFrame":
        """Return one independent native output, including typed empty tables."""
        validate_retrieval_name(output_name)
        with self._lookup(job_id, output_name, target=target) as lookup:
            return lookup.read(job_id, output_name)[1][output_name]

    def export_geoparquet(
        self,
        job_id: str,
        output_name: str,
        path: str | Path,
        *,
        target: str | None = None,
    ) -> None:
        """Export one retained spatial output and its description to a local file.

        Requires an existing parent directory and replaces the destination only
        after a successful write. No handlers, providers, or reports are loaded.
        """
        frame = self.read_table(job_id, output_name, target=target)
        description = self.describe(job_id, target=target)
        export_retained_geoparquet(
            frame, description, "metric_output", output_name, path
        )

    def export_location_input_geoparquet(
        self,
        job_id: str,
        input_name: str,
        path: str | Path,
        *,
        target: str | None = None,
    ) -> None:
        """Export a retained input and its complete description to a local file.

        Requires an existing parent directory. Retrieval performs no acquisition;
        the destination is replaced only after the shared writer succeeds.
        """
        frame = self.read_location_input(job_id, input_name, target=target)
        description = self.describe(job_id, target=target)
        export_retained_geoparquet(
            frame, description, "location_input", input_name, path
        )

    def read_location_input(
        self, job_id: str, input_name: str, *, target: str | None = None
    ) -> "gpd.GeoDataFrame":
        """Return a detached geographic input using only retained values."""
        with self._select_location_input(job_id, input_name, target=target) as (
            _,
            selected,
        ):
            return cast("gpd.GeoDataFrame", selected.frame())

    @contextmanager
    def _select_location_input(
        self, job_id: str, input_name: str, *, target: str | None = None
    ) -> "Generator[tuple[LocationInputDescription, InputRows]]":
        with self._location_input_metadata(job_id, input_name, target=target) as (
            connection,
            description,
            selections,
        ):
            yield description, InputRows.prepare(self._store, connection, selections)

    @contextmanager
    def _location_input_metadata(
        self, job_id: str, input_name: str, *, target: str | None = None
    ) -> "Generator[InputMetadata]":
        validate_retrieval_name(input_name)
        with (
            self._lookup(job_id, None, input_name=input_name, target=target) as lookup,
            self._store.engine.connect() as connection,
            _input_traversal(self._store, connection) as inputs,
        ):
            description, selections = lookup.input_selections(
                connection, job_id, input_name, inputs
            )
            if selections[0].description.availability == "not_materialized":
                raise LocationInputUnavailableError(job_id, input_name)
            yield connection, description, selections

    def validate_location_input(
        self, job_id: str, input_name: str, *, target: str | None = None
    ) -> None:
        """Check the saved metadata to confirm that the location input is available."""
        with self._location_input_metadata(job_id, input_name, target=target):
            pass

    def stream_location_input(
        self, job_id: str, input_name: str, *, target: str | None = None
    ) -> "Generator[bytes]":
        """Generate Arrow with lookup/availability preflight before the first chunk.

        Close the generator on early exit. The selection, batches, writer and
        connection remain owned until exhaustion or close, as for output streams.

        Yields:
            Arrow IPC chunks with retained schema and GeoArrow geometry metadata.
        """
        with self._select_location_input(job_id, input_name, target=target) as (
            description,
            selected,
        ):
            yield from self._stream_selection(
                selected,
                provider_scope=description.provider_scope,
                source_scope=description.source_scope,
            )

    def validate_table(
        self, job_id: str, output_name: str, *, target: str | None = None
    ) -> None:
        """Check the saved metadata to confirm that the named output exists."""
        validate_retrieval_name(output_name)
        with self._lookup(job_id, output_name, target=target) as lookup:
            lookup.validate_output_metadata(job_id, output_name)

    def stream_table(
        self, job_id: str, output_name: str, *, target: str | None = None
    ) -> "Generator[bytes]":
        """Yield a complete Arrow IPC stream, owning resources until closed.

        The first chunk validates the lookup and contains the declared schema.
        Subsequent chunks read bounded SQL batches. Consumers must close the
        generator on early exits; normal exhaustion releases all resources.
        """
        validate_retrieval_name(output_name)
        with (
            self._lookup(job_id, output_name, target=target) as lookup,
            lookup.select(job_id, output_name) as selected,
        ):
            yield from self._stream_selection(
                selected, owner_scope=selected.owner_scope
            )

    @staticmethod
    def _stream_selection(
        selected: "OutputSelection | InputRows",
        **scopes: "DatasetScope | None",
    ) -> "Generator[bytes]":
        with (
            closing(selected.batches()) as batches,
            BytesIO() as sink,
        ):
            description = selected.registration.storage_description()
            schema = table_schema(selected.registration.arrow_schema, **scopes)
            with pa.ipc.new_stream(sink, schema) as writer:
                # An empty batch emits the schema before any value reads, including
                # for a known empty output. IPC stream framing is filename agnostic.
                writer.write_batch(
                    pa.RecordBatch.from_arrays(
                        [pa.array([], type=field.type) for field in schema],
                        schema=schema,
                    )
                )
                yield sink.getvalue()
                sink.seek(0)
                sink.truncate()
                for batch in batches:
                    writer.write_batch(table_batch(batch, description, schema))
                    yield sink.getvalue()
                    sink.seek(0)
                    sink.truncate()
            yield sink.getvalue()
