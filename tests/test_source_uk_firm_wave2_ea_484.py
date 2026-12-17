"""Source package for PolicyEngine/chronicle#484, UK firm sources wave 2: HMRC's
Employment Allowance take-up, 2025 to 2026 tax year estimate (published 30 June 2026),
downloaded on 17 December 2026.

The 2024 to 2025 edition stays registered as hmrc-employment-allowance-take-up-2024-25,
because Microcosm pins it, so this package holds only the tax year that one does not,
2025-26. The published figures below are written in, so that a re-pin that moves one of
them fails.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
import hashlib
from pathlib import Path
import runpy

import yaml

from chronicle.bundle import UK_BUNDLE_SOURCES, _dimension_label_reports
from chronicle.consumer_contract import (
    build_semantic_fact_key,
    consumer_fact_rows,
    validate_consumer_fact_contract,
)
from chronicle.core import validate_facts
from chronicle.source_package import (
    SOURCE_PACKAGE_ALIASES,
    load_source_package,
    validate_source_package,
)

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "scripts/build_uk_firm_wave2_ea_packages.py"
EA = "hmrc-employment-allowance-take-up-2025-26"
EA_2024_25 = "hmrc-employment-allowance-take-up-2024-25"
DATA = ROOT / "db/data/hmrc/employment_allowance_take_up_2025_26"
FILENAME = "Employment_Allowance_2025-2026.ods"
SHA256 = "dd73d60ec61ae84c06d8690f196e0f83fa919500098719f019f5cd59901dde9f"
CONCEPT = "hmrc.employment_allowance_employers_benefitting"

_CACHE: dict[str, list] = {}


def _facts(package_id: str = EA) -> list:
    if package_id not in _CACHE:
        year = 2025 if package_id == EA else 2024
        _CACHE[package_id] = load_source_package(package_id).build_facts(year)
    return _CACHE[package_id]


def _value(*, geography: str = "K02000001", **filters) -> object:
    (value,) = [
        fact.value
        for fact in _facts()
        if fact.measure.concept == CONCEPT
        and fact.filters == filters
        and fact.geography.id == geography
    ]
    return value


def test_package_validates_and_registers():
    package_dir = ROOT / "packages" / SOURCE_PACKAGE_ALIASES[EA]
    report = validate_source_package(package_dir, year=2025)
    assert report.valid, report.to_dict()
    assert not report.warnings
    assert report.counts["record_set_count"] == 3
    assert EA in UK_BUNDLE_SOURCES
    built = _facts()
    assert len(built) == 34
    assert validate_facts(built).valid
    assert {fact.provenance_class for fact in built} == {"administrative"}
    assert max(Counter(build_semantic_fact_key(fact) for fact in built).values()) == 1
    # consumer_fact_rows refuses facts without the raw R2 link, which publish-raw
    # adds; give in-memory copies a placeholder to check the labels a bundle checks.
    placeholder = "r2://ledger-raw/raw/uk/placeholder"
    rows = consumer_fact_rows(
        [
            replace(fact, source=replace(fact.source, raw_r2_uri=placeholder))
            if not fact.source.raw_r2_uri
            else fact
            for fact in built
        ]
    )
    errors, _ = _dimension_label_reports(EA, rows)
    assert not errors


def test_contract_waits_only_on_the_raw_r2_link():
    """Until a maintainer runs publish-raw, the raw R2 link is the only gap."""
    facts = _facts()
    contract = validate_consumer_fact_contract(facts).to_dict()
    problems = {(error["code"], error.get("field")) for error in contract["errors"]}
    if facts[0].source.raw_r2_uri:
        assert contract["valid"], contract
    else:
        assert problems == {("missing_contract_provenance", "source.raw_r2_uri")}


def test_generator_reproduces_the_committed_files():
    generator = runpy.run_path(str(GENERATOR))
    assert generator["main"](["--check"]) == 0
    # Every cell reprinted for 2022-23 to 2024-25 equals the 2024 to 2025 edition.
    assert generator["REVISIONS"] == ()


def test_manifest_pins_the_committed_bytes():
    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text(encoding="utf-8"))
    assert manifest["license"] == "Open Government Licence v3.0"
    assert manifest["source_id"] == "hmrc"
    assert manifest["package_id"] == EA
    ((year, entry),) = manifest["files"].items()
    assert year == 2025
    assert entry["filename"] == FILENAME
    assert entry["fetched_at"] == "2026-12-17T09:43:12+00:00"
    notes = manifest["provenance_notes"]
    assert notes.startswith("Downloaded from source_url on 17 December 2026")
    assert "No Microcosm fixture pins this edition" in notes
    content = (DATA / FILENAME).read_bytes()
    assert hashlib.sha256(content).hexdigest() == entry["sha256"] == SHA256
    assert len(content) == entry["size_bytes"] == 36_615
    if "storage" in entry:
        assert entry["storage"]["r2"]["uri"].endswith(f"/{SHA256}/{FILENAME}")


def test_only_the_new_tax_year():
    assert {(fact.period.type, fact.period.value) for fact in _facts()} == {
        ("tax_year", 2025)
    }
    assert {fact.period.value for fact in _facts(EA_2024_25)} == {2022, 2023, 2024}


def test_no_semantic_key_shared_with_the_2024_25_edition():
    new = {build_semantic_fact_key(fact) for fact in _facts()}
    old = {build_semantic_fact_key(fact) for fact in _facts(EA_2024_25)}
    assert len(old) == 99
    assert not new & old


def test_facts_per_geography():
    places = Counter(fact.geography.id for fact in _facts())
    assert places.pop("K02000001") == 22
    assert len(places) == 12
    assert set(places.values()) == {1}


def test_employment_allowance_published_values():
    assert _value() == 1_418_000
    assert _value(geography="E12000007") == 258_000
    assert _value(geography="W92000004") == 56_000
    assert _value(sic2007_section="F") == 186_000
    assert _value(hmrc_ea_sector="b_d_e_o_u_other") == 7_000
    assert _value(hmrc_ea_employer_size_band="1_9") == 1_205_000
    # The 250+ band printed '<500' in every earlier year; 2025-26 prints a count.
    assert _value(hmrc_ea_employer_size_band="250_plus") == 4_000
