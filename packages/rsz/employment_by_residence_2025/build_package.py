#!/usr/bin/env python3
"""Select the 2025 employed-worker cells of RSZ sheet T6; never aggregate them."""

from __future__ import annotations

import calendar
from collections import defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path
import sys

from openpyxl import load_workbook
import yaml

PACKAGE_DIR = Path(__file__).resolve().parent
ROOT = PACKAGE_DIR.parents[2]
sys.path.insert(0, str(ROOT))
from chronicle.epoch import schema_id  # noqa: E402

PACKAGE_ID = "rsz-employment-by-residence-2025"
DATA = ROOT / "db/data/rsz/employment_by_residence_2025"
SOURCE = ROOT / "db/data/rsz/employment_daily_wage_class_2023_2026"
CSV_NAME = "rsz_employment_by_residence_2025.csv"
WORKBOOK = "rsz-arbeidsmarktanalyse-per-kwartaal-2024-2026.xlsx"
WORKBOOK_SHA256 = "35e43c50ba0f31038d6e46965404b9d828855a77151828795738ff048f646bec"
SHEET = "T6"
QUARTERS = (20251, 20252, 20253, 20254)
ROWS_PER_QUARTER = 1128
HEADERS = [
    "Kwartaal\nTrimestre",
    "NIS arrondissement\nINS arrondissement",
    "Naam arrondissment",
    "Nom de l'arrondissement",
    "Geslacht\nSexe",
    "Leeftijdsklasse\nClasse d'âge",
    "Arbeidsplaatsen\nPostes de travail",
    "Tewerkgestelde werknemers\nTravailleurs occupés",
]
REGIONS = {
    "BE1": "Brussels Capital Region",
    "BE2": "Flemish Region",
    "BE3": "Walloon Region",
}
# Districts by the first digit of their code: the provinces of Antwerp, West
# Flanders, East Flanders and Limburg; Hainaut, Liège, Luxembourg and Namur.
REGION_BY_PROVINCE = dict.fromkeys("1347", "BE2") | dict.fromkeys("5689", "BE3")
# Codes starting with 2 are Brussels and the two halves of old Brabant.
REGION_BY_DISTRICT = {"21000": "BE1", "23000": "BE2", "24000": "BE2", "25000": "BE3"}
DISTRICT, REGION = "rsz.residence_district", "rsz.residence_region"
SEX, AGE = "rsz.sex", "rsz.age_class"
DIMENSIONS = {
    DISTRICT: "District of residence / Woonplaats: arrondissement / Résidence: arrondissement (nis_ + NIS/INS code; districts in force since 1 January 2025)",
    REGION: "Region of residence, from the district code (NUTS1 2024)",
    AGE: "Leeftijdsklasse / Tranche d'âge",
    SEX: "Geslacht / Sexe",
}
# Chronicle reads an all-digit filter value as a number but keeps "00000" as
# text, so bare codes would mix types. The prefix keeps every value text; the
# printed code stays in source_locator. RSZ's code here is a lone backslash.
# Codes that are no Belgian district get a name, never the nis_ prefix, so nobody
# counts them as districts by mistake.
OUTSIDE = {
    "00000": "not_locatable",
    "\\": "neighbouring_countries",
    "00008": "other_european_countries",
    "00009": "outside_europe",
}
FIELDS = ["row_id", "quarter", *DIMENSIONS, "employed_workers", "source_locator"]


class LiteralDumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True


class CompactRow(dict):
    """One YAML line per row."""


LiteralDumper.add_representer(
    CompactRow,
    lambda dumper, value: dumper.represent_mapping(
        "tag:yaml.org,2002:map", value, flow_style=True
    ),
)


def yaml_text(value):
    return yaml.dump(
        value, Dumper=LiteralDumper, sort_keys=False, allow_unicode=True, width=4096
    )


def region_of(district):
    """Return the district's NUTS1 region, or "" for the four non-districts."""
    if district in OUTSIDE:
        return ""
    return REGION_BY_DISTRICT.get(district) or REGION_BY_PROVINCE[district[0]]


def value_id(district):
    return OUTSIDE.get(district) or f"nis_{district}"


