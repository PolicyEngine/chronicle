"""Each Statbel population edition cites its own page on the Belgian data portal.

The portal gives every edition a record of its own. nodeid6953 holds the 2025 file and
nodeid5468 the 2026 one, as the owner read them on data.europa.eu on 24 December 2026.
"""

from pathlib import Path

import pytest
import yaml

from chronicle.source_package import load_source_package

ROOT = Path(__file__).resolve().parents[1]
PAGE_2025 = "https://data.gov.be/en/datasets/nodeid6953"
PAGE_2026 = "https://data.gov.be/en/datasets/nodeid5468"
PACKAGES_2025 = sorted(
    (ROOT / "packages/statbel").glob("population_structure*_2025/source_package.yaml")
)
MANIFESTS_2025 = sorted(
    (ROOT / "db/data/statbel").glob("population_structure*_2025/manifest.yaml")
)


def test_every_2025_folder_is_checked():
    assert len(PACKAGES_2025) >= 3
    assert len(MANIFESTS_2025) >= 3


@pytest.mark.parametrize("path", PACKAGES_2025, ids=lambda path: path.parent.name)
def test_2025_packages_cite_the_2025_page(path):
    text = path.read_text(encoding="utf-8")
    assert PAGE_2025 in text
    assert PAGE_2026 not in text


@pytest.mark.parametrize("path", MANIFESTS_2025, ids=lambda path: path.parent.name)
def test_2025_manifests_cite_the_2025_page(path):
    manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert manifest["source_page"] == PAGE_2025
    assert manifest["license"] == "CC BY 4.0"
    for entry in manifest["files"].values():
        assert PAGE_2026 not in entry.get("source_urls", ())


def test_the_first_2025_extract_keeps_the_address_in_its_keys():
    """source_url is part of the aggregate key, so correcting it would renumber facts."""
    facts = load_source_package("statbel-population-structure-2025").build_facts(2025)
    assert len(facts) == 18
    assert {fact.source.url for fact in facts} == {PAGE_2026}
    assert {fact.measure.concept_evidence_url for fact in facts} == {PAGE_2025}


def test_the_2026_edition_keeps_its_page():
    manifest = yaml.safe_load(
        (
            ROOT / "db/data/statbel/population_structure_nuts1_2026/manifest.yaml"
        ).read_text(encoding="utf-8")
    )
    assert manifest["source_page"] == PAGE_2026
    facts = load_source_package("statbel-population-structure-2026").build_facts(2026)
    assert {fact.measure.concept_evidence_url for fact in facts} == {PAGE_2026}
