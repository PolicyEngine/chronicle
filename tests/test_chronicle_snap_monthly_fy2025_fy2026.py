"""Check monthly SNAP selectors against both publisher workbooks directly."""

import hashlib
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import openpyxl
import pytest
import yaml

from chronicle.artifacts import build_r2_key
from chronicle.bundle import build_bundle
from chronicle.consumer_contract import validate_consumer_fact_contract
from chronicle.core import validate_facts
from chronicle.source_package import SOURCE_PACKAGE_ALIASES, load_source_package
from chronicle.sources import admin_packages
from chronicle.sources.cells import validate_source_cells
from chronicle.suite import build_source_suite

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "db/data/usda_snap/fy69_to_current"
ZIP = DATA / "snap-zip-fy69tocurrent-11.zip"
EARLIER = DATA / "snap-zip-fy69tocurrent-6.zip"
DIGEST = "3feaab40ff04c232351fb5cd4f74378cd071c061f87c5e71e4c2e0b1f601a611"
URL = f"https://www.fna.usda.gov/sites/default/files/resource-files/{ZIP.name}"
YEARS = (2025, 2026)
SUMMARY = "US Summary"
UNPUBLISHED = {
    "American Samoa",
    "Commonwealth of Northern Mariana Islands",
    "Puerto Rico",
}
# Header address, header, unit, entity and role for each measure.
MEASURES = {
    "usda_snap.monthly_participating_households": (
        "B7",
        "Household",
        "count",
        "household",
        "snap_household",
    ),
    "usda_snap.monthly_participating_persons": (
        "C7",
        "Persons",
        "count",
        "person",
        "snap_participant",
    ),
    "usda_snap.monthly_benefits": ("D6", "Cost", "usd", "government", "snap_program"),
}


def _id(year):
    return f"usda-snap-fy{year}-monthly-state-caseloads"


def _manifest(year):
    path = DATA / f"manifest_fy{year}_monthly_source_package.yaml"
    return yaml.safe_load(path.read_text())


def _member(year):
    return f"FY{year % 100}.xlsx"


def _book(year, path=ZIP):
    with ZipFile(path) as archive:
        content = archive.read(_member(year))
    return openpyxl.load_workbook(BytesIO(content), data_only=True)


def _blocks(book):
    """Find each geography by the name thirteen rows above its Total."""
    blocks = {}
    for sheet in book:
        for row in range(1, sheet.max_row - 12):
            if sheet.cell(row + 13, 1).value != "Total":
                continue
            name = sheet.cell(row, 1).value
            if name == sheet.title and name != SUMMARY:
                continue
            assert name and name not in blocks
            blocks[name] = (sheet, row)
    return blocks


def _key(fact):
    name = SUMMARY if fact.geography.level == "country" else fact.geography.name
    return name, fact.period.value, fact.measure.concept


@pytest.fixture(scope="module")
def built():
    result = {}
    for year in YEARS:
        package = load_source_package(_id(year))
        cells = package.build_source_cells(year)
        records = package.build_source_records(year, cells=cells)
        facts = package.build_facts(year, cells=cells)
        assert len(cells) == 6_288
        assert validate_source_cells(cells).valid
        assert validate_facts(facts).valid
        assert validate_consumer_fact_contract(facts).valid
        result[year] = {r.source_record_id: r for r in records}, facts
    return result


@pytest.mark.parametrize("year", YEARS)
def test_manifest_uses_package_storage(year):
    manifest = _manifest(year)
    assert manifest["package_id"] == _id(year)
    assert list(manifest["files"]) == [year]
    entry = manifest["files"][year]
    assert entry["filename"] == ZIP.name
    assert entry["source_url"] == URL
    assert entry["sha256"] == DIGEST == hashlib.sha256(ZIP.read_bytes()).hexdigest()
    assert entry["size_bytes"] == 1_662_747 == ZIP.stat().st_size
    assert entry["fetched_at"] == "2026-11-26T14:04:23+00:00"
    key = build_r2_key(
        source_id="usda_snap",
        package_id=_id(year),
        year=year,
        sha256=DIGEST,
        filename=ZIP.name,
    )
    assert entry["storage"]["r2"] == {
        "provider": "r2",
        "bucket": "ledger-raw",
        "key": key,
        "uri": f"r2://ledger-raw/{key}",
    }


