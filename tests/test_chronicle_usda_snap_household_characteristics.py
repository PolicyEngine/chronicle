"""Independent checks against USDA's layout text, including every published share."""

import csv
import hashlib
import io
import re
from collections import Counter, defaultdict
from decimal import Decimal

import pytest
import yaml

from chronicle.consumer_contract import (
    build_semantic_fact_key,
    validate_consumer_fact_contract,
)
from chronicle.source_package import load_source_package, validate_source_package
from chronicle.sources.cells import build_source_cell_key, validate_source_cells
from scripts.transcribe_snap_household_characteristics import DATA, transcribe

PACKAGE = "usda-snap-household-characteristics-2024"
TEXT = (DATA / "snap_fy2024_tables.txt").read_text()
CSV = DATA / "snap_fy2024.csv"
ROWS = list(csv.DictReader(io.StringIO(CSV.read_text())))
MANIFEST = yaml.safe_load((DATA / "manifest.yaml").read_text())


def test_reproduction_and_manifests():
    output = io.StringIO()
    transcribe(TEXT, output)
    assert output.getvalue().encode() == CSV.read_bytes()
    spec = MANIFEST["files"][2024]
    assert hashlib.sha256(CSV.read_bytes()).hexdigest() == spec["sha256"]
    assert CSV.stat().st_size == spec["size_bytes"]
    address = spec["storage"]["r2"]
    key = f"raw/usda_snap/{PACKAGE}/2024/{spec['sha256']}/snap_fy2024.csv"
    assert address["bucket"] == "ledger-raw"
    assert address["key"] == key
    assert address["uri"] == f"r2://ledger-raw/{key}"
    raw = yaml.safe_load(
        (DATA.with_name(DATA.name + "_raw_only") / "manifest.yaml").read_text()
    )
    assert raw["registration_kind"] == "raw_only"
    pdf = raw["files"]["report_pdf"]
    source = (DATA / "SOURCE.md").read_text()
    for value in (pdf["sha256"], pdf["source_url"], f"{pdf['size_bytes']:,} bytes"):
        assert value in source
    assert pdf["source_url"] == spec["source_url"]


def test_numeric_footnote_and_header():
    out = io.StringIO()
    transcribe(TEXT.replace("21,595", "21,595dd", 1), out)
    assert out.getvalue().encode() == CSV.read_bytes()
    with pytest.raises(ValueError, match="column labels"):
        transcribe(TEXT.replace("another SUA", "unexpected SUA"), io.StringIO())


def test_all_printed_cells():
    # Source lines, including the continuation. Keep digits in labels separate.
    printed = defaultdict(list)
    for row in ROWS:
        printed[int(row["line"])].extend(
            v for v in (row["number_thousands"], row["percent"]) if v
        )
    extras = Counter()
    cells = Counter()
    for i, line in enumerate(TEXT.splitlines()[3:401], 4):
        tokens = re.findall(r"\d[\d,]*(?:\.\d+)?|(?<!\S)-(?!\S)", line)
        if printed[i]:
            split = len(tokens) - len(printed[i])
            assert [t.replace(",", "") for t in tokens[split:]] == printed[i], i
            cells.update(printed[i])
            tokens = tokens[:split]
        extras.update(tokens)
    # Page markers and footers, table identifiers, units and sample years,
    # age bounds, benefit brackets, household sizes and poverty band labels.
    excluded = (
        "79 65 82 68 83 69 109 95 111 97 117 103 120 106 "
        "14 17 17 3 5 11 14 "
        + "000 " * 37
        + "2024 " * 6
        + "18 52 18 52 100 101 200 201 300 300 1 2 3 4 5 6 1 50 51 100 101"
    )
    assert extras == Counter(excluded.split())
    assert extras.total() == 85
    assert cells.total() - cells["-"] == 2744
    assert (cells["-"], cells["0"], cells["0.0"]) == (2, 6, 2)


