"""Revenue Scotland's LBTT facts by month for PolicyEngine/chronicle#501 item 3.

On 21 December 2026 Revenue Scotland had published no annual LBTT statistics for
2025/26. Two of its releases give the months instead:

- the LBTT monthly statistics for November 2026 (ODS), Tables 2 and 3, for each month
  of 2025/26: residential returns and LBTT excluding ADS by residential LBTT band, and
  the Additional Dwelling Supplement;
- the LBTT First Time Buyer Relief data for September 2026 (xlsx), for each month of
  2024/25 and 2025/26: the claims, their estimated cost and the LBTT excluding ADS
  declared due on them.

Each file is re-read with a reader that is not Chronicle's (pandas' ODF reader,
openpyxl). Each fact must be the cell in its own month's row and under its own header,
and parts must add to their totals within rounding.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import numbers
from pathlib import Path
import runpy

import openpyxl
from openpyxl.utils import column_index_from_string
import pandas as pd
import pytest
import yaml

from chronicle.artifacts import build_r2_key
from chronicle.bundle import UK_BUNDLE_SOURCES
from chronicle.consumer_contract import (
    build_semantic_fact_key,
    validate_consumer_fact_contract,
)
from chronicle.core import validate_facts
from chronicle.source_package import (
    SOURCE_PACKAGE_ALIASES,
    load_source_package,
    validate_source_package,
)

ROOT = Path(__file__).resolve().parents[1]
ABBR = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
BANDS = (
    "gbp_145k_or_less",
    "gbp_145k_to_250k",
    "gbp_250k_to_325k",
    "gbp_325k_to_750k",
    "over_gbp_750k",
)
MILLION = 1_000_000
MONEY, RETURNS = 100_000, 10  # the monthly release's rounding


def _months(first: tuple[int, int], count: int) -> tuple[tuple[int, int], ...]:
    start = first[0] * 12 + first[1] - 1
    return tuple(divmod(index, 12) for index in range(start, start + count))


@dataclass(frozen=True)
class Release:
    package_id: str
    directory: str
    record_sets: int
    facts: int
    months: tuple[tuple[int, int], ...]  # (year, month - 1)
    money_scale: int
    printed: Callable[[int, int], str]  # the row header for (year, month)
    label: Callable[[int, int], str]  # the source period label

    @property
    def data(self) -> Path:
        return ROOT / "db/data" / self.directory

    @property
    def package(self) -> Path:
        return ROOT / "packages" / self.directory / "source_package.yaml"


MONTHLY = Release(
    "revenue-scotland-monthly-lbtt-statistics-2026-11",
    "revenue_scotland/monthly_lbtt_statistics_2026_11",
    24,
    12 * (12 + 5),  # Table 2's 12 columns and Table 3's 5, each month
    _months((2025, 4), 12),
    MILLION,
    lambda year, month: f"{ABBR[month - 1]}-{year % 100:02d} P",
    lambda year, month: f"{ABBR[month - 1]}-{year % 100:02d}",
)
RELIEF = Release(
    "revenue-scotland-lbtt-first-time-buyer-relief-2026-09",
    "revenue_scotland/lbtt_first_time_buyer_relief_2026_09",
    24,
    24 * 3,
    _months((2024, 4), 24),
    1_000,
    lambda year, month: f"{year}/{month:02d}",
    lambda year, month: f"{year}/{month:02d}",
)
RELEASES = pytest.mark.parametrize(
    "release", (MONTHLY, RELIEF), ids=lambda release: release.package_id
)


def _period(month: tuple[int, int]) -> str:
    year, index = month
    return f"{year}-{index + 1:02d}"


def _facts(release: Release) -> list:
    return load_source_package(release.package_id).build_facts(2026)


def _manifest(release: Release) -> dict:
    return yaml.safe_load((release.data / "manifest.yaml").read_text(encoding="utf-8"))


def _reader(release: Release) -> Callable[[str, int, str], object]:
    """cell(sheet, row, column) from the pinned file, read without Chronicle."""
    ((_, entry),) = _manifest(release)["files"].items()
    path = release.data / entry["filename"]
    if path.suffix == ".ods":
        frames = pd.read_excel(path, engine="odf", sheet_name=None, header=None)

        def cell(sheet: str, row: int, column: str) -> object:
            frame = frames[sheet]
            index = column_index_from_string(column)
            if row > frame.shape[0] or index > frame.shape[1]:
                return None
            value = frame.iat[row - 1, index - 1]
            return None if pd.isna(value) else value

        return cell
    workbook = openpyxl.load_workbook(path, data_only=True)
    return lambda sheet, row, column: workbook[sheet][f"{column}{row}"].value


@pytest.fixture(scope="module")
def monthly_value():
    """{(table, period, measure): value} of the monthly release's facts."""
    values = {}
    for fact in _facts(MONTHLY):
        table = fact.layout.record_set_id.split(".")[2]
        key = (table, fact.period.value, fact.layout.measure_id)
        assert key not in values, key
        values[key] = fact.value
    return values