@pytest.mark.parametrize("year", YEARS)
def test_every_published_cell(built, year):
    records, facts = built[year]
    book = _book(year)
    blocks = _blocks(book)
    assert len(blocks) == 53 + len(UNPUBLISHED) + 1
    for sheet in book:
        assert sheet["A2"].value == (
            "SNAP Monthly State Participation and Benefit Summary P-EBT/Other "
            f"Excluded - Public Data, Fiscal Year {year}"
        )
        assert sheet["F1"].value == "11/13/2026"
        for address, header, *_ in MEASURES.values():
            assert sheet[address].value == header

    expected = {}
    for name, (sheet, heading) in blocks.items():
        for row in range(heading + 1, heading + 13):
            month = datetime.strptime(sheet.cell(row, 1).value, "%b %Y")
            period = month.strftime("%Y-%m")
            for concept, (header, *_) in MEASURES.items():
                cell = sheet[f"{header[0]}{row}"]
                if name in UNPUBLISHED or period == "2026-09":
                    assert cell.value == "--"
                    continue
                assert cell.data_type == "n" and cell.value is not None
                expected[name, period, concept] = cell, header, heading

    assert len(expected) == len(facts) == {2025: 1944, 2026: 1782}[year]
    for fact in facts:
        cell, header, heading = expected.pop(_key(fact))
        assert fact.value == cell.value
        assert records[fact.source_record_id].source_cell_addresses == (
            cell.coordinate,
            header,
            "A2",
            f"A{heading}",
        )
    assert not expected


@pytest.mark.parametrize("year", YEARS)
def test_measures_and_provenance(built, year):
    _, facts = built[year]
    with ZipFile(ZIP) as archive:
        digest = hashlib.sha256(archive.read(_member(year))).hexdigest()
    uri = _manifest(year)["files"][year]["storage"]["r2"]["uri"]
    months = [f"{year - 1}-{m}" for m in (10, 11, 12)] + [
        f"{year}-{m:02}" for m in range(1, 10 if year == 2025 else 9)
    ]
    assert Counter((f.period.value, f.measure.concept) for f in facts) == {
        (month, concept): 54 for month in months for concept in MEASURES
    }
    ids = {f.geography.id for f in facts}
    assert {"0400000US66", "0400000US78", "0400000US11"} <= ids
    assert {"0400000US60", "0400000US69", "0400000US72"}.isdisjoint(ids)
    states = defaultdict(Decimal)
    national = {}
    for fact in facts:
        assert fact.period.type == "month"
        assert fact.provenance_class == "administrative"
        assert fact.aggregation.method == "sum"
        assert (fact.measure.unit, fact.entity.name, fact.entity.role) == MEASURES[
            fact.measure.concept
        ][2:]
        assert fact.source.source_file == f"{ZIP.name}!{_member(year)}"
        assert fact.source.source_sha256 == digest
        assert fact.source.url == URL
        assert fact.source.raw_r2_uri == uri
        assert fact.source.vintage == (
            f"fiscal_year_{year}_through_{months[-1].replace('-', '_')}"
        )
        assert fact.source_cell_keys
        key = fact.period.value, fact.measure.concept
        if fact.geography.level == "country":
            assert fact.geography.id == "0100000US"
            national[key] = Decimal(str(fact.value))
        else:
            assert fact.geography.level == "state"
            states[key] += Decimal(str(fact.value))
    assert len(national) == 3 * len(months)
    assert states == national


def test_calendar_2025_has_no_gap_or_overlap(built):
    assert Counter(
        fact.period.value
        for _, facts in built.values()
        for fact in facts
        if fact.period.value.startswith("2025-")
    ) == {f"2025-{m:02}": 162 for m in range(1, 13)}


def test_fy2026_partial_totals_are_excluded(built):
    sheet = _book(2026)[SUMMARY]
    assert sheet["A20"].value == "Sep 2026"
    assert [sheet[f"{col}20"].value for col in "BCD"] == ["--"] * 3
    assert sheet["A21"].value == "Total"
    totals = [sheet[f"{col}21"].value for col in "BCD"]
    assert totals == [
        pytest.approx(20_524_160.2727),
        pytest.approx(37_840_558.0909),
        78_578_233_078,
    ]
    assert set(totals).isdisjoint(
        f.value for f in built[2026][1] if f.geography.level == "country"
    )


