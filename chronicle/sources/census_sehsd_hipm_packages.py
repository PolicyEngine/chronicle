"""Generate the national poverty-rate packages for three Census working papers."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re
from typing import Any

from chronicle.epoch import schema_id
from chronicle.sources.cells import (
    SourceArtifactMetadata,
    source_cells_from_pdf_text_numbers,
)
from chronicle.sources.us_poverty_gap_packages import GENERATED_BY, US_GEOGRAPHY
from chronicle.yaml_io import safe_load as safe_load_yaml


@dataclass(frozen=True)
class Paper:
    directory: str
    paper_id: str
    date_line: str
    year: int
    table_page: int
    table_line: int
    table_title: str
    measure_headings: str
    uncertainty_heading: str
    uncertainty_note: str
    survey_source: str
    method_note: str = ""


PAPERS = {
    "census-sehsd-wp2024-05-hipm-2022": Paper(
        "sehsd_wp2024_05_hipm_2022",
        "SEHSD-WP-2024-05",
        "March 2024",
        2022,
        14,
        4,
        "Appendix Table 1: Poverty Rates by Measures, 2014-2022",
        "HIPM SPM Official+",
        "se",
        "Standard errors (se) in parentheses; generated using survey replicate weights.",
        "Source: U.S. Census Bureau, Current Population Survey, 2015 to 2023 Annual Social and Economic",
    ),
    "census-sehsd-wp-2024-24-hipm-2023": Paper(
        "sehsd_wp_2024_24_hipm_2023",
        "SEHSD-WP-2024-24",
        "September 10, 2024 (revised November 1, 2024)",
        2023,
        15,
        3,
        "Appendix Table 3: Poverty Rates by Measure, 2014-2023",
        "HIPM SPM Official+",
        "MOE",
        "In percent. Margins of error (MOE) in parentheses; generated using survey replicate weights.",
        "Source: U.S. Census Bureau, Current Population Survey, 2015 - 2024 Annual Social and Economic",
        method_note=(
            "This paper revises the HIPM method as shown in Appendix Table 2 "
            "(Methodological Update Using 2022 Data). It reports a 2022 HIPM rate "
            "of 14.3 percent. SEHSD-WP-2024-05 reports 14.0 percent using the earlier method."
        ),
    ),
    "census-sehsd-wp2025-14-hipm-2024": Paper(
        "sehsd_wp2025_14_hipm_2024",
        "SEHSD-WP-2025-14",
        "September 9, 2025",
        2024,
        14,
        4,
        "Appendix Table 1: Poverty Rates by Measure, 2014-2024",
        "HIPM SPM Official+",
        "MOE",
        "In percent. Margins of error (MOE) in parentheses; generated using survey replicate weights.",
        "Source: U.S. Census Bureau, Current Population Survey, 2015 - 2025 Annual Social and Economic",
    ),
}
HIPM_PACKAGE_PATHS = {
    package_id: Path("packages/census") / paper.directory / "source_package.yaml"
    for package_id, paper in PAPERS.items()
}

SHEET = "document_numbers"
COLUMN_DIMENSION = "census.sehsd_hipm.table_column"
MEASURE_DIMENSION = "census.sehsd_hipm.poverty_measure"
METHODOLOGY_DIMENSION = "census.sehsd_hipm.methodology_note"
DIMENSION_LABELS = {
    COLUMN_DIMENSION: "Poverty rate table column",
    MEASURE_DIMENSION: "Poverty measure",
    METHODOLOGY_DIMENSION: "Poverty methodology footnote",
    "statistic": "Statistic",
}
MEASURE_LABELS = {
    "hipm": "Health Inclusive Poverty Measure",
    "spm": "Supplemental Poverty Measure",
    "official_plus": "Official+",
}
RATE_LABELS = {
    "hipm": "HIPM poverty rate",
    "spm": "SPM poverty rate",
    "official_plus": "Official+ poverty rate",
}
OFFICIAL_PLUS_NOTE = (
    "Note: Official poverty+ estimates include unrelated individuals under age 15 "
    "in poverty universe."
)
FOOTNOTES = {
    "20171": (
        2017,
        "revised_cps_asec_processing",
        "Revised CPS ASEC processing system",
        "12017 reflects implementation of revised CPS ASEC processing system.",
    ),
    "20192": (
        2019,
        "revised_spm_methodology",
        "Revised SPM methodology",
        "22019 reflects implementation of revised SPM methodology.",
    ),
}
WP2024_05_SPM_FOOTNOTE_NOTE = (
    "SEHSD-WP-2024-05 prints footnote 2 on the 2019 row with an SPM rate of "
    "11.7 percent. SEHSD-WP-2024-24 and SEHSD-WP-2025-14 print it on the "
    "11.8 percent row. A publisher footnote-placement discrepancy is inferred "
    "from the printed tables."
)
# The year label can have a fused footnote digit. The parenthesized fields
# are uncertainty columns, interleaved with the three rates at paper precision.
DATA_LINE = re.compile(r"([0-9]{4,5})" + r" ([0-9]+\.[0-9]) \(([0-9]+\.[0-9])\)" * 3)


@dataclass(frozen=True)
class PdfNumber:
    row: int
    page: int
    line: int
    text: str
    token: str
    context: str


def _number_lines(
    content: bytes, metadata: SourceArtifactMetadata
) -> dict[tuple[int, int], list[PdfNumber]]:
    rows: dict[int, dict[int, Any]] = {}
    for cell in source_cells_from_pdf_text_numbers(content, metadata):
        if cell.row_number != 1:
            rows.setdefault(cell.row_number, {})[cell.column_number] = cell.raw_value
    lines: dict[tuple[int, int], list[PdfNumber]] = {}
    for row, columns in rows.items():
        number = PdfNumber(
            row, columns[1], columns[2], columns[3], columns[4], columns[6]
        )
        lines.setdefault((number.page, number.line), []).append(number)
    return lines


def _guard(
    column: str, expected_value: str | int, label: str, *, row: int | None = None
) -> dict[str, str | int]:
    guard = {"column": column, "expected_value": expected_value, "label": label}
    if row is not None:
        guard["row"] = row
    return guard


def _guard_text(number: PdfNumber, label: str) -> dict[str, str | int]:
    return _guard("C", number.text, label, row=number.row)


def _constraints(filters: dict[str, str]) -> list[dict[str, str]]:
    return [
        {
            "variable": dimension,
            "operator": "==",
            "value": value,
            "label": DIMENSION_LABELS[dimension],
        }
        for dimension, value in filters.items()
    ]


def _data_labels(year: int) -> list[str]:
    labels = [str(period) for period in range(2014, year + 1)]
    # The first paper prints its marked rows before the unmarked counterparts.
    for raw_label, (period, *_note) in FOOTNOTES.items():
        index = labels.index(str(period))
        if year != 2022:
            index += 1
        labels.insert(index, raw_label)
    return labels


def _table_data(
    paper: Paper, lines: dict[tuple[int, int], list[PdfNumber]]
) -> tuple[list[list[PdfNumber]], list[dict[str, str | int]]]:
    def require_text(page: int, line: int, expected: str) -> PdfNumber:
        matches = lines.get((page, line), [])
        if not matches or matches[0].text != expected:
            raise ValueError(
                f"{paper.paper_id} PDF page {page}, line {line}: expected {expected!r}"
            )
        return matches[0]

    page = paper.table_page
    title = require_text(page, paper.table_line, paper.table_title)
    date = require_text(1, 6, paper.date_line)
    cover_id = require_text(1, 7, paper.paper_id)
    rows = []
    for line, label in enumerate(_data_labels(paper.year), start=paper.table_line + 3):
        numbers = lines.get((page, line), [])
        match = DATA_LINE.fullmatch(numbers[0].text) if numbers else None
        if (
            match is None
            or match[1] != label
            or match.groups() != tuple(n.token for n in numbers)
        ):
            raise ValueError(
                f"{paper.paper_id} PDF page {page}, line {line}: unexpected rate row for {label}"
            )
        rows.append(numbers)

    # The two header lines and the uncertainty note have no standalone numeric
    # cells. The parser's five-line context retains their full normalized text.
    units = " ".join([f"Percent {paper.uncertainty_heading}"] * 3)
    # pypdf versions differ in spacing before the plus sign.
    headings_context = title.context.replace("Official +", "Official+")
    if not headings_context.endswith(f"{title.text} {paper.measure_headings} {units}"):
        raise ValueError(f"{paper.paper_id}: unexpected rate table headings or units")
    last = rows[-1][0]
    footnote1 = require_text(page, last.line + 2, FOOTNOTES["20171"][3])
    footnote2 = require_text(page, last.line + 3, FOOTNOTES["20192"][3])
    official_note = require_text(page, last.line + 4, OFFICIAL_PLUS_NOTE)
    survey_source = require_text(page, last.line + 5, paper.survey_source)
    if not last.context.endswith(
        f"{last.text} {paper.uncertainty_note} {footnote1.text}"
    ):
        raise ValueError(f"{paper.paper_id}: unexpected rate table uncertainty note")

    return rows, [
        _guard_text(date, "working paper publication and revision date"),
        _guard_text(cover_id, "Census working paper number"),
        _guard_text(title, "appendix table title and reference-year range"),
        _guard(
            "F",
            title.context,
            "HIPM, SPM and Official+ headings and units",
            row=title.row,
        ),
        _guard(
            "F", last.context, "survey replicate-weight uncertainty note", row=last.row
        ),
        _guard_text(footnote1, "2017 CPS ASEC processing footnote"),
        _guard_text(footnote2, "2019 SPM methodology footnote"),
        _guard_text(official_note, "Official+ poverty universe definition"),
        _guard_text(survey_source, "CPS ASEC source and survey years"),
    ]


def build_census_sehsd_hipm_package(root: Path, *, package_id: str) -> dict[str, Any]:
    """Read the stored paper and emit selectors for all six cells per rate row."""
    paper = PAPERS[package_id]
    resource_dir = f"data/census/{paper.directory}"
    data_dir = root / "db" / resource_dir
    with (data_dir / "manifest.yaml").open(encoding="utf-8") as file:
        manifest = safe_load_yaml(file)
    entry = manifest["files"][paper.year]
    content = (data_dir / entry["filename"]).read_bytes()
    if (
        len(content) != entry["size_bytes"]
        or sha256(content).hexdigest() != entry["sha256"]
    ):
        raise ValueError(f"{paper.paper_id}: PDF does not match its manifest")
    if manifest["table"] != paper.table_title or not manifest["vintage"].startswith(
        paper.paper_id
    ):
        raise ValueError(
            f"{paper.paper_id}: manifest table or vintage does not match the paper"
        )
    vintage = manifest["vintage"]
    extraction_method = f"pypdf text-line number extraction from {entry['filename']}"
    metadata = SourceArtifactMetadata(
        source_name=manifest["source_id"],
        source_table=paper.table_title,
        source_file=entry["filename"],
        url=entry["source_url"],
        vintage=vintage,
        sha256=entry["sha256"],
        size_bytes=entry["size_bytes"],
        extracted_at=entry["fetched_at"][:10],
        extraction_method=extraction_method,
    )
    table_rows, table_guards = _table_data(paper, _number_lines(content, metadata))

    uncertainty = (
        "standard_error" if paper.uncertainty_heading == "se" else "margin_of_error"
    )
    uncertainty_label = uncertainty.replace("_", " ")
    columns = [
        (f"{measure}_{suffix}", label, measure, statistic)
        for measure, rate_label in RATE_LABELS.items()
        for suffix, label, statistic in (
            ("rate", rate_label, "estimate"),
            (uncertainty, f"{rate_label} {uncertainty_label}", uncertainty),
        )
    ]
    paper_token = paper.paper_id.removeprefix("SEHSD-WP-").replace("-", "_")
    record_set_prefix = f"census_sehsd.wp{paper_token}.poverty_rates"
    concept = "census_sehsd.poverty_rate"
    uncertainty_plural = (
        "standard errors" if uncertainty == "standard_error" else "margins of error"
    )
    notes = (
        f"{vintage}, {paper.table_title}. These are U.S. Census Bureau working paper "
        "research estimates from the Current Population Survey Annual Social and Economic "
        "Supplement (CPS ASEC). The Bureau publishes its official poverty statistics "
        "separately. Official+ includes unrelated individuals under age 15 in the poverty "
        f"universe. The parenthesized {uncertainty_plural} use survey replicate weights."
    )
    if paper.method_note:
        notes += f" {paper.method_note}"
    rate_measure = {
        "measure_id": "poverty_rate",
        "label": "Poverty rate",
        "ordinal": 0,
        "column": "E",
        "source_column_id": "numeric_value",
        "expected_column_header_row": 1,
        "expected_column_header": "numeric_value",
        "concept": concept,
        "source_concept": concept,
        "concept_relation": "source_label",
        "concept_authority": "census",
        "concept_evidence_url": metadata.url,
        "concept_evidence_notes": notes,
        "unit": "percent",
        "aggregation": "rate",
        "expected_cell_type": "number",
    }
    uncertainty_concept = f"{concept}_{uncertainty}"
    measures = {
        "estimate": rate_measure,
        uncertainty: {
            **rate_measure,
            "measure_id": f"poverty_rate_{uncertainty}",
            "label": f"Poverty rate {uncertainty_label}",
            "concept": uncertainty_concept,
            "source_concept": uncertainty_concept,
            "concept_evidence_notes": (
                f"{notes} The publisher's {uncertainty_plural} must not be added across rows."
            ),
        },
    }
    record_sets = []
    for year_number, *numbers in table_rows:
        year_label = year_number.token
        period_notes = notes
        shared_filters = {}
        if year_label in FOOTNOTES:
            period, methodology, label, _footnote = FOOTNOTES[year_label]
            shared_filters[METHODOLOGY_DIMENSION] = methodology
            period_notes += f" The footnote on {label} marks the {year_label} row."
        else:
            period = int(year_label)
        if paper.paper_id == "SEHSD-WP-2024-05" and period == 2019:
            period_notes += f" {WP2024_05_SPM_FOOTNOTE_NOTE}"
        rows_by_statistic: dict[str, list[dict[str, Any]]] = {
            statistic: [] for statistic in measures
        }
        for ordinal, (
            number,
            (value_id, label, poverty_measure, statistic),
        ) in enumerate(zip(numbers, columns, strict=True)):
            filters = {MEASURE_DIMENSION: poverty_measure, "statistic": statistic}
            rows_by_statistic[statistic].append(
                {
                    "value_id": value_id,
                    "label": label,
                    "ordinal": ordinal,
                    "row_number": number.row,
                    "source_row_id": year_label,
                    "source_column_id": value_id,
                    "expected_row_header_column": "C",
                    "expected_row_header": number.text,
                    "guard_cells": [
                        _guard("A", number.page, "PDF page number"),
                        _guard("B", number.line, "PDF extracted line number"),
                        _guard("D", number.token, "printed number text"),
                        *table_guards,
                    ],
                    "table_record_kind": "total",
                    "filters": filters,
                    "constraints": _constraints(filters),
                }
            )
        for statistic, rows in rows_by_statistic.items():
            suffix = "" if statistic == "estimate" else f"_{statistic}"
            record_set_id = f"{record_set_prefix}.y{year_label}{suffix}"
            record_sets.append(
                {
                    "record_set_id": record_set_id,
                    "record_set_spec_id": f"{record_set_prefix}{suffix}.v1",
                    "source_record_id_prefix": record_set_id,
                    "sheet_name": SHEET,
                    "period_type": "calendar_year",
                    "period": period,
                    "period_coverage": {
                        "start_date": f"{period}-01-01",
                        "end_date": f"{period}-12-31",
                        "basis": "survey_reference",
                        "source_period_label": year_label,
                        "notes": period_notes,
                    },
                    **US_GEOGRAPHY,
                    "entity": "person",
                    "entity_role": "poverty_universe",
                    "domain": "poverty",
                    "provenance_class": "survey_aggregate",
                    "survey_instrument": "Current Population Survey Annual Social and Economic Supplement",
                    "assertion": "observation",
                    "groupby_dimension": COLUMN_DIMENSION,
                    "shared_filters": shared_filters,
                    "shared_constraints": _constraints(shared_filters),
                    "rows": rows,
                    "measures": [measures[statistic]],
                }
            )

    return {
        "schema_version": schema_id("source_package"),
        "package_id": package_id,
        "label": f"Census {paper.paper_id} national poverty rates, 2014–{paper.year}",
        "fixture": False,
        "generated_by": GENERATED_BY,
        "dimension_labels": DIMENSION_LABELS,
        "dimension_value_labels": {
            COLUMN_DIMENSION: {
                value_id: label for value_id, label, *_filters in columns
            },
            MEASURE_DIMENSION: MEASURE_LABELS,
            METHODOLOGY_DIMENSION: {
                methodology: label for _, methodology, label, _ in FOOTNOTES.values()
            },
            "statistic": {
                "estimate": "Estimate",
                uncertainty: uncertainty_label.capitalize(),
            },
        },
        "artifact": {
            "source_name": metadata.source_name,
            "source_table": metadata.source_table,
            "resource_package": "db",
            "resource_directory": resource_dir,
            "manifest": "manifest.yaml",
            "vintage": vintage,
            "extracted_at": metadata.extracted_at,
            "extraction_method": extraction_method,
            "parser": "pdf_text_numbers",
            "artifact_year": paper.year,
            "sheet_name": SHEET,
        },
        "record_sets": record_sets,
    }
