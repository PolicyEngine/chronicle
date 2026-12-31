"""Read IRS disclosure marks independently of Chronicle's value parser."""

from collections import defaultdict
from pathlib import Path
import re

import openpyxl
from openpyxl.utils.cell import coordinate_from_string, column_index_from_string
import pytest
import xlrd

from chronicle.source_package import load_source_package, validate_source_package
from chronicle.yaml_io import safe_load

ROOT = Path(__file__).parents[1]


def _workbooks():
    for path in sorted((ROOT / "packages/irs_soi").glob("*/source_package.yaml")):
        artifact = safe_load(path.read_text())["artifact"]
        if artifact.get("parser") == "delimited_text_full_rows":
            continue
        directory = ROOT / artifact["resource_package"] / artifact["resource_directory"]
        files = safe_load((directory / artifact["manifest"]).read_text())["files"]
        for year, entry in files.items():
            if int(year) == artifact.get("artifact_year", int(year)):
                yield path.parent, int(year), directory / entry["filename"]


def _reader(path):
    if path.suffix == ".xls":
        book = xlrd.open_workbook(str(path), formatting_info=True)

        def read(sheet, column, row):
            cell = book.sheet_by_name(sheet).cell(
                row - 1, column_index_from_string(column) - 1
            )
            key = book.xf_list[cell.xf_index].format_key
            return cell.value, book.format_map[key].format_str

    else:
        assert path.suffix == ".xlsx"
        book = openpyxl.load_workbook(path, data_only=True)

        def read(sheet, column, row):
            cell = book[sheet][f"{column}{row}"]
            return cell.value, cell.number_format

    return read


def _mark(fmt):
    match = re.search(r'"(\*{1,2})(?=\s|")|((?:\\\*){1,2})', fmt)
    return match[0].count("*") if match else 0


def _selected(specs):
    for spec in specs:
        for selector in (spec.selector, spec.divisor_selector):
            if selector:
                col, start = coordinate_from_string(selector.address)
                _, end = coordinate_from_string(
                    selector.end_address or selector.address
                )
                yield spec, selector.sheet_name, col, start, end


CAUTION = {
    ("table_3_4", 2022): 6,
    ("table_3_4", 2023): 4,
    ("table_1_4", 2020): 22,
    ("table_1_4", 2021): 30,
    ("table_1_4", 2022): 24,
    ("table_1_4", 2023): 42,
    ("table_2_5_eitc_agi_children_2022", 2022): 8,
    ("table_2_5_eitc_agi_children_2023", 2023): 8,
}
# Pin the affected columns independently of the package declarations.
COLUMNS = {
    ("table_3_4", 2023): "K L",
    ("table_1_4", 2020): "DD DE BJ BK",
    ("table_1_4", 2021): "R S",
    ("table_1_4", 2022): "AD AE AJ AK BZ CA",
    ("table_1_4", 2023): "AD AE AJ AK BZ CA",
    ("table_2_5_eitc_agi_children_2023", 2023): "Z AA BV BW",
}
WORKBOOKS = [
    pytest.param(p, y, f, id=f"{p.name}-{y}-{f.name}") for p, y, f in _workbooks()
]


def _groups(read, sheet, col, last):
    """Each nonzero starts a group, even directly after another group's zero."""
    spans = []
    for row in range(10, last + 1):
        value, fmt = read(sheet, col, row)
        if _mark(fmt) != 2:
            continue
        if value:
            spans.append((row, row))
        else:
            assert value == 0 and spans and spans[-1][1] == row - 1
            spans[-1] = (spans[-1][0], row)
    assert spans and all(a < b for a, b in spans)
    return spans


def _check_bounds(fact, labels):
    first = re.findall(r"\$([\d,]+)", labels[0])
    last = re.findall(r"\$([\d,]+)", labels[-1])
    bounds = {}
    if first:
        bounds[">="] = int(first[0].replace(",", ""))
    if len(last) == 2:
        bounds["<"] = int(last[1].replace(",", ""))
    assert {
        c.operator: c.value
        for c in fact.constraints
        if c.variable == "us:statutes/26/62#adjusted_gross_income"
    } == bounds
    if "filing_status" in fact.filters:
        assert fact.filters.get("agi_lower_usd") == bounds.get(">=")
        assert fact.filters.get("agi_upper_usd") == bounds.get("<")
    note = fact.measure.concept_evidence_notes
    assert "IRS ** combined" in note and "split is not published" in note
    assert all(label in note for label in labels)


