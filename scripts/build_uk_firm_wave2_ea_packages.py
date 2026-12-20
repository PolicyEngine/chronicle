"""Generate the Employment Allowance take-up package of PolicyEngine/chronicle#484.

Run from the repository root:

    uv run python scripts/build_uk_firm_wave2_ea_packages.py

``--check`` compares the generated manifest and package YAML with the committed
files instead of writing. It covers one file, downloaded on 17 December 2026: HMRC's
'Employment Allowance take-up: 2025 to 2026 tax year estimate' (published 30 June
2026), by sector, region and employer size.

The 2024 to 2025 edition stays registered as hmrc-employment-allowance-take-up-2024-25
(written by ``scripts/build_uk_firm_wave1b_packages.py``), because Microcosm pins it.
This package registers only the tax year that package does not hold, 2025-26. The
newer workbook reprints 2023-24 and 2024-25; this generator compares every reprinted
cell with the 2024 to 2025 workbook and stops if any differs from ``REVISIONS``.

Chronicle stores the published cells only. Sums, shares, ratios and any mapping of
these rows onto the firm model's categories are consumer work (Microcosm).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yaml  # noqa: E402
from build_uk_firm_wave1_packages import (  # noqa: E402
    ISSUE as WAVE1_ISSUE,
)
from build_uk_firm_wave1_packages import (  # noqa: E402
    PACKAGES,
    ROOT,
    Artifact,
    artifact_block,
    dump,
    guard,
)
from build_uk_firm_wave1b_packages import (  # noqa: E402
    EA,
    EA_COMMON,
    EA_OVERVIEW,
    EA_PSEUDO,
    EA_REGION,
    EA_SECTOR,
    EA_SIZE,
    EA_SIZES,
    EA_YEARS,
    GOV_UK_LICENCE,
    SIC_SECTIONS,
    VALUE_LABELS,
    ea_measure,
    fact_count,
    geography,
    ods_grid,
    package,
    require_quotes,
    row,
    split_by_markers,
    tax_year,
)

SCRIPT = "scripts/build_uk_firm_wave2_ea_packages.py"
ISSUE = "PolicyEngine/chronicle#484"
EXTRACTED_AT = "2026-12-17"
assert WAVE1_ISSUE.endswith("#483"), WAVE1_ISSUE

EA25_PAGE = (
    "https://www.gov.uk/government/statistics/"
    "employment-allowance-take-up-2025-to-2026-tax-year-estimate"
)
EA25 = Artifact(
    directory="hmrc/employment_allowance_take_up_2025_26",
    filename="Employment_Allowance_2025-2026.ods",
    sha256="dd73d60ec61ae84c06d8690f196e0f83fa919500098719f019f5cd59901dde9f",
    size_bytes=36615,
    year=2025,
    package_id="hmrc-employment-allowance-take-up-2025-26",
    source_url=(
        "https://assets.publishing.service.gov.uk/media/6a3957dfc6e94f095f3efc21/"
        "Employment_Allowance_2025-2026.ods"
    ),
    source_page=EA25_PAGE,
    table="Employment Allowance take-up: 2025 to 2026 tax year estimate "
    "(published 30 June 2026)",
    attribution=(
        "Source: HM Revenue and Customs, Employment Allowance take-up statistics, "
        "2025 to 2026 tax year. Contains public sector information licensed under the "
        "Open Government Licence v3.0."
    ),
    fetched_at="2026-12-17T09:43:12+00:00",
    provenance_notes=(
        "Downloaded from source_url on 17 December 2026 for this registration, at the "
        "approval of the maintainer, Vahid. No Microcosm fixture pins this edition: "
        "Microcosm's UK firm fixture firm_employment_allowance_takeup_2024_25 pins the "
        "2024 to 2025 edition, registered as hmrc-employment-allowance-take-up-2024-25."
    ),
    source_id="hmrc",
    license_evidence=GOV_UK_LICENCE.format(page=EA25_PAGE),
)
PACKAGE_ID = EA25.package_id
PACKAGE_PATH = (
    PACKAGES / "hmrc/employment_allowance_take_up_2025_26/source_package.yaml"
)

# Cells the 2025 to 2026 edition prints differently from the 2024 to 2025 edition,
# for the tax years hmrc-employment-allowance-take-up-2024-25 holds:
# (sheet, row, row label, tax year, column header, 2024-25 edition, 2025-26 edition).
# None are ported; the generator stops if the comparison finds anything else.
REVISIONS: tuple[tuple, ...] = ()

HEADER = re.compile(
    r"(\d{4}) to (\d{4}) tax year: "
    r"(Employers benefitting from EA|% of EA beneficiaries)"
)
COUNT = "Employers benefitting from EA"
FIRST_ROW = 7
TOTAL_ROWS = {EA_SECTOR: 24, EA_REGION: 19, EA_SIZE: 11}
SHEETS = (EA_SECTOR, EA_REGION, EA_SIZE)
# Rows the package reads (the Total row once, from the sector sheet, as wave 1 does).
LAST_ROWS = {EA_SECTOR: 24, EA_REGION: 18, EA_SIZE: 10}
ROUNDING_ROW = {EA_SECTOR: 3, EA_REGION: 2, EA_SIZE: 2}
# Sentences the header and period notes quote: sheet -> (row, label, quoted text).
QUOTED = {
    EA_SECTOR: (
        (2, "'Other' sector definition", "'Other' sector includes:"),
        (
            5,
            "apportionment",
            "Cases without sector information have been apportioned",
        ),
    ),
    EA_REGION: (
        (
            4,
            "apportionment",
            "Cases without region information have been apportioned",
        ),
        (
            5,
            "location",
            "is taken from the BLT which contains details of enterprise level "
            "addresses",
        ),
    ),
    EA_SIZE: (
        (
            4,
            "apportionment",
            "Cases without employer size information have been apportioned",
        ),
        (
            5,
            "employer size",
            "the number of employees being employed by the PAYE scheme at the end of "
            "the tax year",
        ),
    ),
}
ROUNDING = "rounded to the nearest 1,000"


def printed_years(grid: dict, sheet: str) -> dict[int, dict[str, str]]:
    """Opening year -> {column header kind: column} from a sheet's row 6."""
    years: dict[int, dict[str, str]] = {}
    for (name, number, column), value in grid.items():
        if name != sheet or number != 6 or not isinstance(value, str):
            continue
        found = HEADER.fullmatch(value)
        if not found:
            continue
        opening, closing, kind = int(found[1]), int(found[2]), found[3]
        if closing != opening + 1:
            raise SystemExit(f"{sheet}!{column}6: {value!r}")
        years.setdefault(opening, {})[kind] = column
    if any(set(kinds) != {COUNT, "% of EA beneficiaries"} for kinds in years.values()):
        raise SystemExit(f"{sheet}: a tax year lacks a count or a share column")
    return years


