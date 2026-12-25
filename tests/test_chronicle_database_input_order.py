"""Check physical SQLite order as well as logical contents."""

from contextlib import closing
from dataclasses import replace
import random
import sqlite3

import pytest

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
        ).fetchone() == (winner.measure.concept_authority,)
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