def test_revision(built):
    """Compare every overlapping selector after confirming unchanged layout."""
    old = _book(2025, EARLIER)
    new = _book(2025)
    assert old.sheetnames == new.sheetnames
    filled = set()
    for sheet in old:
        assert sheet["F1"].value == datetime(2025, 6, 13)
        for before, after in zip(sheet, new[sheet.title], strict=True):
            for a, b in zip(before, after, strict=True):
                if a.coordinate == "F1":
                    continue
                if isinstance(a.value, int | float):
                    assert isinstance(b.value, int | float)
                elif a.value == "--" and isinstance(b.value, int | float):
                    filled.add(before[0].value)
                else:
                    assert a.value == b.value
    assert filled == {datetime(2025, m, 1).strftime("%b %Y") for m in range(4, 10)}

    records, facts = built[2025]
    blocks = _blocks(old)
    earlier_ids = []
    numeric = revisions = prior = revised_prior = 0
    geographies, months = set(), set()
    for fact in facts:
        name, period, concept = _key(fact)
        address = records[fact.source_record_id].source_cell_addresses[0]
        value = blocks[name][0][address].value
        if period >= "2025-04":
            assert value == "--"
            continue
        assert isinstance(value, int | float)
        numeric += 1
        if value != fact.value:
            revisions += 1
            months.add(period)
        if name != SUMMARY and concept != "usda_snap.monthly_benefits":
            prior += 1
            earlier_ids.append(fact.source_record_id)
            if value != fact.value:
                revised_prior += 1
                geographies.add(name)
    assert (prior, revised_prior, len(geographies)) == (636, 55, 9)
    # The IDs of the package before the monthly dollars and the US total came in.
    assert hashlib.sha256("\n".join(sorted(earlier_ids)).encode()).hexdigest() == (
        "0873d9069088288a0f867dceb2121a0832d2df3b81aab5a1a0808abed7dded78"
    )
    assert (numeric, revisions) == (972, 160)
    assert months == {"2024-10", "2024-11", "2024-12", "2025-01", "2025-02", "2025-03"}


def _reject(monkeypatch, year, book, message):
    monkeypatch.setattr(admin_packages, "load_workbook", lambda *a, **kw: book)
    builder = admin_packages.PACKAGE_BUILDERS[_id(year)][1]
    with pytest.raises(ValueError, match=message):
        builder(ROOT)


@pytest.mark.parametrize("year", YEARS)
@pytest.mark.parametrize(
    "sheet,address,value",
    [("NERO", "D9", "123"), ("MARO", "C9", None), (SUMMARY, "B9", True)],
)
def test_bad_measure(monkeypatch, year, sheet, address, value):
    book = _book(year)
    book[sheet][address] = value
    _reject(monkeypatch, year, book, f"{sheet}!{address}")


@pytest.mark.parametrize("year", YEARS)
def test_unpublished_month_label(monkeypatch, year):
    book = _book(year)
    rows = [h + 1 for s, h in _blocks(book).values() if s.title == "NERO"]
    assert len(rows) == 8
    for row in rows:
        book["NERO"][f"A{row}"] = "Oct 2035"
        for column in "BCD":
            book["NERO"][f"{column}{row}"] = "--"
    _reject(monkeypatch, year, book, f"Expected SNAP month {year - 1}-10 on NERO")


def test_unpublished_september_label(monkeypatch):
    book = _book(2026)
    assert book["MARO"]["B20"].value == "--"
    book["MARO"]["A20"] = "Sep 2036"
    _reject(monkeypatch, 2026, book, "Expected SNAP month 2026-09 on MARO")


@pytest.mark.parametrize(
    "sheet,edits,message",
    [
        ("MARO", {"B84": 1}, "row 84"),
        ("WRO", {"C24": 1}, "row 24"),
        ("WRO", {"D144": 1}, "row 144"),
        ("MARO", {"B84": 1, "A96": "Totals"}, "row 84"),
        ("MARO", {"B84": 1, "A83": "MARO"}, "2 regional-office blocks"),
        ("MARO", {"B84": 1, "A83": "Delaware"}, "row 84"),
        ("MARO", {"B84": 1, "A83": None, "B83": "Puerto Rico"}, "row 84"),
        ("MARO", {"A111": "Totals"}, "row 111"),
        ("MARO", {"A111": "Oct 2025"}, "row 111"),
        (SUMMARY, {"A8": "Other"}, "US Summary"),
        (SUMMARY, {"A2": "Other"}, "title"),
    ],
)
def test_layout(monkeypatch, sheet, edits, message):
    book = _book(2025)
    for address, value in edits.items():
        book[sheet][address] = value
    _reject(monkeypatch, 2025, book, message)


@pytest.mark.parametrize("swap", [True, False])
def test_misplaced_block(monkeypatch, swap):
    """Copy Puerto Rico over Virginia, optionally moving Virginia into its slot."""
    book = _book(2025)
    sheet, source = _blocks(book)["Puerto Rico"]
    _, dest = _blocks(book)["Virginia"]
    for offset in range(14):
        for col in range(1, 5):
            a, b = sheet.cell(source + offset, col), sheet.cell(dest + offset, col)
            b.value, a.value = a.value, b.value if swap else a.value
    message = "row 84" if swap else "Unexpected geography heading for Virginia"
    _reject(monkeypatch, 2025, book, message)