def row_labels(grid: dict, sheet: str) -> dict[str, int]:
    """Column A label -> row, from the first data row to the Total row."""
    labels = {
        grid[(sheet, number, "A")]: number
        for number in range(FIRST_ROW, TOTAL_ROWS[sheet] + 1)
    }
    if len(labels) != TOTAL_ROWS[sheet] - FIRST_ROW + 1:
        raise SystemExit(f"{sheet}: repeated row label")
    if grid[(sheet, TOTAL_ROWS[sheet], "A")] != "Total":
        raise SystemExit(f"{sheet}!A{TOTAL_ROWS[sheet]} is not 'Total'")
    if grid.get((sheet, TOTAL_ROWS[sheet] + 1, "A")) != "End of worksheet":
        raise SystemExit(f"{sheet}: rows after the Total row")
    return labels


def year_label(opening: int) -> str:
    return f"{opening} to {opening + 1}"


def compare_reprints(old: dict, new: dict) -> tuple[list[tuple], int]:
    """Every cell both editions print for the years the 2024-25 package holds."""
    held = {opening for opening, _ in EA_YEARS}
    revisions: list[tuple] = []
    compared = 0
    for sheet in SHEETS:
        old_years, new_years = printed_years(old, sheet), printed_years(new, sheet)
        old_rows, new_rows = row_labels(old, sheet), row_labels(new, sheet)
        if old_rows != new_rows:
            raise SystemExit(f"{sheet}: the editions' row labels differ")
        for label, number in new_rows.items():
            if (
                sheet != EA_SIZE
                and old[(sheet, number, "B")] != new[(sheet, number, "B")]
            ):
                raise SystemExit(
                    f"{sheet}!B{number}: the editions' descriptions differ"
                )
            for opening in sorted(held & set(new_years)):
                for kind, column in new_years[opening].items():
                    before = old[(sheet, number, old_years[opening][kind])]
                    after = new[(sheet, number, column)]
                    compared += 1
                    if before != after:
                        revisions.append(
                            (
                                sheet,
                                number,
                                label,
                                year_label(opening),
                                f"{year_label(opening)} tax year: {kind}",
                                before,
                                after,
                            )
                        )
    old_overview = {
        old[(EA_OVERVIEW, n, "A")]: old[(EA_OVERVIEW, n, "B")] for n in range(4, 15)
    }
    new_overview = {
        new[(EA_OVERVIEW, n, "A")]: (n, new[(EA_OVERVIEW, n, "B")])
        for n in range(4, 16)
    }
    for opening in sorted(held):
        number, after = new_overview[year_label(opening)]
        before = old_overview[year_label(opening)]
        compared += 1
        if before != after:
            revisions.append(
                (
                    EA_OVERVIEW,
                    number,
                    year_label(opening),
                    year_label(opening),
                    "Employers benefitting from EA",
                    before,
                    after,
                )
            )
    return revisions, compared