@pytest.fixture(scope="module")
def relief_value():
    """{(period, measure): value} of the relief file's facts."""
    values = {}
    for fact in _facts(RELIEF):
        key = (fact.period.value, fact.layout.measure_id)
        assert key not in values, key
        values[key] = fact.value
    return values


@RELEASES
def test_packages_validate_and_register(release):
    report = validate_source_package(release.package.parent, year=2026)
    assert report.valid, report.to_dict()
    assert not report.warnings
    assert report.counts["record_set_count"] == release.record_sets
    assert SOURCE_PACKAGE_ALIASES[release.package_id] == Path(release.directory)
    assert release.package_id in UK_BUNDLE_SOURCES
    assert not any(
        isinstance(token, (yaml.AnchorToken, yaml.AliasToken))
        for token in yaml.scan(release.package.read_text(encoding="utf-8"))
    )
    facts = _facts(release)
    assert len(facts) == release.facts
    assert validate_facts(facts).valid
    assert max(Counter(build_semantic_fact_key(f) for f in facts).values()) == 1
    assert {f.geography.id for f in facts} == {"S92000003"}
    assert {f.period.type for f in facts} == {"month"}
    assert {f.period.value for f in facts} == {_period(m) for m in release.months}
    assert {f.entity.name for f in facts} == {"return"}
    assert all(isinstance(f.value, int) for f in facts)


@RELEASES
def test_generator_reproduces_the_committed_package(release):
    generator = runpy.run_path(str(ROOT / "scripts/build_uk_501_packages.py"))
    assert generator["BUILDERS"][release.directory]() == release.package.read_text(
        encoding="utf-8"
    )


@RELEASES
def test_manifest_pins_bytes_licence_and_the_r2_key(release):
    manifest = _manifest(release)
    assert manifest["source_id"] == "revenue_scotland"
    assert manifest["package_id"] == release.package_id
    assert manifest["license"] == "Open Government Licence v3.0"
    assert manifest["license_url"].endswith("/open-government-licence/version/3/")
    ((year, entry),) = manifest["files"].items()
    content = (release.data / entry["filename"]).read_bytes()
    assert hashlib.sha256(content).hexdigest() == entry["sha256"]
    assert len(content) == entry["size_bytes"]
    key = build_r2_key(
        source_id="revenue_scotland",
        package_id=release.package_id,
        year=year,
        sha256=entry["sha256"],
        filename=entry["filename"],
        package_path=release.data / "manifest.yaml",
    )
    assert key == (
        f"raw/uk/revenue_scotland/{release.package_id}/{year}/{entry['sha256']}/"
        f"{entry['filename']}"
    )
    if "storage" in entry:  # once `chronicle publish-raw` has run
        assert entry["storage"]["r2"]["key"] == key


@RELEASES
def test_every_fact_is_its_cell(release):
    """The month's printed label heads the fact's row (with the release's P, which
    marks provisional data), its column's printed header heads its column, and the
    fact is the printed value, money scaled to pounds."""
    package = yaml.safe_load(release.package.read_text(encoding="utf-8"))
    cells = {}
    for record_set in package["record_sets"]:
        (row,) = record_set["rows"]
        for measure in record_set["measures"]:
            cells[
                f"{record_set['record_set_id']}.{row['value_id']}.{measure['measure_id']}"
            ] = (record_set["sheet_name"], row["row_number"], measure)
    cell = _reader(release)
    for fact in _facts(release):
        sheet, row, measure = cells[fact.source_record_id]
        year, month = (int(part) for part in fact.period.value.split("-"))
        assert cell(sheet, row, "A") == release.printed(year, month)
        assert fact.period_coverage.source_period_label == release.label(year, month)
        column = measure["column"]
        header = cell(sheet, measure["expected_column_header_row"], column)
        assert header == measure["expected_column_header"], fact.source_record_id
        printed = cell(sheet, row, column)
        assert isinstance(printed, numbers.Real), (fact.source_record_id, printed)
        if fact.measure.unit == "gbp":
            assert fact.value == round(printed * release.money_scale)
        else:
            assert fact.measure.unit == "count"
            assert fact.value == printed, fact.source_record_id