def extract():
    """Return the selected rows and each district's 2025Q4 bilingual name."""
    path = SOURCE / WORKBOOK
    if hashlib.sha256(path.read_bytes()).hexdigest() != WORKBOOK_SHA256:
        raise ValueError("RSZ workbook differs from its pinned checksum")
    rows, names = [], {}
    # Formulas stay visible, so a computed cell cannot pass for a typed count.
    book = load_workbook(path, read_only=True, data_only=False)
    try:
        cells = book[SHEET].iter_rows(min_row=2, max_col=len(HEADERS))
        if [c.value for c in next(cells)] != HEADERS:
            raise ValueError("Unexpected T6 header")
        for row in cells:
            quarter = row[0].value
            if quarter not in QUARTERS:
                continue
            code, dutch, french, sex, age = (c.value for c in row[1:6])
            # RSZ types codes and the youngest class as numbers in some quarters.
            district, age = str(code), str(age)
            count = row[7]
            if type(count.value) is not int:
                raise ValueError(f"Not a typed count: {count.coordinate}")
            if quarter == QUARTERS[-1]:
                names[value_id(district)] = f"{dutch} / {french}"
            label = f"{quarter // 10}Q{quarter % 10}"
            native = [SHEET, quarter, district, sex, age]
            rows.append(
                {
                    "row_id": hashlib.sha256(
                        json.dumps(native, ensure_ascii=False).encode()
                    ).hexdigest()[:24],
                    "quarter": label,
                    DISTRICT: value_id(district),
                    REGION: region_of(district),
                    AGE: age,
                    SEX: sex,
                    "employed_workers": count.value,
                    "source_locator": json.dumps(
                        {
                            "workbook": WORKBOOK,
                            "sheet": SHEET,
                            "cell": count.coordinate,
                            "number_format": count.number_format,
                            "printed_dimensions": {
                                c.coordinate: c.value for c in row[:6]
                            },
                        },
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                }
            )
    finally:
        book.close()
    if len(rows) != ROWS_PER_QUARTER * len(QUARTERS):
        raise ValueError(f"Expected 4 x {ROWS_PER_QUARTER} rows, found {len(rows)}")
    if len({r["row_id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate T6 row")
    return rows, names


def csv_bytes(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def constraint(variable, value):
    return {"variable": variable, "operator": "==", "value": value}


def package_spec(rows, names):
    groups = defaultdict(list)
    for line, row in enumerate(rows, 2):
        groups[row["quarter"], row[SEX], row[AGE]].append((line, row))
    records = []
    for (quarter, sex, age), members in groups.items():
        year, q = int(quarter[:4]), int(quarter[-1])
        end = f"{year}-{q * 3:02d}-{calendar.monthrange(year, q * 3)[1]:02d}"
        native = hashlib.sha256(
            json.dumps([quarter, sex, age], ensure_ascii=False).encode()
        ).hexdigest()[:16]
        prefix = f"rsz.t6.{quarter}.{native}"
        shared = {SEX: sex, AGE: age}
        yaml_rows = []
        for ordinal, (line, row) in enumerate(members):
            filters = {DISTRICT: row[DISTRICT]}
            if row[REGION]:
                filters[REGION] = row[REGION]
            yaml_rows.append(
                CompactRow(
                    value_id=row[DISTRICT],
                    label=names[row[DISTRICT]],
                    ordinal=ordinal,
                    row_number=line,
                    expected_row_header_column="A",
                    expected_row_header=row["row_id"],
                    filters=filters,
                    constraints=[constraint(k, v) for k, v in filters.items()],
                )
            )
        records.append(
            {
                "record_set_id": prefix + ".employed_workers",
                "record_set_spec_id": "rsz.t6.residence_district.v1",
                "source_record_id_prefix": prefix,
                "provenance_class": "administrative",
                "assertion": "observation",
                "sheet_name": "employment_by_residence",
                "period_type": "quarter",
                "period": f"{year}-Q{q}",
                "period_coverage": {
                    "start_date": end,
                    "end_date": end,
                    "basis": "calendar",
                    "source_period_label": f"{year}{q}",
                    "notes": "Quarter-end stock, on the last day of the quarter. RSZ-registered employment includes inbound cross-border workers; excludes posted workers and self-employed.",
                },
                "geography_id": "BE",
                "geography_level": "country",
                "geography_name": "Belgium",
                "geography_vintage": "current",
                "entity": "person",
                "entity_role": "employee",
                "domain": "employment",
                "groupby_dimension": DISTRICT,
                "shared_filters": shared,
                "shared_constraints": [constraint(k, v) for k, v in shared.items()],
                "rows": yaml_rows,
                "measures": [
                    {
                        "measure_id": "employed_workers",
                        "label": "Tewerkgestelde werknemers / Travailleurs occupés",
                        "ordinal": 0,
                        "column": "G",
                        "source_column_id": "employed_workers",
                        "expected_column_header_row": 1,
                        "expected_column_header": "employed_workers",
                        "concept": "rsz.employed_workers",
                        "source_concept": "rsz.employed_workers",
                        "concept_relation": "source_label",
                        "concept_authority": "RSZ/ONSS, Directie Statistiek",
                        "concept_evidence_url": "https://www.rsz.be/gemeenschappelijke-variabelen",
                        "concept_evidence_notes": "One published workbook cell; exact workbook, sheet, cell and printed labels in source_locator. A worker with several employers counts once. No aggregation, scaling or alignment.",
                        "unit": "count",
                        "aggregation": "sum",
                        "expected_cell_type": "number",
                    }
                ],
            }
        )
    return {
        "schema_version": schema_id("source_package"),
        "package_id": PACKAGE_ID,
        "label": "RSZ/ONSS employed workers by district of residence, sex and age class, T6 2025Q1–2025Q4",
        "dimension_labels": DIMENSIONS,
        "dimension_value_labels": {
            DISTRICT: names,
            REGION: REGIONS,
            AGE: {row[AGE]: row[AGE] for row in rows},
            SEX: {row[SEX]: row[SEX] for row in rows},
        },
        "artifact": {
            "source_name": "rsz_employment_by_residence",
            "source_table": "RSZ T6 employed workers by district of residence, sex and age",
            "resource_package": "db",
            "resource_directory": "data/rsz/employment_by_residence_2025",
            "manifest": "manifest.yaml",
            "vintage": "rsz_quarterly_updated_2026_08_26",
            "extracted_at": "2026-12-24",
            "extraction_method": "Deterministic workbook cell extract of the four 2025 quarters; printed labels and exact cell locators preserved, region read from the district code. Excel SUBTOTAL rows excluded.",
            "parser": "delimited_text_full_rows",
            "artifact_year": 2025,
            "sheet_name": "employment_by_residence",
        },
        "record_sets": records,
    }


def manifest_spec(data):
    """Describe the CSV; point to the workbook where it already is."""
    source = yaml.safe_load((SOURCE / "manifest.yaml").read_text(encoding="utf-8"))
    workbook = source["files"][WORKBOOK]
    sha = hashlib.sha256(data).hexdigest()
    key = f"raw/belgium/{PACKAGE_ID}/2025/{sha}/{CSV_NAME}"
    return {
        "source_id": "belgium",
        "package_id": PACKAGE_ID,
        "source_name": source["source_name"],
        "publisher": source["publisher"],
        "source_page": source["source_page"],
        "license": source["license"],
        "license_url": source["license_url"],
        "attribution": source["attribution"],
        "files": {
            2025: {
                "filename": CSV_NAME,
                "source_url": workbook["source_url"],
                "sha256": sha,
                "size_bytes": len(data),
                "retrieved_at": workbook["retrieved_at"],
                "storage": {
                    "r2": {
                        "provider": "r2",
                        "bucket": "ledger-raw",
                        "key": key,
                        "uri": "r2://ledger-raw/" + key,
                    }
                },
                "notes": "Cells of sheet T6, 2025Q1 to 2025Q4. Rebuild with packages/rsz/employment_by_residence_2025/build_package.py.",
            }
        },
        "source_capture_reference": {
            "filename": f"../{SOURCE.name}/{WORKBOOK}",
            **{k: workbook[k] for k in ("source_url", "sha256", "size_bytes")},
            "storage": workbook["storage"],
            "notes": "Same captured publisher workbook as the daily-wage-class package, referenced in place; no duplicate bytes or upload.",
            "manifest": f"../{SOURCE.name}/manifest.yaml",
            "manifest_entry": WORKBOOK,
        },
    }


def build():
    """Return the CSV, manifest and source package exactly as committed."""
    rows, names = extract()
    data = csv_bytes(rows)
    return {
        DATA / CSV_NAME: data,
        DATA / "manifest.yaml": yaml_text(manifest_spec(data)).encode("utf-8"),
        PACKAGE_DIR / "source_package.yaml": yaml_text(
            package_spec(rows, names)
        ).encode("utf-8"),
    }


if __name__ == "__main__":
    for output, content in build().items():
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(content)