def ea_rows(grid: dict, sheet: str) -> tuple[list[dict], dict]:
    """The rows wave 1 reads from ``sheet``, with its filters and geographies."""
    rows: list[dict] = []
    if sheet == EA_SECTOR:
        for offset, row_number in enumerate(range(FIRST_ROW, LAST_ROWS[sheet])):
            code = grid[(sheet, row_number, "A")]
            if code == "B,D,E,O,U":
                filters = {"hmrc_ea_sector": "b_d_e_o_u_other"}
                value_id = "b_d_e_o_u_other"
                text = VALUE_LABELS["hmrc_ea_sector"][value_id]
            else:
                if code not in SIC_SECTIONS:
                    raise SystemExit(f"{sheet}!A{row_number}: {code!r}")
                filters = {"sic2007_section": code}
                value_id = f"section_{code.lower()}"
                text = SIC_SECTIONS[code]
            rows.append(
                row(
                    value_id,
                    text,
                    row_number,
                    code,
                    ordinal=offset,
                    filters=filters,
                    guards=[
                        guard(
                            "B",
                            row_number,
                            grid[(sheet, row_number, "B")],
                            "sector description",
                        )
                    ],
                )
            )
        rows.append(
            row(
                "total",
                "All employers",
                LAST_ROWS[sheet],
                "Total",
                ordinal=len(rows),
                guards=[guard("B", LAST_ROWS[sheet], "Total", "total description")],
            )
        )
        return rows, {"groupby_dimension": "sic2007_industry"}
    if sheet == EA_REGION:
        for offset, row_number in enumerate(range(FIRST_ROW, LAST_ROWS[sheet] + 1)):
            code = grid[(sheet, row_number, "A")]
            place = geography(EA_PSEUDO.get(code, code))
            rows.append(
                row(
                    place["geography_id"].lower(),
                    place["geography_name"],
                    row_number,
                    code,
                    ordinal=offset,
                    geography=place,
                    guards=[
                        guard(
                            "B",
                            row_number,
                            grid[(sheet, row_number, "B")],
                            "region description",
                        )
                    ],
                )
            )
        return rows, {"groupby_dimension": "geography"}
    for offset, row_number in enumerate(range(FIRST_ROW, LAST_ROWS[sheet] + 1)):
        band = grid[(sheet, row_number, "A")]
        value = EA_SIZES[band]
        rows.append(
            row(
                value,
                VALUE_LABELS["hmrc_ea_employer_size_band"][value],
                row_number,
                band,
                ordinal=offset,
                filters={"hmrc_ea_employer_size_band": value},
            )
        )
    return rows, {"groupby_dimension": "hmrc_ea_employer_size_band"}


