"""SQLite lifecycle and atomic immutable publication shared by value writers."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager, nullcontext
from typing import TYPE_CHECKING, Annotated, Literal, Self

import sqlalchemy as sa
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    model_validator,
)
from sqlalchemy import event, exc
from sqlalchemy.dialects.sqlite import insert

from lyra.contracts.provider_scope import DatasetScope, RecordIdentity
from lyra.runtime.sqlite_schema import Layout, Registration

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path


_DATASET_SCOPE = TypeAdapter(DatasetScope)


class MissingValueError(LookupError):
    """A valid address has no retained value."""


class DamagedDataError(RuntimeError):
    """Required retained data or relationships cannot be read."""


RowCount = Annotated[int, Field(strict=True, ge=0)]


class Header(BaseModel):
    """Completed value identity and concrete correspondence contexts."""

    model_config = ConfigDict(frozen=True)
    value_key: str
    node_id: str
    output_scope: Literal["location", "unpartitioned"]
    owner_scope: DatasetScope | None = None
    target_scope: DatasetScope | None = None
    output_rows: dict[str, RowCount | dict[str, RowCount]] | None = None
    output_registrations: dict[str, str] | None = None

    @model_validator(mode="after")
    def validate_scope(self) -> Header:
        """Require exactly the context supported by the derived output scope.

        Returns:
            The validated header.

        Raises:
            ValueError: If scope and owner disagree.
        """
        if (self.output_scope == "location") != (self.owner_scope is not None) or (
            self.output_scope == "unpartitioned" and self.target_scope is not None
        ):
            msg = "Header owner must match output scope"
            raise ValueError(msg)
        if self.output_rows is not None and (
            not self.output_rows
            or any(
                (not isinstance(count, int) or count < 0)
                if self.output_scope == "unpartitioned"
                else (not isinstance(count, dict) or any(n < 0 for n in count.values()))
                for count in self.output_rows.values()
            )
        ):
            msg = "Invalid metric output row counts"
            raise ValueError(msg)
        if (
            self.output_rows is not None
            and self.target_scope is None
            and (
                self.output_registrations is None
                or self.output_registrations.keys() != self.output_rows.keys()
            )
        ):
            msg = "Incomplete metric output registrations"
            raise ValueError(msg)
        return self

    @classmethod
    def for_record(cls, key: str, record: RecordIdentity) -> Self:
        """Return the immutable completion header for a qualified record."""
        return cls(
            value_key=key,
            node_id=record.scope.provider_id,
            output_scope="location",
            owner_scope=record.scope,
        )

    @classmethod
    def from_record(cls, row: sa.RowMapping) -> Self:
        """Decode completion and concrete scope metadata for identity checks.

        Returns:
            The typed header stored in the supplied row.

        Raises:
            DamagedDataError: If the stored header is malformed.
        """
        data = dict(row)
        try:
            for name in ("owner_scope", "target_scope"):
                if data[name] is not None:
                    data[name] = _DATASET_SCOPE.validate_json(data[name])
            for name in ("output_rows", "output_registrations"):
                if data.get(name) is not None:
                    data[name] = json.loads(data[name])
            return cls.model_validate(data)
        except (TypeError, ValueError) as error:
            msg = f"Damaged value header: {row['value_key']}"
            raise DamagedDataError(msg) from error

    def computation_identity(self) -> Self:
        """Return the requested computation without its published inventory."""
        return self.model_copy(
            update={"output_rows": None, "output_registrations": None}
        )

    def record(self) -> dict:
        """Return native SQL cells with deterministic provider-scope metadata."""
        return {
            "value_key": self.value_key,
            "node_id": self.node_id,
            "output_scope": self.output_scope,
            "owner_scope": _scope_json(self.owner_scope),
            "target_scope": _scope_json(self.target_scope),
            "output_registrations": json.dumps(
                self.output_registrations, sort_keys=True
            )
            if self.output_registrations is not None
            else None,
            "output_rows": None
            if self.output_rows is None
            else json.dumps(self.output_rows, sort_keys=True),
        }


def _scope_json(scope: DatasetScope | None) -> str | None:
    return (
        None
        if scope is None
        else json.dumps(scope.model_dump(mode="json"), sort_keys=True)
    )


def _configure_connection(connection: sqlite3.Connection, _record: object) -> None:
    if sqlite3.sqlite_version_info < (3, 37, 0):
        msg = "Retained result storage requires SQLite 3.37 or newer"
        raise RuntimeError(msg)
    cursor = connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


def select_from_optional_store(
    connection: sa.Connection, table: sa.Table, query: sa.Select
) -> sa.CursorResult:
    """Read from a store whose first schema transaction may still be pending.

    Returns:
        The query result from the caller's connection.

    Raises:
        MissingValueError: If the database has no committed schema.
        OperationalError: If a populated database lacks the table or the read fails.
    """
    try:
        return connection.execute(query)
    except exc.OperationalError as error:
        if not (
            isinstance(error.orig, sqlite3.OperationalError)
            and str(error.orig) == f"no such table: {table.name}"
        ):
            raise
        if (
            connection.exec_driver_sql("SELECT 1 FROM sqlite_schema LIMIT 1").scalar()
            is None
        ):
            msg = "Uninitialized retained store"
            raise MissingValueError(msg) from error
    # Initialization may have committed between the failed read and the schema probe.
    return connection.execute(query)


class SQLiteStore:
    """Explicitly owned engine; catalog construction never opens the store."""

    def __init__(self, path: Path, *, read_only: bool = False) -> None:
        """Configure an engine without initializing schema or opening connections."""
        self.path = path.absolute()
        self.read_only = read_only
        self.layout = Layout()
        self.engine = self._engine(read_only=read_only)
        self._lookup_engine = self.engine if read_only else self._engine(read_only=True)

    def _engine(self, *, read_only: bool) -> sa.Engine:
        database = self.path.as_uri() if read_only else str(self.path)
        engine = sa.create_engine(
            sa.URL.create(
                "sqlite+pysqlite",
                database=database,
                query={"mode": "ro", "uri": "true"} if read_only else {},
            ),
            connect_args={"timeout": 30},
        )
        event.listen(engine, "connect", _configure_connection)
        return engine

    def close(self) -> None:
        """Dispose pooled connections, including after failed operations."""
        self.engine.dispose()
        if self._lookup_engine is not self.engine:
            self._lookup_engine.dispose()

    def __enter__(self) -> Self:
        """Return this explicitly owned store."""
        return self

    def __exit__(self, *_exc: object) -> None:
        """Release the engine on normal and exceptional exit."""
        self.close()

    @contextmanager
    def transaction(self) -> Generator[sa.Connection, None, None]:
        """Serialize writers before checking keys and commit all rows together.

        Yields:
            One connection for bulk statements across any number of values.

        Raises:
            PermissionError: If writes are requested on a read-only store.
        """
        if self.read_only:
            msg = "Store is read-only"
            raise PermissionError(msg)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.engine.connect() as connection:
            previous = self.layout
            try:
                with connection.begin():
                    connection.exec_driver_sql("BEGIN IMMEDIATE")
                    self._initialize_layout(connection)
                    yield connection
            except BaseException:
                self.layout = previous
                raise

    def _initialize_layout(self, connection: sa.Connection) -> None:
        self.layout = Layout()
        self.layout.metadata.create_all(connection)
        self._load_registrations(connection)

    @contextmanager
    def lookup_connection(
        self, connection: sa.Connection | None, *, required: bool = False
    ) -> Generator[sa.Connection | None]:
        """Yield the caller's connection or open a read-only snapshot of existing data.

        Yields:
            A readable connection, or None for an absent optional store.

        Raises:
            DamagedDataError: If a required store is absent.
            OperationalError: If an existing store cannot be opened.
        """
        if connection is not None:
            yield connection
            return
        try:
            reader = self._lookup_engine.connect()
        except exc.OperationalError as error:
            if (
                self.path.exists()
                or getattr(error.orig, "sqlite_errorcode", None)
                != sqlite3.SQLITE_CANTOPEN
            ):
                raise
            if required:
                raise DamagedDataError(str(self.path)) from error
            yield None
            return
        with reader:
            reader.exec_driver_sql("BEGIN")
            try:
                self.load_registrations(
                    (), connection=reader, allow_uninitialized=not required
                )
            except MissingValueError:
                yield None
                return
            yield reader

    def initialize(self, registrations: tuple[Registration, ...] = ()) -> None:
        """Initialize runtime tables and retain schemas once under a writer lock."""
        with self.transaction() as connection:
            self.register(connection, registrations)

    @contextmanager
    def schema_transaction(
        self, connection: sa.Connection | None = None
    ) -> Generator[sa.Connection, None, None]:
        """Borrow a connection from this store's transaction or open a new one.

        Yields:
            A connection for registering tables and publishing their values.

        Raises:
            PermissionError: If the store is read-only.
        """
        if self.read_only:
            msg = "Store is read-only"
            raise PermissionError(msg)
        if connection is not None:
            yield connection
            return
        with self.transaction() as writer:
            yield writer

    def register(
        self, connection: sa.Connection, registrations: tuple[Registration, ...]
    ) -> None:
        """Register new tables in the current schema transaction."""
        new_tables = []
        for registration in registrations:
            exists = registration.key in self.layout.descriptions
            data = self.layout.register(registration)
            if not exists:
                connection.execute(
                    self.layout.registrations.insert(),
                    {
                        "registration_key": registration.key,
                        "description": registration.model_dump_json(),
                    },
                )
                new_tables.append(data.table)
        if new_tables:
            self.layout.metadata.create_all(connection, tables=new_tables)

    def _load_registrations(
        self,
        connection: sa.Connection,
        keys: tuple[str, ...] | None = None,
        *,
        allow_uninitialized: bool = False,
    ) -> None:
        query = sa.select(self.layout.registrations)
        if keys is not None:
            query = query.where(self.layout.registrations.c.registration_key.in_(keys))
        found = set()
        rows = (
            select_from_optional_store(connection, self.layout.registrations, query)
            if allow_uninitialized
            else connection.execute(query)
        )
        for row in rows.mappings():
            found.add(row["registration_key"])
            registration = Registration.model_validate_json(row["description"])
            if registration.key != row["registration_key"]:
                msg = "Damaged schema registration address"
                raise DamagedDataError(msg)
            self.layout.register(registration)
        if keys is not None and found != set(keys):
            msg = "Missing required schema registration"
            raise DamagedDataError(msg)

    def read_registration(self, connection: sa.Connection, key: str) -> Registration:
        """Read a required table schema in the current transaction.

        Returns:
            The retained logical registration.
        """
        self._load_registrations(connection, (key,))
        return self.layout.descriptions[key]

    def load_registrations(
        self,
        keys: tuple[str, ...] | None = None,
        *,
        allow_uninitialized: bool = False,
        connection: sa.Connection | None = None,
    ) -> tuple[Registration, ...]:
        """Read logical schemas without plugins, directory creation, or DDL.

        Returns:
            All retained descriptions and their locally constructed table layouts.

        Raises:
            DamagedDataError: If required schema metadata is missing or invalid.
        """
        try:
            with (
                self.engine.connect() if connection is None else nullcontext(connection)
            ) as reader:
                self._load_registrations(
                    reader, keys, allow_uninitialized=allow_uninitialized
                )
        except (exc.DatabaseError, ValueError) as error:
            msg = "Cannot read retained schema registrations"
            raise DamagedDataError(msg) from error
        return tuple(self.layout.descriptions.values())

    def has_intervention_validation(
        self, key: str, *, connection: sa.Connection | None = None
    ) -> bool:
        """Return whether this base scope and intervention passed validation."""
        column = self.layout.intervention_validations.c.validation_key
        with self.lookup_connection(connection) as reader:
            if reader is None:
                return False
            query = sa.select(column).where(column == key)
            return reader.execute(query).scalar_one_or_none() is not None

    def publish_intervention_validation(
        self, key: str, *, connection: sa.Connection | None = None
    ) -> None:
        """Commit a successful check, allowing concurrent identical publications."""
        table = self.layout.intervention_validations
        statement = insert(table).on_conflict_do_nothing(
            index_elements=[table.c.validation_key]
        )
        with self.schema_transaction(connection) as writer:
            writer.execute(statement, {"validation_key": key})

    def header(
        self, connection: sa.Connection, key: str, *, required: bool = False
    ) -> Header:
        """Read completion without recursively inspecting the value graph.

        Returns:
            A completed header.

        Raises:
            MissingValueError: If an optional value is absent.
            DamagedDataError: If a required reference or stored header is damaged.
        """
        try:
            row = (
                connection.execute(
                    sa.select(self.layout.results).where(
                        self.layout.results.c.value_key == key
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is not None:
                return Header.from_record(row)
        except (exc.DatabaseError, ValidationError, ValueError) as error:
            msg = f"Damaged value header: {key}"
            raise DamagedDataError(msg) from error
        if required:
            raise DamagedDataError(key)
        raise MissingValueError(key)