def check_shares(rows):
    counts = {
        (r["table"], r["row_label"], r["category"]): int(r["number_thousands"])
        for r in rows
        if r["number_thousands"] != "-"
    }
    misses = []
    checked = 0
    for r in rows:
        if r["percent"] in ("", "-"):
            continue
        table, label, cat = r["table"], r["row_label"], r["category"]
        if table.startswith("A"):
            base = counts[table, "Total", cat]
        elif table == "B.14":
            base = sum(
                counts[table, label, c]
                for c in ("Total children", "Non-elderly adults", "Elderly adults")
            )
        else:
            base = counts["B.3" if table == "B.5" else table, label, "All households"]
        # Compare intervals by cross multiplication. Counts are rounded to
        # half a thousand, shares to 0.05 points. B.14 sums three rounded counts.
        error = 3 if table == "B.14" else 1
        n = 2 * counts[table, label, cat]
        p = int(Decimal(r["percent"]) * 20)
        if (n - 1) * 2000 > (p + 1) * (2 * base + error) or (n + 1) * 2000 < (p - 1) * (
            2 * base - error
        ):
            misses.append((table, label, cat, n / 2, base, r["percent"]))
        checked += 1
    assert not misses, misses
    assert checked == 1318


def test_every_percentage():
    check_shares(ROWS)


def check_totals(rows):
    states = defaultdict(dict)
    for r in rows:
        if r["table"].startswith("B") and r["number_thousands"] != "-":
            states[r["table"], r["category"]][r["row_label"]] = int(
                r["number_thousands"]
            )
    for key, values in states.items():
        us = values.pop("Total")
        assert len(values) == (52 if key == ("B.11", "Heating/cooling SUA") else 53)
        assert abs(sum(values.values()) - us) <= (len(values) + 1) / 2, key
    for table, category in [
        ("A.14", "Households"),
        ("A.17", "All households"),
        ("B.3", "All households"),
        ("B.11", "All households"),
    ]:
        assert [
            r["number_thousands"]
            for r in rows
            if (r["table"], r["category"], r["row_label"]) == (table, category, "Total")
        ] == ["21595"]
    partitions = MANIFEST["partitions"]
    assert set(partitions) == {"B.3", "B.14"}
    for table, groups in partitions.items():
        for total, parts in groups.items():
            for place in ["Total", *states["B.3", "All households"]]:
                values = {
                    r["category"]: int(r["number_thousands"])
                    for r in rows
                    if r["table"] == table and r["row_label"] == place
                }
                subtotal = sum(values[c] for c in parts)
                if total == "All participants":
                    if place == "Total":
                        people = next(
                            r
                            for r in rows
                            if r["table"] == "A.14"
                            and r["category"] == "Participants"
                            and r["row_label"] == "Total"
                        )
                        assert int(people["number_thousands"]) == 40168
                        assert abs(subtotal - 40168) <= 2
                else:
                    assert abs(subtotal - values[total]) <= (len(parts) + 1) / 2, place


def test_partitions_and_national_rows():
    check_totals(ROWS)


@pytest.mark.parametrize("breakage", ["shift", "continuation", "malformed"])
def test_reject_damaged_text(breakage):
    lines = TEXT.splitlines()
    if breakage == "shift":
        lines[134] = (
            lines[134]
            .replace("67", "18.2", 1)
            .replace("18.2        63", "67        63")
        )
    elif breakage == "continuation":
        del lines[214]
    else:
        lines[134] = lines[134].replace("47.8", "?")
    with pytest.raises(ValueError):
        transcribe("\n".join(lines), io.StringIO())


def test_reject_swapped_counts_and_bad_national_sum():
    rows = [r.copy() for r in ROWS]
    a, b = [r for r in rows if r["table"] == "B.5" and r["row_label"] == "Alabama"][:2]
    a["number_thousands"], b["number_thousands"] = (
        b["number_thousands"],
        a["number_thousands"],
    )
    with pytest.raises(AssertionError):
        check_shares(rows)
    with pytest.raises(AssertionError):
        check_totals(rows)