def test_parts_add_to_totals_within_rounding(monthly_value):
    """In each month of 2025/26: the five bands add to all bands, for returns and
    for tax; gross ADS is the repayment claimed plus net ADS; and Table 3's net ADS
    is Table 1's net ADS, residential plus non-residential, so Table 3 covers ADS on
    all returns (Table 1 is not ported, so it is read from the file). Values are
    rounded, so n parts may miss their total by (n + 1) half units."""
    checks = 0

    def close(total, parts, unit):
        nonlocal checks
        assert abs(sum(parts) - total) <= (len(parts) + 1) * unit / 2, (total, parts)
        checks += 1

    cell = _reader(MONTHLY)
    for month in MONTHLY.months:
        period = _period(month)

        def get(table, measure, period=period):
            return monthly_value[(table, period, measure)]

        close(
            get("table_2", "returns_all_bands"),
            [get("table_2", f"returns_{band}") for band in BANDS],
            RETURNS,
        )
        close(
            get("table_2", "tax_declared_due_all_bands"),
            [get("table_2", f"tax_declared_due_{band}") for band in BANDS],
            MONEY,
        )
        net = get("table_3", "net_ads")
        close(
            get("table_3", "ads_gross_declared_due"),
            [get("table_3", "ads_reclaimed"), net],
            MONEY,
        )
        year, index = month
        row = 5 + (year - 2015) * 12 + index + 1 - 4  # Table 1 starts in April 2015
        assert cell("Table_1", row, "A") == MONTHLY.printed(year, index + 1)
        assert net == round(cell("Table_1", row, "L") * MILLION)
        close(net, [cell("Table_1", row, c) * MILLION for c in "DH"], MONEY)
    assert checks == 12 * 4


def test_months_of_2025_26_and_the_relief_months(monthly_value, relief_value):
    def table_2(period, measure):
        return monthly_value[("table_2", period, measure)]

    def table_3(period, measure):
        return monthly_value[("table_3", period, measure)]

    assert table_2("2025-04", "returns_all_bands") == 8_080
    assert table_2("2025-04", "tax_declared_due_all_bands") == 38_500_000
    assert table_2("2025-04", "returns_gbp_145k_or_less") == 2_700
    assert table_2("2025-04", "tax_declared_due_gbp_145k_or_less") == 0
    assert table_2("2026-03", "returns_all_bands") == 7_840
    assert table_2("2026-03", "tax_declared_due_all_bands") == 36_000_000
    assert table_3("2025-04", "ads_declared_due") == 1_610
    assert table_3("2025-04", "ads_gross_declared_due") == 23_600_000
    assert table_3("2025-04", "ads_repayment_claims") == 320
    assert table_3("2025-04", "ads_reclaimed") == 8_600_000
    assert table_3("2025-04", "net_ads") == 15_000_000
    assert table_3("2026-03", "net_ads") == 15_800_000
    assert relief_value[("2024-04", "claims")] == 1_500
    assert relief_value[("2024-04", "estimated_cost")] == 780_000
    assert relief_value[("2024-04", "tax_declared_due")] == 3_657_000
    assert relief_value[("2025-04", "claims")] == 1_650
    assert relief_value[("2025-04", "estimated_cost")] == 867_000
    assert relief_value[("2026-03", "tax_declared_due")] == 4_266_000


@RELEASES
def test_facts_meet_the_consumer_contract(release):
    """Needs the R2 object that `chronicle publish-raw` records in the manifest."""
    report = validate_consumer_fact_contract(_facts(release))
    assert report.valid, report.to_dict()["errors"][:3]
