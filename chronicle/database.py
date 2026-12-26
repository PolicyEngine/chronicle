"""Build a relational Chronicle database artifact.

The database is a Chronicle-owned query surface for source-backed aggregate facts.
It is deterministic output from source artifacts, selectors, and aggregate facts;
a hosted store can mirror this schema later. With the same
Python and SQLite build, identical inputs give byte-identical files:
``ledger_builds.created_at`` comes from ``SOURCE_DATE_EPOCH``, never the wall
clock.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from chronicle.core import AggregateFact, build_aggregate_constraints, build_fact_key
from chronicle.epoch import (
    EMIT_EPOCH,
    HASH_DOMAINS,
    Epoch,
    hash_domain,
    schema_id,
)
from chronicle.sources.cells import (
    SourceCell,
    build_source_cell_key,
    source_cell_to_mapping,
)
from chronicle.sources.rows import (
    SourceColumn,
    SourceRow,
    SourceRowValue,
    build_source_column_key,
    build_source_row_key,
    build_source_row_value_key,
    source_columns_from_source_rows,
    source_row_to_mapping,
)

LEDGER_DB_SCHEMA_VERSION = schema_id("relational", Epoch.LEDGER)
_ROW_VALUE_BATCH_SIZE = 10_000
SOURCE_DATE_EPOCH_ENV = "SOURCE_DATE_EPOCH"
_MAX_SOURCE_DATE_EPOCH = 253_402_300_799  # 9999-12-31T23:59:59Z
# Unix seconds as ``date +%s`` prints them: no sign, no leading zeros.
_SOURCE_DATE_EPOCH_PATTERN = re.compile(r"0|[1-9][0-9]{0,11}")
_UNIX_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class ChronicleDbBuildReport:
    """Counts from building a relational Chronicle DB artifact."""

    build_id: str
    facts_count: int
    constraints_count: int
    source_records_count: int
    source_rows_count: int
    source_columns_count: int
    source_row_values_count: int
    source_cells_count: int
    source_artifacts_count: int

    def to_dict(self) -> dict[str, int | str]:
        """Return a JSON-serializable report."""
        return asdict(self)


def build_chronicle_db(
    facts: list[AggregateFact],
    db_path: str | Path,
    *,
    source_cells: list[SourceCell] | None = None,
    source_rows: list[SourceRow] | None = None,
    build_id: str | None = None,
    replace: bool = False,
    emit_epoch: Epoch | str = EMIT_EPOCH,
    source_date_epoch: int | None = None,
) -> ChronicleDbBuildReport:
    """Build a deterministic SQLite Chronicle database artifact.

    ``emit_epoch`` may be the enum member or its string value. An explicit
    ``build_id`` must carry an accepted build-domain prefix; it is validated
    before the filesystem is touched so a refused call leaves an existing
    database in place.

    ``ledger_builds.created_at`` is ``source_date_epoch`` (Unix seconds) when
    given, else the ``SOURCE_DATE_EPOCH`` environment variable, else the Unix
    epoch, so the same inputs always write the same bytes. A malformed value
    is refused before the filesystem is touched.
    """
    try:
        emit_epoch = Epoch(emit_epoch)
    except ValueError as error:
        raise ValueError(
            f"build_chronicle_db: unknown emit epoch {emit_epoch!r}; expected "
            f"{Epoch.LEDGER.value!r} or {Epoch.CHRONICLE.value!r}"
        ) from error
    cells = source_cells or []
    rows = source_rows or []
    source_row_values_count = sum(len(row.values) for row in rows)
    resolved_build_id = (
        HASH_DOMAINS["build"].key_for_epoch(build_id, emit_epoch)
        if build_id is not None
        else _build_id(facts, cells, rows, epoch=emit_epoch)
    )
    created_at = build_created_at(source_date_epoch)

    path = Path(db_path)
    if path.exists():
        if not replace:
            raise FileExistsError(f"Chronicle DB already exists: {path}")
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Sort references, leaving caller lists and lineage ordinals intact.
    rows = sorted(rows, key=lambda row: build_source_row_key(row, epoch=emit_epoch))
    cells = sorted(
        cells, key=lambda cell: build_source_cell_key(cell, epoch=emit_epoch)
    )
    columns = source_columns_from_source_rows(rows)
    columns.sort(key=lambda column: build_source_column_key(column, epoch=emit_epoch))

    # Preserve row precedence over cells for shared hashes. Within each
    # group the lowest primary key supplies metadata, including column names.
    artifacts = {}
    for row in rows:
        artifacts.setdefault(row.artifact.sha256, row.artifact)
    for cell in cells:
        artifacts.setdefault(cell.artifact.sha256, cell.artifact)

    facts = sorted(facts, key=lambda fact: build_fact_key(fact, epoch=emit_epoch))
    # The lowest fact key supplies conflicting record counts. For alignment
    # evidence it breaks ties only after table position and source record ID.
    records = {}
    constraints_count = 0
    for fact in facts:
        constraints_count += len(build_aggregate_constraints(fact))
        if fact.source_record_id is not None:
            records.setdefault(fact.source_record_id, fact)

    # sqlite3's context manager only commits or rolls back; closing() also
    # releases the file, so a caller can delete it as soon as this returns.
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("PRAGMA foreign_keys = ON")
        _create_schema(connection)
        _insert_build(
            connection,
            build_id=resolved_build_id,
            created_at=created_at,
            facts_count=len(facts),
            constraints_count=constraints_count,
            source_records_count=len(records),
            source_rows_count=len(rows),
            source_columns_count=len(columns),
            source_row_values_count=source_row_values_count,
            source_cells_count=len(cells),
            source_artifacts_count=len(artifacts),
            emit_epoch=emit_epoch,
        )
        for sha256 in sorted(artifacts):
            _insert_source_artifact(connection, artifacts[sha256])
        _insert_source_rows(connection, rows, emit_epoch=emit_epoch)
        _insert_source_columns(connection, columns, emit_epoch=emit_epoch)
        _insert_source_row_values(
            connection,
            rows,
            columns,
            emit_epoch=emit_epoch,
        )
        _insert_source_cells(connection, cells, emit_epoch=emit_epoch)
        for record_id in sorted(records):
            _insert_source_record(
                connection, records[record_id], resolved_build_id, emit_epoch
            )
        _insert_concept_alignments(connection, facts, resolved_build_id)
        _insert_facts(
            connection,
            facts,
            resolved_build_id,
            emit_epoch=emit_epoch,
        )
        _create_indexes(connection)
        connection.commit()

    return ChronicleDbBuildReport(
        build_id=resolved_build_id,
        facts_count=len(facts),
        constraints_count=constraints_count,
        source_records_count=len(records),
        source_rows_count=len(rows),
        source_columns_count=len(columns),
        source_row_values_count=source_row_values_count,
        source_cells_count=len(cells),
        source_artifacts_count=len(artifacts),
    )


def _create_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE ledger_builds (
            build_id TEXT PRIMARY KEY,
            schema_version TEXT NOT NULL,
            created_at TEXT NOT NULL,
            facts_count INTEGER NOT NULL,
            constraints_count INTEGER NOT NULL,
            source_records_count INTEGER NOT NULL,
            source_rows_count INTEGER NOT NULL,
            source_columns_count INTEGER NOT NULL,
            source_row_values_count INTEGER NOT NULL,
            source_cells_count INTEGER NOT NULL,
            source_artifacts_count INTEGER NOT NULL
        );

        CREATE TABLE build_artifacts (
            build_artifact_key TEXT PRIMARY KEY,
            build_id TEXT NOT NULL REFERENCES ledger_builds(build_id),
            artifact_kind TEXT NOT NULL,
            artifact_name TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            r2_bucket TEXT,
            r2_key TEXT,
            r2_uri TEXT
        );

        CREATE TABLE source_artifacts (
            artifact_sha256 TEXT PRIMARY KEY,
            source_name TEXT NOT NULL,
            source_table TEXT NOT NULL,
            source_file TEXT NOT NULL,
            url TEXT,
            vintage TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            extracted_at TEXT NOT NULL,
            extraction_method TEXT NOT NULL,
            raw_r2_bucket TEXT,
            raw_r2_key TEXT,
            raw_r2_uri TEXT
        );

        CREATE TABLE source_rows (
            source_row_key TEXT PRIMARY KEY,
            artifact_sha256 TEXT NOT NULL REFERENCES source_artifacts(artifact_sha256),
            sheet_name TEXT NOT NULL,
            row_number INTEGER NOT NULL,
            values_json TEXT NOT NULL
        );

        CREATE TABLE source_columns (
            source_column_key TEXT PRIMARY KEY,
            artifact_sha256 TEXT NOT NULL REFERENCES source_artifacts(artifact_sha256),
            sheet_name TEXT NOT NULL,
            column_number INTEGER NOT NULL,
            raw_name TEXT NOT NULL,
            normalized_name TEXT NOT NULL
        );

        CREATE TABLE source_row_values (
            source_row_value_key TEXT PRIMARY KEY,
            source_row_key TEXT NOT NULL REFERENCES source_rows(source_row_key),
            source_column_key TEXT NOT NULL REFERENCES source_columns(source_column_key),
            artifact_sha256 TEXT NOT NULL REFERENCES source_artifacts(artifact_sha256),
            sheet_name TEXT NOT NULL,
            row_number INTEGER NOT NULL,
            column_number INTEGER NOT NULL,
            raw_column_name TEXT NOT NULL,
            normalized_column_name TEXT NOT NULL,
            value_json TEXT NOT NULL,
            value_text TEXT,
            value_numeric REAL
        );

        CREATE TABLE source_cells (
            source_cell_key TEXT PRIMARY KEY,
            artifact_sha256 TEXT NOT NULL REFERENCES source_artifacts(artifact_sha256),
            source_row_key TEXT REFERENCES source_rows(source_row_key),
            sheet_name TEXT NOT NULL,
            row_number INTEGER NOT NULL,
            column_number INTEGER NOT NULL,
            address TEXT NOT NULL,
            cell_type TEXT NOT NULL,
            raw_value_json TEXT NOT NULL,
            raw_value_text TEXT,
            raw_value_numeric REAL,
            display_value TEXT,
            formula TEXT,
            note TEXT
        );

        CREATE TABLE source_records (
            source_record_id TEXT PRIMARY KEY,
            build_id TEXT NOT NULL REFERENCES ledger_builds(build_id),
            source_name TEXT,
            source_table TEXT,
            source_file TEXT,
            source_vintage TEXT,
            source_row_count INTEGER NOT NULL,
            source_cell_count INTEGER NOT NULL
        );

        CREATE TABLE concept_alignments (
            source_concept TEXT NOT NULL,
            canonical_concept TEXT NOT NULL,
            build_id TEXT NOT NULL REFERENCES ledger_builds(build_id),
            relation TEXT NOT NULL,
            authority TEXT,
            evidence_url TEXT,
            evidence_notes TEXT,
            legal_vintage TEXT,
            period_type TEXT,
            period_value TEXT,
            PRIMARY KEY (
                source_concept,
                canonical_concept,
                relation,
                legal_vintage,
                period_type,
                period_value
            )
        );

        CREATE TABLE aggregate_facts (
            fact_key TEXT PRIMARY KEY,
            build_id TEXT NOT NULL REFERENCES ledger_builds(build_id),
            source_record_id TEXT REFERENCES source_records(source_record_id),
            layout_record_set_id TEXT,
            layout_record_set_spec_id TEXT,
            layout_record_set_spec_hash TEXT,
            layout_groupby_dimension TEXT,
            layout_groupby_value_id TEXT,
            layout_groupby_value_label TEXT,
            layout_groupby_ordinal INTEGER,
            layout_measure_id TEXT,
            layout_measure_label TEXT,
            layout_measure_ordinal INTEGER,
            layout_source_row_id TEXT,
            layout_source_column_id TEXT,
            layout_table_record_kind TEXT,
            layout_parent_record_set_id TEXT,
            layout_total_record_id TEXT,
            value_json TEXT NOT NULL,
            value_text TEXT,
            value_numeric REAL,
            period_type TEXT NOT NULL,
            period_value TEXT NOT NULL,
            geography_level TEXT NOT NULL,
            geography_id TEXT NOT NULL,
            geography_vintage TEXT,
            geography_name TEXT,
            entity_name TEXT NOT NULL,
            entity_role TEXT,
            measure_concept TEXT NOT NULL,
            measure_source_concept TEXT,
            measure_concept_relation TEXT,
            measure_concept_authority TEXT,
            measure_concept_evidence_url TEXT,
            measure_concept_evidence_notes TEXT,
            measure_legal_vintage TEXT,
            measure_unit TEXT NOT NULL,
            aggregation_method TEXT NOT NULL,
            aggregation_denominator TEXT,
            domain TEXT NOT NULL,
            provenance_class TEXT NOT NULL,
            survey_instrument TEXT,
            assertion TEXT NOT NULL DEFAULT 'observation',
            period_coverage_json TEXT,
            filters_json TEXT NOT NULL,
            label TEXT,
            source_name TEXT,
            source_table TEXT,
            source_file TEXT,
            source_url TEXT,
            source_vintage TEXT,
            source_extracted_at TEXT,
            source_extraction_method TEXT,
            source_method_notes TEXT
        );

        CREATE TABLE aggregate_constraints (
            fact_key TEXT NOT NULL REFERENCES aggregate_facts(fact_key),
            ordinal INTEGER NOT NULL,
            variable TEXT NOT NULL,
            operator TEXT NOT NULL,
            value_json TEXT NOT NULL,
            value_text TEXT,
            value_numeric REAL,
            unit TEXT,
            role TEXT NOT NULL,
            label TEXT,
            PRIMARY KEY (fact_key, ordinal)
        );

        CREATE TABLE fact_source_cells (
            fact_key TEXT NOT NULL REFERENCES aggregate_facts(fact_key),
            source_cell_key TEXT NOT NULL REFERENCES source_cells(source_cell_key),
            ordinal INTEGER NOT NULL,
            PRIMARY KEY (fact_key, source_cell_key)
        );

        CREATE TABLE fact_source_rows (
            fact_key TEXT NOT NULL REFERENCES aggregate_facts(fact_key),
            source_row_key TEXT NOT NULL REFERENCES source_rows(source_row_key),
            ordinal INTEGER NOT NULL,
            PRIMARY KEY (fact_key, source_row_key)
        );
        """
    )


