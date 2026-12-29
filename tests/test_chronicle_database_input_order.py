"""Check physical SQLite order as well as logical contents."""

from contextlib import closing
from dataclasses import replace
from itertools import permutations
import random
import sqlite3

import pytest

from chronicle import database
from chronicle.core import build_fact_key
from chronicle.database import build_chronicle_db
from chronicle.epoch import Epoch
from chronicle.jurisdictions.us.soi import (
    build_soi_table_1_1_facts,
    build_soi_table_1_1_source_cells,
)
from chronicle.sources.cells import build_source_cell_key
from chronicle.sources.rows import SourceRow, build_source_row_key


def _inputs():
    cells = build_soi_table_1_1_source_cells(2023)[:4]
    rows = [
        SourceRow(
            artifact=replace(cells[0].artifact, sha256=digit * 64, source_file=str(i)),
            sheet_name="Sheet",
            row_number=i,
            values={"a": i, "b": i + 1},
        )
        for i, digit in enumerate("fee1", 1)
    ]
    row_keys = tuple(sorted(map(build_source_row_key, rows), reverse=True))
    cell_keys = tuple(sorted(map(build_source_cell_key, cells), reverse=True))
    facts = [
        replace(
            fact,
            source_record_id=record,
            source_row_keys=row_keys[:i],
            source_cell_keys=cell_keys[:i],
            measure=replace(
                fact.measure,
                source_concept="test.amount",
                legal_vintage=vintage,
                concept_authority=str(i),
            ),
        )
        for i, (fact, record, vintage) in enumerate(
            zip(
                build_soi_table_1_1_facts(2023)[5:21:4],
                ("z", "a", "z", "b"),
                ("2023", None, "2023", "2022"),
            ),
            1,
        )
    ]
    return facts, cells, rows


def _dump(path):
    with closing(sqlite3.connect(path)) as db:
        return {
            table: db.execute(f'SELECT * FROM "{table}" ORDER BY rowid').fetchall()
            for (table,) in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }


@pytest.mark.parametrize("epoch", list(Epoch))
def test_database_input_order(tmp_path, epoch):
    facts, cells, rows = _inputs()
    dumps = []
    files = []
    rng = random.Random(511)
    for name in ("given", "reversed", "shuffled"):
        for items in (facts, cells, rows):
            if name == "reversed":
                items.reverse()
            elif name == "shuffled":
                rng.shuffle(items)
        path = tmp_path / name
        build_chronicle_db(
            facts, path, source_cells=cells, source_rows=rows, emit_epoch=epoch
        )
        dumps.append(_dump(path))
        files.append(path.read_bytes())
    assert dumps[0] == dumps[1] == dumps[2]
    assert files[0] == files[1] == files[2]


def test_primary_key_order(tmp_path):
    facts, cells, rows = _inputs()
    path = tmp_path / "order.db"
    build_chronicle_db(facts, path, source_cells=cells, source_rows=rows)
    with closing(sqlite3.connect(path)) as db:
        for table, data in _dump(path).items():
            if table == "build_artifacts":
                assert not data
                continue
            assert len(data) >= (1 if table == "ledger_builds" else 2), table
            columns = db.execute(f'PRAGMA table_info("{table}")').fetchall()
            key = ", ".join(c[1] for c in sorted(columns, key=lambda c: c[5]) if c[5])
            assert (
                data == db.execute(f'SELECT * FROM "{table}" ORDER BY {key}').fetchall()
            ), table

        winner = min((facts[0], facts[2]), key=build_fact_key)
        assert db.execute(
            "SELECT source_cell_count FROM source_records WHERE source_record_id='z'"
        ).fetchone() == (len(winner.source_cell_keys),)
        assert db.execute(
            "SELECT authority FROM concept_alignments WHERE legal_vintage='2023'"
        ).fetchone() == (facts[0].measure.concept_authority,)
        assert db.execute(
            "SELECT source_file FROM source_artifacts WHERE artifact_sha256=?",
            ("e" * 64,),
        ).fetchone() == (min(rows[1:3], key=build_source_row_key).artifact.source_file,)
        for kind in ("row", "cell"):
            links = db.execute(
                f"SELECT source_{kind}_key FROM fact_source_{kind}s "
                "WHERE fact_key=? ORDER BY ordinal",
                (build_fact_key(facts[-1]),),
            )
            assert tuple(key for (key,) in links) == getattr(
                facts[-1], f"source_{kind}_keys"
            )


def test_artifact_and_column_precedence(tmp_path):
    _, cells, rows = _inputs()
    cells = [
        replace(cell, artifact=replace(cell.artifact, source_file=str(i)))
        for i, cell in enumerate(cells)
    ]
    cells.sort(key=build_source_cell_key, reverse=True)
    rows = sorted(rows[1:3], key=build_source_row_key, reverse=True)
    rows[0] = replace(rows[0], values={"other": 1})
    shared = replace(cells[0], artifact=replace(rows[0].artifact, source_file="cell"))
    path = tmp_path / "metadata.db"
    build_chronicle_db([], path, source_cells=[shared, *cells], source_rows=rows)
    with closing(sqlite3.connect(path)) as db:
        assert dict(
            db.execute("SELECT artifact_sha256, source_file FROM source_artifacts")
        ) == {
            rows[1].artifact.sha256: rows[1].artifact.source_file,
            cells[-1].artifact.sha256: cells[-1].artifact.source_file,
        }
        assert db.execute(
            "SELECT raw_name FROM source_columns ORDER BY column_number"
        ).fetchall() == [("a",), ("b",)]