@pytest.mark.parametrize(
    "line,old,new",
    [
        (8, "household", "person"),
        (56, "School-age", "Preschool-age"),
        (101, "Preschool-age", "School-age"),
        (130, "51 percent", "61 percent"),
        (199, "Non-elderly", "Elderly"),
        (269, "allowance", "income"),
        (337, "Non-elderly", "Elderly"),
        (13, None, None),
        (68, None, None),
    ],
)
def test_reject_damaged_headings_and_rows(line, old, new):
    lines = TEXT.splitlines()
    if old is None:
        del lines[line - 1]
    else:
        assert old in lines[line - 1]
        lines[line - 1] = lines[line - 1].replace(old, new)
    with pytest.raises(ValueError):
        transcribe("\n".join(lines), io.StringIO())


def test_manifest_notes():
    notes = " ".join(MANIFEST["notes"])
    assert "National rows include Guam and the Virgin Islands." in notes
    assert "D.3 (PDF page 140)" in notes
    table = TEXT.split("Table D.3. Derivation")[1]
    assert "Average monthly values" in table
    rows = {}
    for label in (
        "Program dataa",
        "Disaster Assistanceb",
        "Smoothing the datac",
        "Ineligible SNAP units",
        "Edited SNAP QC database",
    ):
        line = next(
            line for line in table.splitlines() if line.strip().startswith(label)
        )
        rows[label] = re.findall(r"\d{1,3}(?:,\d{3})+", line)
    for label in ("Program dataa", "Edited SNAP QC database"):
        households, people, dollars = rows[label]
        assert f"{households} households, {people} participants and ${dollars}" in notes
    assert f"{rows['Disaster Assistanceb'][0]} disaster assistance households" in notes
    assert f"{rows['Ineligible SNAP units'][0]} ineligible households" in notes
    assert f"smooth benefits by ${rows['Smoothing the datac'][0]}" in notes
    children = {
        r["row_label"]: int(r["number_thousands"])
        for r in ROWS
        if r["table"] == "A.14" and r["category"] == "Households"
    }
    parts = [
        v
        for k, v in children.items()
        if k.startswith("Children / ") and k.count("/") == 1
    ]
    assert len(parts) == 3
    assert children["Children"] - sum(parts) == 69
    assert f"{sum(parts):,} thousand households, 69 thousand fewer" in notes
    assert f"Children total of {children['Children']:,} thousand" in notes


# Table B.3, in printed order, including DC and the two territories.
STATE_CODES = """
al01 ak02 az04 ar05 ca06 co08 ct09 de10 dc11 fl12 ga13 gu66 hi15 id16 il17
in18 ia19 ks20 ky21 la22 me23 md24 ma25 mi26 mn27 ms28 mo29 mt30 ne31 nv32
nh33 nj34 nm35 ny36 nc37 nd38 oh39 ok40 or41 pa42 ri44 sc45 sd46 tn47 tx48
ut49 vt50 vi78 va51 wa53 wv54 wi55 wy56
""".split()
LINES = TEXT.splitlines()
STATES = {
    line.rsplit(None, 9)[0].strip(): code
    for line, code in zip(LINES[134:187], STATE_CODES, strict=True)
}


def check_metadata(f, row, percent):
    table, category = row["table"], row["category"]
    if table.startswith("B") and row["row_label"] != "Total":
        name = row["row_label"]
        code = STATES[name]
        assert f.geography.id == "0400000US" + code[2:]
        assert f.geography.name == name
        assert f.layout.groupby_value_id == code[:2]
    else:
        assert (f.geography.id, f.geography.name) == ("0100000US", "United States")

    kind = "households"
    if table == "B.14" or category == "Participants":
        kind = "persons"
    elif category == "Monthly benefits":
        kind = "benefit_dollars"
    if category == "Participants":
        category = " ".join(line[70:92].strip() for line in LINES[5:9])
    elif table in ("A.17", "B.5") and category != "All households":
        heading = LINES[52 if table == "A.17" else 196].strip()
        category = f"{heading} {category}"
    assert f.filters["category"] == category
    assert f.layout.measure_label == f"{category} ({'%' if percent else 'thousands'})"
    assert f.entity.name == ("person" if kind == "persons" else "household")
    assert f.entity.role == (
        "snap_participant" if kind == "persons" else "snap_household"
    )
    base = "qc_average_monthly_" + kind
    assert f.layout.measure_id == base + ("_percent" if percent else "")
    suffix = "_column_share" if table.startswith("A") else "_row_share"
    concept = "usda_snap." + base + (suffix if percent else "")
    assert f.measure.concept == f.measure.source_concept == concept
    assert f.aggregation.method == ("share" if percent else "mean")
    notes = f.measure.concept_evidence_notes
    assert f", {category}." in notes
    assert (
        "an average month in FY 2024 based on the SNAP Quality Control sample (Table D.3, PDF p. 140)."
        in notes
    )