def _create_indexes(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE INDEX idx_aggregate_facts_source_record
            ON aggregate_facts(source_record_id);
        CREATE INDEX idx_build_artifacts_build
            ON build_artifacts(build_id);
        CREATE INDEX idx_source_artifacts_raw_r2_key
            ON source_artifacts(raw_r2_bucket, raw_r2_key);
        CREATE INDEX idx_source_rows_artifact_sheet_row
            ON source_rows(artifact_sha256, sheet_name, row_number);
        CREATE INDEX idx_source_columns_artifact_sheet_column
            ON source_columns(artifact_sha256, sheet_name, column_number);
        CREATE INDEX idx_source_columns_normalized_name
            ON source_columns(normalized_name);
        CREATE INDEX idx_source_row_values_row
            ON source_row_values(source_row_key);
        CREATE INDEX idx_source_row_values_column
            ON source_row_values(source_column_key);
        CREATE INDEX idx_source_row_values_text_lookup
            ON source_row_values(normalized_column_name, value_text);
        CREATE INDEX idx_source_row_values_numeric_lookup
            ON source_row_values(normalized_column_name, value_numeric);
        CREATE INDEX idx_source_cells_source_row
            ON source_cells(source_row_key);
        CREATE INDEX idx_aggregate_facts_record_set
            ON aggregate_facts(layout_record_set_id, layout_groupby_ordinal, layout_measure_ordinal);
        CREATE INDEX idx_aggregate_facts_measure
            ON aggregate_facts(measure_concept);
        CREATE INDEX idx_concept_alignments_canonical
            ON concept_alignments(canonical_concept);
        CREATE INDEX idx_aggregate_facts_period_geo
            ON aggregate_facts(period_type, period_value, geography_level, geography_id);
        CREATE INDEX idx_aggregate_constraints_variable
            ON aggregate_constraints(variable, operator);
        CREATE INDEX idx_fact_source_cells_cell
            ON fact_source_cells(source_cell_key);
        CREATE INDEX idx_fact_source_rows_row
            ON fact_source_rows(source_row_key);
        """
    )


def build_created_at(
    source_date_epoch: int | None = None,
    environ: Mapping[str, str] | None = None,
) -> str:
    """Return the ISO-8601 UTC build time for ``ledger_builds.created_at``.

    An explicit ``source_date_epoch`` wins, then ``SOURCE_DATE_EPOCH`` in
    ``environ`` (the process environment by default), formatted as
    https://reproducible-builds.org/specs/source-date-epoch/ requires; when
    neither is set the build is stamped with the Unix epoch. Builds call it
    before touching their output so a malformed value refuses the build.
    """
    name = "source_date_epoch"
    value: object = source_date_epoch
    if value is None:
        name = SOURCE_DATE_EPOCH_ENV
        environ = os.environ if environ is None else environ
        raw = environ.get(SOURCE_DATE_EPOCH_ENV, "0")
        value = int(raw) if _SOURCE_DATE_EPOCH_PATTERN.fullmatch(raw) else raw
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or not 0 <= value <= _MAX_SOURCE_DATE_EPOCH
    ):
        raise ValueError(
            f"{name} must be an integer count of Unix seconds from 0 to "
            f"{_MAX_SOURCE_DATE_EPOCH}; got {value!r}"
        )
    # Epoch arithmetic, unlike datetime.fromtimestamp, reaches year 9999 on
    # every platform.
    return (_UNIX_EPOCH + timedelta(seconds=value)).isoformat()


def _insert_build(
    connection: sqlite3.Connection,
    *,
    build_id: str,
    created_at: str,
    facts_count: int,
    constraints_count: int,
    source_records_count: int,
    source_rows_count: int,
    source_columns_count: int,
    source_row_values_count: int,
    source_cells_count: int,
    source_artifacts_count: int,
    emit_epoch: Epoch,
) -> None:
    connection.execute(
        """
        INSERT INTO ledger_builds (
            build_id,
            schema_version,
            created_at,
            facts_count,
            constraints_count,
            source_records_count,
            source_rows_count,
            source_columns_count,
            source_row_values_count,
            source_cells_count,
            source_artifacts_count
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            build_id,
            schema_id("relational", emit_epoch),
            created_at,
            facts_count,
            constraints_count,
            source_records_count,
            source_rows_count,
            source_columns_count,
            source_row_values_count,
            source_cells_count,
            source_artifacts_count,
        ),
    )