@pytest.mark.parametrize("package,year,path", WORKBOOKS)
def test_irs_number_formats(package, year, path):
    if not path.is_file():
        pytest.skip(f"Workbook absent: {path}")
    read = _reader(path)
    source = load_source_package(package)
    specs = source.build_source_record_specs(year)
    key = package.name, year
    caution = []
    combined = defaultdict(list)
    for spec, sheet, col, start, end in _selected(specs):
        marks = [_mark(read(sheet, col, n)[1]) for n in range(start, end + 1)]
        if 1 in marks:
            assert start == end
            caution.append((spec, read(sheet, col, start)[0]))
        if 2 in marks:
            assert start < end and set(marks) == {2}, (
                spec.source_record_id,
                col,
                start,
            )
            combined[col].append((start, end, spec.source_record_id))
    assert len(caution) == CAUTION.get(key, 0)
    assert sorted(combined) == sorted(COLUMNS.get(key, "").split())
    if not (combined or caution):
        return
    facts = {f.source_record_id: f for f in source.build_facts(year)}
    for spec, value in caution:
        assert facts[spec.source_record_id].value == value * spec.value_scale
    for col, selections in combined.items():
        sheet = specs[0].selector.sheet_name
        expected = _groups(read, sheet, col, {"TBL14": 28, "TBL34": 25}.get(sheet, 37))
        assert sorted((a, b) for a, b, _ in selections) == expected
        for start, end, record in selections:
            fact = facts[record]
            assert fact.period.value == year
            labels = [read(sheet, "A", n)[0] for n in range(start, end + 1)]
            if sheet == "TBL34":
                assert labels == ["37 percent", "Form 8615"]
                assert [
                    (c.variable, c.operator, c.value) for c in fact.constraints
                ] == [
                    ("highest_marginal_tax_rate_class", "==", "37_percent_or_form_8615")
                ]
                note = fact.measure.concept_evidence_notes
                assert "IRS ** combined" in note and "split is not published" in note
                assert all(label in note for label in labels)
            else:
                _check_bounds(fact, labels)
            assert fact.value == read(sheet, col, start)[0] * _unit(read, sheet, col)


def _unit(read, sheet, col):
    assert "thousands of dollars" in read(sheet, "A", 2)[0].lower()
    heading = " ".join(read(sheet, col, 6)[0].split())
    return {"Number of returns": 1, "Amount": 1000}[heading]


@pytest.mark.parametrize(
    "package,year,path",
    [case for case in WORKBOOKS if (case.values[0].name, case.values[1]) in COLUMNS],
)
def test_combined_class_sums(package, year, path):
    if not path.is_file():
        pytest.skip(f"Workbook absent: {path}")
    report = validate_source_package(package, year=year)
    assert report.valid, report.errors
    source = load_source_package(package)
    read = _reader(path)
    facts = {f.source_record_id: f for f in source.build_facts(year)}
    assert len(facts) == report.counts["source_record_count"]
    specs = source.build_source_record_specs(year)
    sheet = specs[0].selector.sheet_name
    for col in COLUMNS[package.name, year].split():
        unit = _unit(read, sheet, col)
        values = {
            start: facts[spec.source_record_id].value
            for spec, _, column, start, _ in _selected(specs)
            if column == col
        }
        total_row = 10 if sheet == "TBL34" else 9
        total = values.pop(total_row)
        assert total == read(sheet, col, total_row)[0] * unit
        # One half-unit for each published class and for the rounded total.
        assert 2 * abs(sum(values.values()) - total) <= (len(values) + 1) * unit, col
        last = {"TBL14": 28, "TBL34": 25}.get(sheet, 37)
        assert sum(values.values()) == sum(
            read(sheet, col, row)[0] * unit for row in range(total_row + 1, last + 1)
        ), col


@pytest.mark.parametrize(
    "bad",
    [
        {"year": "2020"},
        {"year": 2019},
        {"measures": ["unknown"]},
        {"rows": [23, 23]},
        {"rows": [23, 29]},
        {"rows": [9, 11]},
        {"rows": [24, 23]},
        {"rows": [23]},
        {"extra": 1},
        {"measures": []},
        {"measures": ["alimony_paid_returns"] * 2},
    ],
)
def test_invalid_combined_rows(bad):
    source = load_source_package(ROOT / "packages/irs_soi/table_1_4")
    source.record_sets[0].payload["combined_agi_rows"][0].update(bad)
    with pytest.raises(ValueError, match="combined_agi_rows"):
        source.build_source_record_specs(2020)
