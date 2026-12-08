"""Immutable provider records in the shared relational value store."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, cast

import sqlalchemy as sa
from shapely.errors import GEOSException
from sqlalchemy import exc

from lyra.contracts.provider_scope import RecordIdentity, RecordReferences
from lyra.data.relational import frame_from_rows, rows_from_validated
from lyra.runtime.sqlite_schema import Registration
from lyra.runtime.sqlite_store import DamagedDataError, Header

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    import geopandas as gpd

    from lyra.runtime.planning.provider_registry import RegisteredProvider
    from lyra.runtime.sqlite_store import SQLiteStore


def provider_registration(provider: RegisteredProvider) -> Registration:
    """Return the typed table description shared by both acquisition paths."""
    return Registration.from_description(
        provider.scope.provider_id, "records", provider.schema.storage, kind="provider"
    )


class ProviderRecords:
    """Borrow an initialized store; callers own validated frames and reuse policy."""

    def __init__(self, store: SQLiteStore) -> None:
        """Bind the shared store without database access."""
        self.store = store

    def publish(
        self,
        provider: RegisteredProvider,
        frame: gpd.GeoDataFrame,
        *,
        references: RecordReferences | None = None,
        connection: sa.Connection | None = None,
    ) -> None:
        """Atomically retain a validated batch, keeping previously published values."""
        if frame.empty:
            return
        registration = provider_registration(provider)
        rows = rows_from_validated(frame, provider.schema.storage)
        by_id = {}
        for row in rows:
            record = dict(zip(provider.schema.storage.columns, row, strict=True))
            by_id[record["location_id"]] = record
        keys = self._keys(provider, frame["location_id"], references)
        with self.store.schema_transaction(connection) as writer:
            self.store.register(writer, (registration,))
            data = self.store.layout.tables[registration.key]
            existing = self._read_records(writer, provider, keys, identities_only=True)
            pending = {
                key: by_id[record.location_id]
                for key, record in keys.items()
                if key not in existing
            }
            if not pending:
                return
            writer.execute(
                self.store.layout.results.insert(),
                [Header.for_record(key, keys[key]).record() for key in pending],
            )
            writer.execute(
                self.store.layout.partitions.insert(),
                [
                    {"value_key": key, "location_id": row["location_id"]}
                    for key, row in pending.items()
                ],
            )
            writer.execute(
                data.table.insert(),
                [{data.value_column: key, **row} for key, row in pending.items()],
            )

    @staticmethod
    def _keys(
        provider: RegisteredProvider,
        ids: Iterable[str],
        references: RecordReferences | None,
    ) -> dict[str, RecordIdentity]:
        references = references or RecordReferences(provider.scope)
        if references.base.declaration != provider.scope.declaration:
            msg = "Record references differ from the registered provider scope"
            raise ValueError(msg)
        return references.by_key(ids)

    def lookup(
        self,
        provider: RegisteredProvider,
        ids: Sequence[str],
        *,
        required: bool = False,
        references: RecordReferences | None = None,
        connection: sa.Connection | None = None,
    ) -> gpd.GeoDataFrame:
        """Return retained records in one grouped read, with absent IDs omitted.

        Raises:
            DamagedDataError: If required records or completed record data are damaged.
        """
        keys = self._keys(provider, ids, references)
        if not keys:
            return provider.schema.empty_frame()
        try:
            with self.store.lookup_connection(connection, required=required) as reader:
                if reader is None:
                    return provider.schema.empty_frame()
                records = self._read_records(reader, provider, keys)
            frame = self._frame(provider, list(records.values()))
        except (
            exc.DatabaseError,
            ValueError,
            KeyError,
            TypeError,
            GEOSException,
        ) as error:
            msg = "Damaged provider record data"
            raise DamagedDataError(msg) from error
        if required and len(records) != len(keys):
            msg = "Missing required provider records"
            raise DamagedDataError(msg)
        return frame

    @staticmethod
    def _frame(provider: RegisteredProvider, rows: list[dict]) -> gpd.GeoDataFrame:
        frame = cast(
            "gpd.GeoDataFrame",
            frame_from_rows(
                [
                    tuple(row[name] for name in provider.schema.storage.columns)
                    for row in rows
                ],
                provider.schema.storage,
            ),
        )

        if frame.empty:
            return provider.schema.empty_frame()

        # SQLite uses nullable scalar types for storage. Restore the provider's
        # declared native types before passing retained values to a handler.
        for name, column in provider.schema.schema.columns.items():
            if name == frame.geometry.name:
                continue
            if (
                column.nullable
                and str(column.dtype) in {"bool", "int64"}
                and frame[name].isna().any()
            ):
                continue
            frame[name] = frame[name].astype(column.dtype.type)
        return provider.schema.validate(frame)

    def _read_records(
        self,
        connection: sa.Connection,
        provider: RegisteredProvider,
        keys: dict[str, RecordIdentity],
        *,
        identities_only: bool = False,
    ) -> dict[str, dict]:
        layout = self.store.layout
        headers = list(
            connection.execute(
                sa.select(layout.results).where(layout.results.c.value_key.in_(keys))
            ).mappings()
        )
        if not headers:
            return {}
        registration = provider_registration(provider)
        if self.store.read_registration(connection, registration.key) != registration:
            msg = "Provider schema differs from retained registration"
            raise DamagedDataError(msg)
        data = layout.tables[registration.key]
        found = {row["value_key"] for row in headers}
        for row in headers:
            if Header.from_record(row) != Header.for_record(
                row["value_key"], keys[row["value_key"]]
            ):
                msg = "Provider header scope differs"
                raise DamagedDataError(msg)
        partitions = list(
            connection.execute(
                sa.select(layout.partitions).where(
                    layout.partitions.c.value_key.in_(found)
                )
            ).mappings()
        )
        columns = (
            (data.table.c[data.value_column], data.table.c.location_id)
            if identities_only
            else data.logical_columns
        )
        rows = list(
            connection.execute(
                sa.select(*columns).where(data.table.c[data.value_column].in_(found))
            ).mappings()
        )
        if Counter(row["value_key"] for row in partitions) != Counter(
            dict.fromkeys(found, 1)
        ) or Counter(row[data.value_column] for row in rows) != Counter(
            dict.fromkeys(found, 1)
        ):
            msg = "Provider records require one partition and one row"
            raise DamagedDataError(msg)
        owners = {row["value_key"]: row["location_id"] for row in partitions}
        result = {}
        for row in rows:
            key = row[data.value_column]
            if (
                row["location_id"] != owners[key]
                or row["location_id"] != keys[key].location_id
            ):
                msg = "Invalid provider record structure"
                raise DamagedDataError(msg)
            result[key] = dict(row)
        return result