def _insert_source_cells(
    connection: sqlite3.Connection,
    cells: list[SourceCell],
    *,
    emit_epoch: Epoch,
) -> None:
    for cell in cells:
        numeric_value = _numeric_value(cell.raw_value)
        connection.execute(
            """
            INSERT INTO source_cells (
                source_cell_key,
                artifact_sha256,
                source_row_key,
                sheet_name,
                row_number,
                column_number,
                address,
                cell_type,
                raw_value_json,
                raw_value_text,
                raw_value_numeric,
                display_value,
                formula,
                note
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                build_source_cell_key(cell, epoch=emit_epoch),
                cell.artifact.sha256,
                (
                    HASH_DOMAINS["source_row"].key_for_epoch(
                        cell.source_row_key,
                        emit_epoch,
                    )
                    if cell.source_row_key is not None
                    else None
                ),
                cell.sheet_name,
                cell.row_number,
                cell.column_number,
                cell.address,
                cell.cell_type,
                _json_dumps(cell.raw_value),
                None if cell.raw_value is None else str(cell.raw_value),
                numeric_value,
                cell.display_value,
                cell.formula,
                cell.note,
            ),
        )


def _insert_source_rows(
    connection: sqlite3.Connection,
    rows: list[SourceRow],
    *,
    emit_epoch: Epoch,
) -> None:
    for row in rows:
        connection.execute(
            """
            INSERT INTO source_rows (
                source_row_key,
                artifact_sha256,
                sheet_name,
                row_number,
                values_json
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                build_source_row_key(row, epoch=emit_epoch),
                row.artifact.sha256,
                row.sheet_name,
                row.row_number,
                _json_dumps(row.values),
            ),
        )