@pytest.mark.parametrize("shorten", [True, False])
def test_office_slot_and_length(monkeypatch, shorten):
    book = _book(2025)
    sheet = book["MARO"]
    assert sheet["A128"].value == "MARO"
    if shorten:
        # A shortened office block would hide a new measure among the last rows.
        sheet["A138"] = "Total"
        sheet["A139"] = "Puerto Rico"
        sheet["A140"] = "Oct 2024"
        sheet["B140"] = 1
    else:
        for row in sheet.iter_rows(min_row=128, max_row=141):
            for cell in row:
                cell.value = None
        sheet["A83"] = "MARO"
        sheet["B84"] = 1
    _reject(monkeypatch, 2025, book, "no regional-office block at row 128")


def test_short_dimension(monkeypatch):
    """Read the actual rows even if the stored XML dimension ends early."""
    book = _book(2025)
    book["MARO"]["B151"] = 1
    declared = book["MARO"].calculate_dimension()
    raw, changed = BytesIO(), BytesIO()
    book.save(raw)
    with ZipFile(raw) as source, ZipFile(changed, "w") as target:
        for part in source.namelist():
            data = source.read(part)
            if part.startswith("xl/worksheets/"):
                data = data.replace(
                    f'<dimension ref="{declared}"'.encode(), b'<dimension ref="A1:F146"'
                )
            target.writestr(part, data)
    assert openpyxl.load_workbook(changed, read_only=True)["MARO"].max_row == 146
    assert openpyxl.load_workbook(changed)["MARO"]["B151"].value == 1

    def load(stream, **kwargs):
        return openpyxl.load_workbook(changed, **kwargs)

    monkeypatch.setattr(admin_packages, "load_workbook", load)
    with pytest.raises(ValueError, match="MARO row 151"):
        admin_packages.build_usda_snap_monthly_package(ROOT)


@pytest.mark.parametrize("year", YEARS)
def test_build_year_does_not_relabel(built, year):
    def values(facts):
        return sorted((f.source_record_id, f.value, f.period.value) for f in facts)

    other = load_source_package(_id(year)).build_facts(2023)
    assert values(other) == values(built[year][1])


@pytest.mark.parametrize("year", (2024, *YEARS))
def test_acceptance(tmp_path, year):
    package = "usda-snap-fy69-to-current" if year == 2024 else _id(year)
    suite = build_source_suite(package, tmp_path / package, year=year)
    assert suite.agent_acceptance.valid
    assert suite.agent_acceptance.counts["row_semantic_error_count"] == 0


def test_fy2026_record_sets_mirror_fy2025():
    """Compare all selectors after removing only the known year differences."""

    def selectors(year):
        path, _ = admin_packages.PACKAGE_BUILDERS[_id(year)]
        assert Path("packages") / SOURCE_PACKAGE_ALIASES[_id(year)] == path.parent
        sets = yaml.safe_load((ROOT / path).read_text())["record_sets"]
        assert {s["record_set_spec_id"] for s in sets} == {
            f"usda_snap.monthly_{scope}_{measure}.v1"
            for scope in ("national", "state")
            for measure in ("households", "persons", "benefits")
        }
        for item in sets:
            period = item.pop("period")
            month = datetime.strptime(period, "%Y-%m")
            prefix = f"usda_snap.month{month:%Y_%m}."
            assert item.pop("source_record_id_prefix") == item["record_set_id"]
            assert item["record_set_id"].startswith(prefix)
            item["record_set_id"] = item["record_set_id"].removeprefix(prefix)
            for row in item["rows"]:
                assert row.pop("expected_row_header") == month.strftime("%b %Y")
                title = row["guard_cells"][0].pop("expected_value")
                assert title.endswith(f"Fiscal Year {year}")
            if month.month != 9:
                yield month.month, item

    assert list(selectors(2025)) == list(selectors(2026))


def test_monthly_bundle(tmp_path):
    report = build_bundle(
        tmp_path / "snap", year=2023, sources=[_id(year) for year in YEARS]
    )
    assert report.valid
    assert report.coverage["fact_count"] == 3726
    counts = report.coverage["counts"]
    assert counts["by_source_table"] == {
        "usda_snap:SNAP FY2025 Monthly State Participation": 1944,
        "usda_snap:SNAP FY2026 Monthly State Participation": 1782,
    }
    assert len(counts["by_period"]) == 23
    assert set(counts["by_period"].values()) == {162}
    assert counts["by_geography"]["country:0100000US"] == 69
    assert counts["by_geography"]["state:0400000US06"] == 69