def test_row_values_across_batches(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "_ROW_VALUE_BATCH_SIZE", 3)
    path = tmp_path / "batches.db"
    build_chronicle_db([], path, source_rows=_inputs()[2])
    with closing(sqlite3.connect(path)) as db:
        leftover = db.execute(
            "SELECT name FROM sqlite_master WHERE name='value_order'"
        ).fetchone()
        assert leftover is None
        keys = db.execute(
            "SELECT source_row_value_key FROM source_row_values ORDER BY rowid"
        ).fetchall()
    assert len(keys) == 8
    assert keys == sorted(keys)


def test_missing_vintage_precedes_empty(tmp_path):
    fact = _inputs()[0][0]
    facts = [
        replace(
            fact,
            source_cell_keys=(),
            source_row_keys=(),
            measure=replace(fact.measure, legal_vintage=vintage),
        )
        for vintage in ("", None)
    ]
    path = tmp_path / "vintages.db"
    build_chronicle_db(facts, path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute(
            "SELECT legal_vintage FROM concept_alignments ORDER BY rowid"
        ).fetchall() == [(None,), ("",)]


def test_alignment_evidence_by_table_position(tmp_path):
    fact = _inputs()[0][0]
    for edition in ("first", "third"):
        facts = [
            replace(
                fact,
                source=replace(
                    fact.source, source_file=f"{edition}.xls", vintage=edition
                ),
                source_cell_keys=(),
                source_row_keys=(),
                source_record_id=record,
                layout=replace(
                    fact.layout, groupby_ordinal=group, measure_ordinal=column
                ),
                measure=replace(
                    fact.measure,
                    concept_authority=record,
                    concept_evidence_url=f"https://example.org/{record}",
                    concept_evidence_notes=note,
                ),
            )
            for group, column, record, note in (
                (2, 0, "a", "later row"),
                (1, 2, "b", "later column"),
                (1, 1, "c", "first"),
            )
        ]
        for i, order in enumerate(permutations(facts)):
            path = tmp_path / f"{edition}-{i}.db"
            build_chronicle_db(list(order), path)
            with closing(sqlite3.connect(path)) as db:
                assert db.execute(
                    "SELECT authority, evidence_url, evidence_notes FROM concept_alignments"
                ).fetchall() == [("c", "https://example.org/c", "first")]


def test_alignment_ties_and_missing_positions(tmp_path):
    fact = _inputs()[0][0]
    low, high = sorted(
        (
            replace(
                fact,
                source_cell_keys=(),
                source_row_keys=(),
                measure=replace(fact.measure, concept_evidence_notes=note),
            )
            for note in ("one", "two")
        ),
        key=build_fact_key,
    )
    for name, group, column, record in (
        ("missing-group", None, 0, "a"),
        ("missing-column", 1, None, "a"),
        ("missing-record", 1, 1, None),
        ("later-record", 1, 1, "z"),
        ("exact-tie", 1, 1, "b"),
    ):
        path = tmp_path / name
        candidate = replace(
            low,
            layout=replace(low.layout, groupby_ordinal=group, measure_ordinal=column),
            source_record_id=record,
        )
        build_chronicle_db([replace(high, source_record_id="b"), candidate], path)
        expected = low if name == "exact-tie" else high
        with closing(sqlite3.connect(path)) as db:
            assert db.execute(
                "SELECT evidence_notes FROM concept_alignments"
            ).fetchall() == [(expected.measure.concept_evidence_notes,)], name


@pytest.mark.parametrize(
    "later", [(10, 1), (2, 10), None], ids=["row", "column", "no-layout"]
)
def test_alignment_prefers_earlier_numeric_position(tmp_path, later):
    fact = _inputs()[0][0]

    def candidate(record, position):
        layout = None
        if position is not None:
            group, column = position
            layout = replace(fact.layout, groupby_ordinal=group, measure_ordinal=column)
        return replace(
            fact,
            layout=layout,
            source_record_id=record,
            source_cell_keys=(),
            source_row_keys=(),
            measure=replace(fact.measure, concept_evidence_notes=record),
        )

    path = tmp_path / "alignment.db"
    build_chronicle_db([candidate("a", later), candidate("z", (2, 2))], path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute(
            "SELECT evidence_notes FROM concept_alignments"
        ).fetchall() == [("z",)]


def test_record_count_prefers_lower_fact_key_over_table_position(tmp_path):
    facts, cells, rows = _inputs()
    low, high = sorted((facts[0], facts[2]), key=build_fact_key)
    first = replace(high, layout=replace(high.layout, groupby_ordinal=1))
    second = replace(low, layout=replace(low.layout, groupby_ordinal=2))
    assert build_fact_key(second) < build_fact_key(first)
    assert len(second.source_cell_keys) != len(first.source_cell_keys)

    path = tmp_path / "records.db"
    build_chronicle_db([first, second], path, source_cells=cells, source_rows=rows)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute(
            "SELECT source_cell_count FROM source_records WHERE source_record_id='z'"
        ).fetchone() == (len(second.source_cell_keys),)