def sheet_guards(grid: dict, sheet: str) -> list[dict]:
    rounding = ROUNDING_ROW[sheet]
    if ROUNDING not in grid[(sheet, rounding, "A")]:
        raise SystemExit(f"{sheet}!A{rounding}: {grid[(sheet, rounding, 'A')]!r}")
    guards = [
        guard("A", 1, grid[(sheet, 1, "A")], "sheet title"),
        guard("A", rounding, grid[(sheet, rounding, "A")], "rounding"),
    ]
    for number, label, quote in QUOTED[sheet]:
        text = grid[(sheet, number, "A")]
        if quote not in text:
            raise SystemExit(f"{sheet}!A{number}: {quote!r} not in {text!r}")
        guards.append(guard("A", number, text, label))
    return guards


def build_ea25(new: dict, old: dict) -> dict[Path, str]:
    revisions, compared = compare_reprints(old, new)
    if tuple(revisions) != REVISIONS:
        raise SystemExit(
            "Reprinted cells differ from REVISIONS:\n"
            + "\n".join(f"  {item!r}" for item in revisions)
        )
    require_quotes(
        new,
        {
            EA_SECTOR: [ROUNDING, "have been apportioned"],
            EA_REGION: [ROUNDING, "have been apportioned", QUOTED[EA_REGION][1][2]],
            EA_SIZE: [ROUNDING, "have been apportioned", QUOTED[EA_SIZE][1][2]],
        },
    )
    held = {opening for opening, _ in EA_YEARS}
    printed = {sheet: sorted(printed_years(new, sheet)) for sheet in SHEETS}
    if any(years != [2023, 2024, 2025] for years in printed.values()):
        raise SystemExit(f"Tax years printed: {printed}")
    new_years = sorted(set(printed[EA_SECTOR]) - held)
    if new_years != [2025]:
        raise SystemExit(f"New tax years: {new_years}")
    overview = {
        new[(EA_OVERVIEW, number, "A")]: new[(EA_OVERVIEW, number, "B")]
        for number in range(4, 16)
    }
    record_sets: list[dict] = []
    marked_total = 0
    for opening in new_years:
        label = year_label(opening)
        for sheet in SHEETS:
            column = printed_years(new, sheet)[opening][COUNT]
            total = new[(sheet, TOTAL_ROWS[sheet], column)]
            if total != overview[label]:
                raise SystemExit(f"{sheet} {label}: total differs from {EA_OVERVIEW}")
            header = new[(sheet, 6, column)]
            period = tax_year(
                opening,
                f"{label} tax year",
                f"Tax year {opening}-{str(opening + 1)[2:]} (6 April to 5 April). "
                + " ".join(
                    f"'{new[(sheet, number, 'A')]}' (A{number})."
                    for number in range(2, 6)
                    if (sheet, number, "A") in new
                    and "apportioned" in new[(sheet, number, "A")]
                ),
            )
            rows, kwargs = ea_rows(new, sheet)
            spec = ea_measure(column, header, label, sheet)
            spec["concept_evidence_url"] = EA25.source_page
            sheet_slug = sheet.split("_", 1)[1].lower()
            sets, marked = split_by_markers(
                f"hmrc.employment_allowance_2025_26.{sheet_slug}."
                f"ty{opening}_{str(opening + 1)[2:]}",
                new,
                sheet,
                rows,
                [spec],
                {"<500"},
                sheet_guards(new, sheet),
                sheet_name=sheet,
                **kwargs,
                **period,
                **EA_COMMON,
            )
            record_sets += sets
            marked_total += marked
    facts = fact_count(record_sets)
    block = artifact_block(
        EA25,
        "Employment Allowance take-up statistics, 2025 to 2026 tax year estimates: "
        "sector, regional and employer size breakdowns",
        "employment_allowance_take_up_2025_26",
        "ods_used_range",
        "ods used-range cell parse",
    )
    block["extracted_at"] = EXTRACTED_AT
    revised = (
        "None of them differs, so this package lists no revised cell."
        if not revisions
        else "Revised cells (not ported): "
        + "; ".join(
            f"{sheet} row {number} ('{text}'), {year} tax year, {before!r} in the "
            f"2024 to 2025 edition, {after!r} in this one"
            for sheet, number, text, year, _, before, after in revisions
        )
        + "."
    )
    markers = (
        "In 2025-26 the 250+ size row prints a count, where the earlier years print "
        "'<500', and no cell of the year carries a marker."
        if not marked_total
        else f"{marked_total} cells print '<500' and carry no fact."
    )
    text = package(
        package_id=PACKAGE_ID,
        label=(
            "HMRC Employment Allowance take-up, 2025 to 2026 tax year estimate: "
            "employers benefitting by sector, region and employer size, 2025-26"
        ),
        header=f"""
            HMRC Employment Allowance take-up statistics: 2025 to 2026 tax year
            estimates (published 30 June 2026), for {ISSUE}. Written by {SCRIPT} from the
            pinned workbook. The number of employers benefitting from the Employment
            Allowance in the 2025-26 tax year, by sector (sheet '{EA_SECTOR}'), by
            region (sheet '{EA_REGION}') and by employer size (sheet '{EA_SIZE}'). One
            record set per sheet. {facts} facts.

            Only the new period: each of the three sheets prints the 2023-24, 2024-25
            and 2025-26 tax years, and this package registers 2025-26 alone. The 2024
            to 2025 edition stays registered, unchanged, as
            hmrc-employment-allowance-take-up-2024-25 (2022-23 to 2024-25), because
            Microcosm's UK firm build pins that edition; the project's reviewer ruled
            that the newest edition supplies only the periods the earlier package does
            not hold, so that no fact is registered twice. The generator compares every
            cell this edition reprints for the years the 2024-25 package holds ({compared}
            cells: the counts and percentage shares of 2023-24 and 2024-25 on the three
            sheets, Total rows and '<500' markers included, and the '{EA_OVERVIEW}'
            totals for 2022-23 to 2024-25) with the 2024 to 2025 workbook. {revised}
            The size sheet's A6 now reads 'Employer size' (it read 'Business size').

            Counts are 'rounded to the nearest 1,000'; the percentage shares the sheets
            print beside them are not ported. Cases without sector, region or size
            information 'have been apportioned' across the known ones (each sheet's
            notes, quoted in the period notes). The sheets' Total rows are equal, and
            equal the {EA_OVERVIEW} sheet's 2025 to 2026 row; they are read once, from
            the sector sheet (the generator checks this). Sector rows A to T carry
            sic2007_section, and HMRC's 'Other' row, sections B, D, E, O and U combined,
            carries hmrc_ea_sector. Region rows carry the GSS code of the region or
            country as geography: HMRC prints W99999999, S99999999 and N99999999 for
            Wales, Scotland and Northern Ireland, read here as W92000004, S92000003 and
            N92000002 (a guard keeps the printed code). Location 'is taken from the BLT
            which contains details of enterprise level addresses' ({EA_REGION} A5).
            Employer size is 'the number of employees being employed by the PAYE scheme
            at the end of the tax year' ({EA_SIZE} A5). {markers}

            Not ported, as in the 2024 to 2025 package: the '{EA_OVERVIEW}' sheet, whose
            2025 to 2026 total is the Total row read here and whose 2014-15 to 2021-22
            totals are outside the firm build's scope, and the
            '4_Constituency_breakdown' sheet (2024-25 and 2025-26 by constituency,
            rounded to the nearest 100).
        """,
        block=block,
        record_sets=record_sets,
    )
    return {PACKAGE_PATH: text}


def manifest() -> str:
    """The wave 1 manifest, with this registration's licence check date."""
    entry = yaml.safe_load(EA25.manifest())
    entry["license_verified_at"] = EXTRACTED_AT
    return dump(entry)


def outputs() -> dict[Path, str]:
    new = ods_grid(EA25)
    old = ods_grid(EA)
    files = {EA25.path.parent / "manifest.yaml": manifest()}
    files.update(build_ea25(new, old))
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare the generated files with the committed ones instead of writing",
    )
    args = parser.parse_args(argv)
    stale = []
    for path, text in outputs().items():
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(path.relative_to(ROOT))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    if stale:
        print("Out of date:", *stale, sep="\n  ")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
