"""Generate Eurostat household tax, contribution and cash-benefit packages for six EU countries.

Run from the repository root:

    uv run python scripts/build_eurostat_household_benchmark_packages.py --fetch
    uv run python scripts/build_eurostat_household_benchmark_packages.py
    uv run python scripts/build_eurostat_household_benchmark_packages.py --check

``--fetch`` downloads each filtered Eurostat dissemination API cube to its manifest path
(new bytes at the mutable endpoint are a new vintage, so only run it for a new vintage);
the default rebuilds the manifests and source packages from the committed cubes, and
``--check`` fails if a committed file differs from the rebuild.

These packages hold administrative and national-accounts totals for Belgium, France,
Ireland, Lithuania, the Netherlands and Spain, in the categories that EU tax-benefit
microsimulation validation tables (the JRC EUROMOD country reports' Annex 3) compare
against:

* ``gov_10a_taxag`` (general government, S13, million euro, 2022-2025): taxes on
  individual or household income including holding gains (D51A_C1), compulsory
  employers' actual social contributions (D611C), and compulsory actual social
  contributions by employees (D613CE), the self-employed (D613CS) and the non-employed
  (D613CN). Belgium's D51A_C1 stays with ``eurostat-gov-10a-taxag-2025``.
* ESSPROS cash benefits by function (all schemes, million euro, 2022-2024): all cash
  benefits of each function (CASH) and its main periodic cash benefit: family or child
  allowance (``spr_exp_ffa``), old-age pension (``spr_exp_fol``), survivors' pension
  (``spr_exp_fsu``), disability pension (``spr_exp_fdi``), full unemployment benefit
  (``spr_exp_fun``) and income support (``spr_exp_fex``).

Every fact is one published Eurostat cell; nothing is summed or converted. Blank cells
(Eurostat publishes none for the Netherlands' self-employed and non-employed
contributions) are not selected.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import textwrap
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chronicle.sources.cells import SourceArtifactMetadata  # noqa: E402
from chronicle.sources.rows import source_rows_from_json_stat_2  # noqa: E402

PACKAGES = ROOT / "packages"
DATA = ROOT / "db" / "data"
API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
EXTRACTED_AT = "2026-11-29"

GEOS = {
    "BE": "Belgium",
    "ES": "Spain",
    "FR": "France",
    "IE": "Ireland",
    "LT": "Lithuania",
    "NL": "Netherlands",
}

DIMENSION_LABELS = {
    "freq": "Time frequency",
    "geo": "Geopolitical entity (reporting)",
    "na_item": "National accounts indicator (ESA 2010)",
    "sector": "Sector",
    "spdep": "Type of expenditure",
    "spdepm": "Means-testing",
    "spscheme": "Social protection scheme",
    "time": "Time",
    "unit": "Unit of measure",
}
DIMENSION_CONSTRAINT_LABELS = {
    "freq": "Eurostat frequency",
    "unit": "Eurostat source unit",
    "sector": "Eurostat institutional sector",
    "na_item": "Eurostat national accounts item",
    "spscheme": "ESSPROS scheme",
    "spdep": "ESSPROS expenditure type",
    "spdepm": "ESSPROS means-testing",
    "geo": "Eurostat geography",
    "time": "Eurostat time",
}


@dataclass(frozen=True)
class Item:
    code: str
    label: str


@dataclass(frozen=True)
class Dataset:
    dataset_id: str
    package_id: str
    directory: str  # packages/eurostat/<directory>
    data_directory: str  # db/data/eurostat/<data_directory>
    artifact_year: int
    filename: str
    title: str
    item_dimension: str
    items: tuple[Item, ...]
    years: tuple[str, ...]
    fixed: dict[str, str]  # dimension -> code, in request order before the item
    fixed_after: dict[str, str] = field(default_factory=dict)  # after the item
    record_set_stem: str = ""
    record_set_spec: str = ""
    entity: str = ""
    entity_role: str = ""
    domain: str = ""
    measure_id: str = ""
    measure_label: str = ""
    concept: str = ""
    source_concept: str = ""
    concept_notes: str = ""
    excluded: frozenset[tuple[str, str, str]] = frozenset()  # (item, geo, time)

    @property
    def query(self) -> list[tuple[str, str]]:
        params = [("format", "JSON"), ("lang", "en")]
        params += list(self.fixed.items())
        params += [(self.item_dimension, item.code) for item in self.items]
        params += list(self.fixed_after.items())
        params += [("geo", geo) for geo in GEOS]
        params += [("time", year) for year in self.years]
        return params

    @property
    def source_url(self) -> str:
        return f"{API}/{self.dataset_id}?" + "&".join(f"{k}={v}" for k, v in self.query)

    @property
    def page(self) -> str:
        return (
            f"https://ec.europa.eu/eurostat/databrowser/view/{self.dataset_id}/default/table?lang=en"
        )

    @property
    def path(self) -> Path:
        return DATA / "eurostat" / self.data_directory / self.filename


TAXAG = Dataset(
    dataset_id="gov_10a_taxag",
    package_id="eurostat-gov-10a-taxag-2026",
    directory="gov_10a_taxag_2026",
    data_directory="gov_10a_taxag",
    artifact_year=2026,
    filename="gov_10a_taxag_household_2022_2025.json",
    title="Main national accounts tax aggregates",
    item_dimension="na_item",
    items=(
        Item("D51A_C1", "taxes on individual or household income including holding gains"),
        Item("D611C", "compulsory employers' actual social contributions"),
        Item("D613CE", "compulsory employees' actual social contributions"),
        Item("D613CS", "compulsory actual social contributions by the self-employed"),
        Item("D613CN", "compulsory actual social contributions by the non-employed"),
    ),
    years=("2022", "2023", "2024", "2025"),
    fixed={"freq": "A", "unit": "MIO_EUR", "sector": "S13"},
    record_set_stem="eurostat.gov_10a_taxag.cy{year}.household_tax_and_contribution_revenue.{geo}",
    record_set_spec="eurostat.gov_10a_taxag.household_tax_and_contribution_revenue.country.v1",
    entity="government",
    entity_role="general_government",
    domain="taxes_and_social_contributions",
    measure_id="revenue",
    measure_label="Tax or social contribution revenue",
    concept="eurostat.gov_10a_taxag.revenue",
    source_concept="eurostat.gov_10a_taxag.value",
    concept_notes=(
        "Source na_item codes identify the published tax and social contribution "
        "categories received by general government (S13)."
    ),
    excluded=frozenset(("D51A_C1", "BE", year) for year in ("2022", "2023", "2024", "2025")),
)


def esspros(code: str, title: str, periodic: Item) -> Dataset:
    return Dataset(
        dataset_id=f"spr_exp_{code}",
        package_id=f"eurostat-spr-exp-{code}",
        directory=f"spr_exp_{code}",
        data_directory=f"spr_exp_{code}",
        artifact_year=2024,
        filename=f"spr_exp_{code}_cash_2022_2024.json",
        title=title,
        item_dimension="spdep",
        items=(Item("CASH", "cash benefits"), periodic),
        years=("2022", "2023", "2024"),
        fixed={"freq": "A", "spscheme": "TOTAL"},
        fixed_after={"spdepm": "TOTAL", "unit": "MIO_EUR"},
        record_set_stem=f"eurostat.spr_exp_{code}.cy{{year}}.cash_benefit_expenditure.{{geo}}",
        record_set_spec=f"eurostat.spr_exp_{code}.cash_benefit_expenditure.country.v1",
        entity="social_protection_scheme",
        entity_role="social_protection_provider",
        domain="social_protection_expenditure",
        measure_id="expenditure",
        measure_label="Social protection cash benefit expenditure",
        # The function is the dataset, not a cube dimension, so the concept names it.
        concept=f"eurostat.spr_exp_{code}.benefit_expenditure",
        source_concept=f"eurostat.spr_exp_{code}.value",
        concept_notes=(
            f"spr_exp_{code} publishes ESSPROS benefits of one social protection function "
            "by type (spdep), for all schemes (spscheme TOTAL) and both means-tested and "
            "non-means-tested benefits (spdepm TOTAL). ESSPROS counts benefits paid by "
            "public and private social protection schemes."
        ),
    )


DATASETS = (
    TAXAG,
    esspros(
        "ffa",
        "Family/children function",
        Item("CASH_P_FAM_ALL", "family or child allowance"),
    ),
    esspros("fol", "Old age function", Item("CASH_P_OLD_PEN", "old-age pension")),
    esspros("fsu", "Survivors function", Item("CASH_P_SRV_PEN", "survivors' pension")),
    esspros("fdi", "Disability function", Item("CASH_P_DIS_PEN", "disability pension")),
    esspros(
        "fun",
        "Unemployment function",
        Item("CASH_P_UNE_FULL", "full unemployment benefit"),
    ),
    esspros("fex", "Social exclusion n.e.c. function", Item("CASH_P_INC", "income support")),
)


class PackageDumper(yaml.SafeDumper):
    def ignore_aliases(self, data: object) -> bool:
        return True


def dump(payload: dict) -> str:
    return yaml.dump(payload, Dumper=PackageDumper, sort_keys=False, allow_unicode=True, width=100)


def comment(text: str) -> str:
    lines: list[str] = []
    for paragraph in textwrap.dedent(text).strip().split("\n\n"):
        if lines:
            lines.append("")
        lines += textwrap.wrap(" ".join(paragraph.split()), width=88, break_on_hyphens=False)
    return "".join(f"# {line}".rstrip() + "\n" for line in lines)


def column_letter(index: int) -> str:
    return chr(ord("A") + index)


def fetch(dataset: Dataset) -> None:
    # curl uses the system trust store, which some uv-managed Pythons lack.
    content = subprocess.run(
        ["curl", "--fail", "--silent", "--show-error", "--max-time", "120", dataset.source_url],
        check=True,
        capture_output=True,
    ).stdout
    dataset.path.parent.mkdir(parents=True, exist_ok=True)
    dataset.path.write_bytes(content)


def parsed_rows(dataset: Dataset):
    content = dataset.path.read_bytes()
    artifact = SourceArtifactMetadata(
        source_name="eurostat",
        source_table=dataset.title,
        source_file=dataset.filename,
        url=dataset.source_url,
        vintage="",
        sha256=hashlib.sha256(content).hexdigest(),
        size_bytes=len(content),
        extracted_at=EXTRACTED_AT,
        extraction_method="",
    )
    return content, source_rows_from_json_stat_2(
        content, artifact, sheet_name=dataset.dataset_id
    )


def selected(dataset: Dataset, rows) -> list:
    chosen = []
    for row in rows:
        values = row.values
        key = (values[dataset.item_dimension], values["geo"], values["time"])
        if key in dataset.excluded or values.get("value") in (None, ""):
            continue
        chosen.append(row)
    return chosen


def manifest_entry(dataset: Dataset, content: bytes) -> dict:
    digest = hashlib.sha256(content).hexdigest()
    key = f"raw/eurostat/{dataset.package_id}/{dataset.artifact_year}/{digest}/{dataset.filename}"
    geos = ", ".join(GEOS.values())
    return {
        "filename": dataset.filename,
        "source_url": dataset.source_url,
        "source_table": f"Eurostat {dataset.dataset_id} {dataset.title} for {geos}",
        "sha256": digest,
        "size_bytes": len(content),
        "retrieved_at": EXTRACTED_AT,
        "storage": {
            "r2": {
                "provider": "r2",
                "bucket": "ledger-raw",
                "key": key,
                "uri": f"r2://ledger-raw/{key}",
            }
        },
        "source_urls": [dataset.page, dataset.source_url],
        "notes": (
            "Real Eurostat dissemination API bytes for the filtered request in source_url; "
            "hash-pinned and content-addressed. Different bytes at the mutable API endpoint "
            "are a new vintage, never a pin update."
        ),
    }


def manifest_text(dataset: Dataset, content: bytes) -> str:
    path = DATA / "eurostat" / dataset.data_directory / "manifest.yaml"
    if path.exists():
        existing = yaml.safe_load(path.read_text())
    else:
        existing = {
            "source_id": f"eurostat-{dataset.dataset_id.replace('_', '-')}",
            "source_name": f"Eurostat {dataset.dataset_id}",
            "publisher": "Eurostat",
            "source_page": dataset.page,
            "files": {},
        }
    if dataset is TAXAG:
        # Append the new vintage to the hand-written manifest without rewriting it.
        text = path.read_text()
        marker = f"\n  {dataset.artifact_year}:\n"
        if marker in text:
            text = text[: text.index(marker) + 1]
        block = dump({"files": {dataset.artifact_year: manifest_entry(dataset, content)}})
        entry = block.split("\n", 1)[1]
        return text.rstrip("\n") + "\n" + entry
    existing["files"] = {dataset.artifact_year: manifest_entry(dataset, content)}
    return dump(existing)


def record_sets(dataset: Dataset, rows, header: list[str]) -> list[dict]:
    item_column = column_letter(header.index(dataset.item_dimension))
    guard_dimensions = [
        name
        for name in header[: header.index("value")]
        if name not in (dataset.item_dimension, "time")
    ]
    item_labels = {item.code: item.label for item in dataset.items}
    # The parser's cell grid holds the header on row 1 and then only the selected
    # observations, in cube order.
    cell_rows = {id(row): index for index, row in enumerate(rows, start=2)}
    sets: list[dict] = []
    for year in dataset.years:
        for geo, geo_name in GEOS.items():
            members = [
                row for row in rows if row.values["geo"] == geo and row.values["time"] == year
            ]
            if not members:
                continue
            shared_filters = {
                **dataset.fixed,
                **dataset.fixed_after,
                "geo": geo,
                "time": year,
            }
            record_set_id = dataset.record_set_stem.format(year=year, geo=geo.lower())
            package_rows = []
            for ordinal, row in enumerate(members):
                code = row.values[dataset.item_dimension]
                package_rows.append(
                    {
                        "value_id": f"{code.lower()}_{geo.lower()}",
                        "label": f"{geo_name} {item_labels[code]}",
                        "ordinal": ordinal,
                        "row_number": cell_rows[id(row)],
                        "expected_row_header_column": item_column,
                        "expected_row_header": code,
                        "guard_cells": [
                            {
                                "column": column_letter(header.index(name)),
                                "expected_value": shared_filters[name],
                                "label": f"Eurostat {name} dimension",
                            }
                            for name in guard_dimensions
                        ]
                        + [
                            {
                                "column": column_letter(header.index("time")),
                                "expected_value": year,
                                "label": "Eurostat time dimension",
                            }
                        ],
                        "filters": {dataset.item_dimension: code},
                        "constraints": [
                            {
                                "variable": dataset.item_dimension,
                                "operator": "==",
                                "value": code,
                                "label": DIMENSION_CONSTRAINT_LABELS[dataset.item_dimension],
                            }
                        ],
                    }
                )
            sets.append(
                {
                    "record_set_id": record_set_id,
                    "provenance_class": "administrative",
                    "record_set_spec_id": dataset.record_set_spec,
                    "source_record_id_prefix": record_set_id,
                    "sheet_name": dataset.dataset_id,
                    "period_type": "calendar_year",
                    "period": int(year),
                    "geography_id": geo,
                    "geography_level": "country",
                    "geography_name": geo_name,
                    "geography_vintage": "current",
                    "entity": dataset.entity,
                    "entity_role": dataset.entity_role,
                    "domain": dataset.domain,
                    "groupby_dimension": dataset.item_dimension,
                    "shared_filters": shared_filters,
                    "shared_constraints": [
                        {
                            "variable": name,
                            "operator": "==",
                            "value": value,
                            "label": DIMENSION_CONSTRAINT_LABELS[name],
                        }
                        for name, value in shared_filters.items()
                    ],
                    "rows": package_rows,
                    "measures": [
                        {
                            "measure_id": dataset.measure_id,
                            "label": dataset.measure_label,
                            "ordinal": 0,
                            "column": column_letter(header.index("value")),
                            "source_column_id": "value",
                            "expected_column_header_row": 1,
                            "expected_column_header": "value",
                            "concept": dataset.concept,
                            "source_concept": dataset.source_concept,
                            "concept_relation": "source_label",
                            "concept_authority": "eurostat",
                            "concept_evidence_url": dataset.page,
                            "concept_evidence_notes": dataset.concept_notes,
                            "unit": "eur",
                            "aggregation": "sum",
                            "value_scale": 1000000,
                            "expected_cell_type": "number",
                        }
                    ],
                }
            )
    return sets


def package_text(dataset: Dataset, rows) -> str:
    header = list(rows[0].values)
    chosen = selected(dataset, rows)
    dimensions = header[: header.index("value")]
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": dataset.package_id,
        "label": (
            f"Eurostat {dataset.dataset_id} {dataset.title}, "
            f"{dataset.years[0]}-{dataset.years[-1]}, six EU countries"
        ),
        "dimension_labels": {name: DIMENSION_LABELS[name] for name in sorted(dimensions)},
        "artifact": {
            "source_name": "eurostat",
            "source_table": (
                f"Eurostat {dataset.dataset_id} {dataset.title} for "
                + ", ".join(GEOS.values())
            ),
            "resource_package": "db",
            "resource_directory": f"data/eurostat/{dataset.data_directory}",
            "manifest": "manifest.yaml",
            "vintage": f"eurostat_{dataset.dataset_id}_{dataset.artifact_year}",
            "extracted_at": EXTRACTED_AT,
            "extraction_method": (
                "Eurostat dissemination API v1.0 JSON-stat 2.0 full-cube row parse of the "
                "filtered request recorded in the manifest source_url"
            ),
            "parser": "json_stat_2_full_rows",
            "artifact_year": dataset.artifact_year,
            "sheet_name": dataset.dataset_id,
            "selected_rows": [
                {name: row.values[name] for name in dimensions} for row in chosen
            ],
        },
        "record_sets": record_sets(dataset, chosen, header),
    }
    note = """
    Generated by scripts/build_eurostat_household_benchmark_packages.py; edit the script, not
    this file. One fact per published Eurostat cell; blank cells are not selected.
    """
    if dataset.excluded:
        note += (
            "\n\nBelgium's D51A_C1 observations for 2022-2025 stay with "
            "eurostat-gov-10a-taxag-2025, so this vintage selects disjoint coordinates."
        )
    return comment(note) + dump(payload)


def outputs(dataset: Dataset) -> dict[Path, bytes]:
    content, rows = parsed_rows(dataset)
    return {
        DATA / "eurostat" / dataset.data_directory / "manifest.yaml": manifest_text(
            dataset, content
        ).encode(),
        PACKAGES / "eurostat" / dataset.directory / "source_package.yaml": package_text(
            dataset, rows
        ).encode(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        for dataset in DATASETS:
            fetch(dataset)
    stale = []
    for dataset in DATASETS:
        for path, data in outputs(dataset).items():
            if args.check:
                if not path.exists() or path.read_bytes() != data:
                    stale.append(path)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    for path in stale:
        print(f"stale: {path.relative_to(ROOT)}", file=sys.stderr)
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