def _insert_source_columns(
    connection: sqlite3.Connection,
    columns: list[SourceColumn],
    *,
    emit_epoch: Epoch,
) -> None:
    for column in columns:
        connection.execute(
            """
            INSERT INTO source_columns (
                source_column_key,
                artifact_sha256,
                sheet_name,
                column_number,
                raw_name,
                normalized_name
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                build_source_column_key(column, epoch=emit_epoch),
                column.artifact.sha256,
                column.sheet_name,
                column.column_number,
                column.raw_name,
                column.normalized_name,
            ),
        )


def _insert_source_row_values(
    connection: sqlite3.Connection,
    rows: list[SourceRow],
    columns: list[SourceColumn],
    *,
    emit_epoch: Epoch,
) -> None:
    column_keys = {
        (column.artifact.sha256, column.sheet_name, column.column_number): (
            build_source_column_key(column, epoch=emit_epoch),
            column.normalized_name,
        )
        for column in columns
    }
    insert_sql = """
        INSERT INTO source_row_values (
            source_row_value_key,
            source_row_key,
            source_column_key,
            artifact_sha256,
            sheet_name,
            row_number,
            column_number,
            raw_column_name,
            normalized_column_name,
            value_json,
            value_text,
            value_numeric
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    if not rows:
        return

    # A value key hashes both coordinates, so sorting each row or batch
    # separately is insufficient. Let SQLite spill the coordinate index to
    # disk while the actual values stay in the input rows until batched.
    connection.execute(
        "CREATE TEMP TABLE value_order (value_key TEXT PRIMARY KEY, "
        "row_index INTEGER, column_number INTEGER, raw_name TEXT) WITHOUT ROWID"
    )
    row_keys = [build_source_row_key(row, epoch=emit_epoch) for row in rows]

    def coordinates():
        for index, row in enumerate(rows):
            for number, (name, value) in enumerate(row.values.items(), 1):
                column_key, normalized = column_keys[
                    (row.artifact.sha256, row.sheet_name, number)
                ]
                row_value = SourceRowValue(
                    source_row_key=row_keys[index],
                    source_column_key=column_key,
                    row_number=row.row_number,
                    column_number=number,
                    raw_column_name=name,
                    normalized_column_name=normalized,
                    value=value,
                )
                yield (
                    build_source_row_value_key(row_value, epoch=emit_epoch),
                    index,
                    number,
                    name,
                )

    connection.executemany("INSERT INTO value_order VALUES (?, ?, ?, ?)", coordinates())
    batch = []
    for value_key, index, column_number, raw_name in connection.execute(
        "SELECT * FROM value_order ORDER BY value_key"
    ):
        row = rows[index]
        value = row.values[raw_name]
        source_row_key = row_keys[index]
        source_column_key, normalized_name = column_keys[
            (row.artifact.sha256, row.sheet_name, column_number)
        ]
        batch.append(
            (
                value_key,
                source_row_key,
                source_column_key,
                row.artifact.sha256,
                row.sheet_name,
                row.row_number,
                column_number,
                raw_name,
                normalized_name,
                _json_dumps(value),
                None if value is None else str(value),
                _numeric_value(value),
            )
        )
        if len(batch) >= _ROW_VALUE_BATCH_SIZE:
            connection.executemany(insert_sql, batch)
            batch = []
    if batch:
        connection.executemany(insert_sql, batch)
    connection.execute("DROP TABLE temp.value_order")


def _insert_source_artifact(
    connection: sqlite3.Connection,
    artifact: Any,
) -> None:
    connection.execute(
        """
        INSERT INTO source_artifacts (
            artifact_sha256,
            source_name,
            source_table,
            source_file,
            url,
            vintage,
            size_bytes,
            extracted_at,
            extraction_method,
            raw_r2_bucket,
            raw_r2_key,
            raw_r2_uri
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            artifact.sha256,
            artifact.source_name,
            artifact.source_table,
            artifact.source_file,
            artifact.url,
            artifact.vintage,
            artifact.size_bytes,
            artifact.extracted_at,
            artifact.extraction_method,
            artifact.raw_r2_bucket,
            artifact.raw_r2_key,
            artifact.raw_r2_uri,
        ),
    )


def _insert_source_record(
    connection: sqlite3.Connection,
    fact: AggregateFact,
    build_id: str,
    emit_epoch: Epoch,
) -> None:
    source_cell_keys = _lineage_keys_for_epoch(
        "source_cell", fact.source_cell_keys, emit_epoch
    )
    source_row_keys = _lineage_keys_for_epoch(
        "source_row", fact.source_row_keys, emit_epoch
    )
    connection.execute(
        """
        INSERT INTO source_records (
            source_record_id,
            build_id,
            source_name,
            source_table,
            source_file,
            source_vintage,
            source_row_count,
            source_cell_count
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            fact.source_record_id,
            build_id,
            fact.source.source_name,
            fact.source.source_table,
            fact.source.source_file,
            fact.source.vintage,
            len(source_row_keys),
            len(source_cell_keys),
        ),
    )


def _insert_facts(
    connection: sqlite3.Connection,
    facts: list[AggregateFact],
    build_id: str,
    *,
    emit_epoch: Epoch,
) -> None:
    for fact in facts:
        constraints = build_aggregate_constraints(fact)
        fact_key = build_fact_key(fact, epoch=emit_epoch)
        source_cell_keys = _lineage_keys_for_epoch(
            "source_cell",
            fact.source_cell_keys,
            emit_epoch,
        )
        source_row_keys = _lineage_keys_for_epoch(
            "source_row",
            fact.source_row_keys,
            emit_epoch,
        )
        _insert_aggregate_fact(connection, fact, fact_key, build_id)
        for ordinal, constraint in enumerate(constraints):
            connection.execute(
                """
                INSERT INTO aggregate_constraints (
                    fact_key,
                    ordinal,
                    variable,
                    operator,
                    value_json,
                    value_text,
                    value_numeric,
                    unit,
                    role,
                    label
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fact_key,
                    ordinal,
                    constraint.variable,
                    constraint.operator,
                    _json_dumps(constraint.value),
                    None if constraint.value is None else str(constraint.value),
                    _numeric_value(constraint.value),
                    constraint.unit,
                    constraint.role,
                    constraint.label,
                ),
            )
        for ordinal, source_cell_key in sorted(
            enumerate(source_cell_keys), key=lambda item: item[1]
        ):
            connection.execute(
                """
                INSERT INTO fact_source_cells (
                    fact_key,
                    source_cell_key,
                    ordinal
                )
                VALUES (?, ?, ?)
                """,
                (
                    fact_key,
                    source_cell_key,
                    ordinal,
                ),
            )
        for ordinal, source_row_key in sorted(
            enumerate(source_row_keys), key=lambda item: item[1]
        ):
            connection.execute(
                """
                INSERT INTO fact_source_rows (
                    fact_key,
                    source_row_key,
                    ordinal
                )
                VALUES (?, ?, ?)
                """,
                (
                    fact_key,
                    source_row_key,
                    ordinal,
                ),
            )


def _evidence_order(fact: AggregateFact) -> tuple:
    group = fact.layout.groupby_ordinal if fact.layout else None
    measure = fact.layout.measure_ordinal if fact.layout else None
    record = fact.source_record_id
    return (group is None, group, measure is None, measure, record is None, record)


def _insert_concept_alignments(
    connection: sqlite3.Connection,
    facts: list[AggregateFact],
    build_id: str,
) -> None:
    alignments = {}
    for fact in facts:
        measure = fact.measure
        if not measure.source_concept or not measure.concept_relation:
            continue
        key = (
            measure.source_concept,
            measure.concept,
            measure.concept_relation,
            measure.legal_vintage,
            fact.period.type,
            str(fact.period.value),
        )
        # Facts arrive in fact-key order, so keep the first on an exact tie.
        if key not in alignments or _evidence_order(fact) < _evidence_order(
            alignments[key]
        ):
            alignments[key] = fact

    # SQLite sorts NULL legal vintages before all text, including empty strings.
    def alignment_order(key):
        source, canonical, relation, vintage, period_type, period_value = key
        return (
            source,
            canonical,
            relation,
            vintage is not None,
            vintage,
            period_type,
            period_value,
        )

    for key in sorted(alignments, key=alignment_order):
        fact = alignments[key]
        measure = fact.measure
        connection.execute(
            """
            INSERT INTO concept_alignments (
                source_concept,
                canonical_concept,
                build_id,
                relation,
                authority,
                evidence_url,
                evidence_notes,
                legal_vintage,
                period_type,
                period_value
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                measure.source_concept,
                measure.concept,
                build_id,
                measure.concept_relation,
                measure.concept_authority,
                measure.concept_evidence_url,
                measure.concept_evidence_notes,
                measure.legal_vintage,
                fact.period.type,
                str(fact.period.value),
            ),
        )


def _insert_aggregate_fact(
    connection: sqlite3.Connection,
    fact: AggregateFact,
    fact_key: str,
    build_id: str,
) -> None:
    layout = fact.layout
    connection.execute(
        """
        INSERT INTO aggregate_facts (
            fact_key,
            build_id,
            source_record_id,
            layout_record_set_id,
            layout_record_set_spec_id,
            layout_record_set_spec_hash,
            layout_groupby_dimension,
            layout_groupby_value_id,
            layout_groupby_value_label,
            layout_groupby_ordinal,
            layout_measure_id,
            layout_measure_label,
            layout_measure_ordinal,
            layout_source_row_id,
            layout_source_column_id,
            layout_table_record_kind,
            layout_parent_record_set_id,
            layout_total_record_id,
            value_json,
            value_text,
            value_numeric,
            period_type,
            period_value,
            geography_level,
            geography_id,
            geography_vintage,
            geography_name,
            entity_name,
            entity_role,
            measure_concept,
            measure_source_concept,
            measure_concept_relation,
            measure_concept_authority,
            measure_concept_evidence_url,
            measure_concept_evidence_notes,
            measure_legal_vintage,
            measure_unit,
            aggregation_method,
            aggregation_denominator,
            domain,
            provenance_class,
            survey_instrument,
            assertion,
            period_coverage_json,
            filters_json,
            label,
            source_name,
            source_table,
            source_file,
            source_url,
            source_vintage,
            source_extracted_at,
            source_extraction_method,
            source_method_notes
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            fact_key,
            build_id,
            fact.source_record_id,
            layout.record_set_id if layout else None,
            layout.record_set_spec_id if layout else None,
            layout.record_set_spec_hash if layout else None,
            layout.groupby_dimension if layout else None,
            layout.groupby_value_id if layout else None,
            layout.groupby_value_label if layout else None,
            layout.groupby_ordinal if layout else None,
            layout.measure_id if layout else None,
            layout.measure_label if layout else None,
            layout.measure_ordinal if layout else None,
            layout.source_row_id if layout else None,
            layout.source_column_id if layout else None,
            layout.table_record_kind if layout else None,
            layout.parent_record_set_id if layout else None,
            layout.total_record_id if layout else None,
            _json_dumps(fact.value),
            str(fact.value),
            _numeric_value(fact.value),
            fact.period.type,
            str(fact.period.value),
            fact.geography.level,
            fact.geography.id,
            fact.geography.vintage,
            fact.geography.name,
            fact.entity.name,
            fact.entity.role,
            fact.measure.concept,
            fact.measure.source_concept,
            fact.measure.concept_relation,
            fact.measure.concept_authority,
            fact.measure.concept_evidence_url,
            fact.measure.concept_evidence_notes,
            fact.measure.legal_vintage,
            fact.measure.unit,
            fact.aggregation.method,
            fact.aggregation.denominator,
            fact.domain,
            fact.provenance_class,
            fact.survey_instrument,
            fact.assertion,
            (
                _json_dumps(
                    {
                        key: value
                        for key, value in asdict(fact.period_coverage).items()
                        if value is not None
                    }
                )
                if fact.period_coverage is not None
                else None
            ),
            _json_dumps(fact.filters),
            fact.label,
            fact.source.source_name,
            fact.source.source_table,
            fact.source.source_file,
            fact.source.url,
            fact.source.vintage,
            fact.source.extracted_at,
            fact.source.extraction_method,
            fact.source.method_notes,
        ),
    )


def _build_id(
    facts: list[AggregateFact],
    cells: list[SourceCell],
    rows: list[SourceRow],
    *,
    epoch: Epoch = EMIT_EPOCH,
) -> str:
    digest = hashlib.sha256()
    _update_build_hash(digest, "schema", {"version": LEDGER_DB_SCHEMA_VERSION})
    for fact in sorted(
        facts,
        key=lambda item: build_fact_key(item, epoch=Epoch.LEDGER),
    ):
        _update_build_hash(
            digest,
            "fact",
            {
                "fact_key": build_fact_key(fact, epoch=Epoch.LEDGER),
                "fact": _canonical_fact_mapping(fact),
                "constraints": [
                    asdict(constraint)
                    for constraint in build_aggregate_constraints(fact)
                ],
            },
        )
    for cell in sorted(
        cells,
        key=lambda item: build_source_cell_key(item, epoch=Epoch.LEDGER),
    ):
        _update_build_hash(
            digest,
            "source_cell",
            {
                "source_cell_key": build_source_cell_key(
                    cell,
                    epoch=Epoch.LEDGER,
                ),
                "source_cell": _canonical_source_cell_mapping(cell),
            },
        )
    for row in sorted(
        rows,
        key=lambda item: build_source_row_key(item, epoch=Epoch.LEDGER),
    ):
        _update_build_hash(
            digest,
            "source_row",
            {
                "source_row_key": build_source_row_key(
                    row,
                    epoch=Epoch.LEDGER,
                ),
                "source_row": source_row_to_mapping(row),
            },
        )
    return f"{hash_domain('build', epoch)}:{digest.hexdigest()[:24]}"


def _canonical_fact_mapping(fact: AggregateFact) -> dict[str, Any]:
    """Return a build-hash payload independent of accepted key epochs."""
    mapping = asdict(fact)
    # Labels (chronicle#261) and the package's own value wording (chronicle#376)
    # enter the hash only when present, so a fact without them keeps the build
    # hash it had before they existed.
    for label_field in (
        "dimension_labels",
        "dimension_value_labels",
        "package_dimension_value_labels",
    ):
        if not mapping[label_field]:
            mapping.pop(label_field)
    if mapping["layout"] and mapping["layout"]["groupby_dimension_label"] is None:
        mapping["layout"].pop("groupby_dimension_label")
    mapping["source_cell_keys"] = _lineage_keys_for_epoch(
        "source_cell",
        fact.source_cell_keys,
        Epoch.LEDGER,
    )
    mapping["source_row_keys"] = _lineage_keys_for_epoch(
        "source_row",
        fact.source_row_keys,
        Epoch.LEDGER,
    )
    return mapping


def _lineage_keys_for_epoch(
    domain_name: str,
    keys: tuple[str, ...],
    epoch: Epoch,
) -> tuple[str, ...]:
    """Return stable, first-seen lineage identities for database emission."""

    pair = HASH_DOMAINS[domain_name]
    return tuple(dict.fromkeys(pair.key_for_epoch(key, epoch) for key in keys))


def _canonical_source_cell_mapping(cell: SourceCell) -> dict[str, Any]:
    """Return a source-cell build payload independent of row-key epoch."""
    mapping = source_cell_to_mapping(cell)
    if cell.source_row_key is not None:
        mapping["source_row_key"] = HASH_DOMAINS["source_row"].key_for_epoch(
            cell.source_row_key,
            Epoch.LEDGER,
        )
    return mapping


def _update_build_hash(
    digest: Any,
    record_type: str,
    payload: dict[str, Any],
) -> None:
    digest.update(record_type.encode("utf-8"))
    digest.update(b"\0")
    digest.update(_json_dumps(payload).encode("utf-8"))
    digest.update(b"\n")


def _json_dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _numeric_value(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, int | float):
        return float(value)
    return None