def test_facts_match_csv():
    assert validate_source_package(PACKAGE, year=2024).valid
    package = load_source_package(PACKAGE)
    cells = package.build_source_cells(2024)
    assert len(cells) == 9996 and validate_source_cells(cells).valid
    facts = package.build_facts(2024, cells=cells)
    assert validate_consumer_fact_contract(facts).valid
    # National columns reappear in state tables. No shared key may mix bases.
    repeated = defaultdict(list)
    for fact in facts:
        repeated[build_semantic_fact_key(fact)].append(fact.value)
    assert sum(len(group) > 1 for group in repeated.values()) == 58
    assert all(len(set(group)) == 1 for group in repeated.values())
    by_key = {build_source_cell_key(c): c for c in cells}
    expected = {
        (i, j): Decimal(r[field]) * (1000 if j == 6 else 1)
        for i, r in enumerate(ROWS, 2)
        for j, field in [(6, "number_thousands"), (7, "percent")]
        if r[field] not in ("", "-")
    }
    assert len(facts) == len(expected) == 2744
    for f in facts:
        (cell,) = [
            by_key[k]
            for k in f.source_cell_keys
            if by_key[k].column_number in (6, 7) and by_key[k].row_number > 1
        ]
        r = ROWS[cell.row_number - 2]
        assert Decimal(str(f.value)) == expected.pop(
            (cell.row_number, cell.column_number)
        )
        check_metadata(f, r, cell.column_number == 7)
        assert f.layout.groupby_value_label == r["row_label"]
        assert r["pdf_page"] in f.measure.concept_evidence_notes
        assert (f.period.type, f.period.value) == ("fiscal_year", 2024)
        if cell.column_number == 7:
            assert f.measure.unit == "percent"
            assert f.measure.concept.endswith(
                "_column_share" if r["table"].startswith("A") else "_row_share"
            )
        else:
            assert f.measure.unit == (
                "usd" if r["category"] == "Monthly benefits" else "count"
            )
    assert not expected


def test_definition_and_appendix_evidence():
    definitions = (DATA / "snap_fy2024_definitions.txt").read_text().splitlines()
    # The two appendixes reuse letters. Check the complete quoted notes.
    common = [(54, 331, 337)]
    age = [(51, 59, 59), (53, 215, 215), (56, 451, 452), (56, 505, 505)]
    composition = age + [(52, 108, 142), (56, 508, 512)]
    income = [(52, 101, 106), (54, 292, 294)]
    expected = {
        "a_14": composition
        + [(54, 289, 290), (99, 538, 539), (101, 722, 723), (101, 727, 728)],
        "a_17": composition + income + [(99, 549, 552), (101, 704, 708)],
        "b_3": income,
        "b_5": composition + [(129, 846, 847)],
        "b_11": [(56, 485, 488), (130, 895, 899)],
        "b_14": age,
    }
    for group in load_source_package(PACKAGE).record_sets:
        table = group.payload["record_set_id"].split(".")[2]
        rounding = [(129, 822, 822)] if table.startswith("b") else []
        for measure in group.payload["measures"]:
            if table == "b_5":
                assert (
                    "Chronicle: Categories overlap."
                    in measure["concept_evidence_notes"]
                )
            for page, first, last in common + expected[table] + rounding:
                phrase = " ".join(definitions[first - 1 : last])
                assert f"PDF p. {page}: {phrase}" in measure["concept_evidence_notes"]
