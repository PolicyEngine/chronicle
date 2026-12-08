"""Every source folder names its publisher, and only government ones are added.

Chronicle admits only government-produced records (the 2026-10-21 amendment to
docs/adr-chronicle-facts-only.md). docs/source-publishers.yaml classifies the
publisher of each folder under packages/ and db/data/.

The guard checks folder entries and keeps the grandfathered folders as they
are. It has limits that review covers: it trusts the status written for a new
folder, so a non-government folder labelled ``government`` passes; it does not
check the publisher of each package inside a folder; and it lists folders from
the filesystem, so an untracked leftover directory fails it locally.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from chronicle.yaml_io import safe_load


ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = ROOT / "docs" / "source-publishers.yaml"

STATUSES = {"government", "edge_case", "non_government"}
EDGE_CASES = {"central_bank", "regulator", "public_body", "supranational"}
# Folders added before the amendment took effect. Neither set may grow: a new
# non-government source is taken from the government publisher instead, and a
# new folder in an edge-case category waits for a ruling on the open questions
# in the 2026-10-21 amendment.
PREDATING_NON_GOVERNMENT = {"centax", "ici", "isc", "kff", "tpa", "ucl"}
PREDATING_EDGE_CASE = {
    "eurostat",
    "federal_reserve",
    "gambling_commission",
    "jrc",
    "nbb",
    "nithc",
    "ofgem",
    "orr",
    "slc",
}


def _registry() -> dict:
    return safe_load(REGISTRY_PATH.read_text())


def _source_folders(root: Path = ROOT) -> set[str]:
    return {
        path.name
        for parent in (root / "packages", root / "db" / "data")
        for path in parent.iterdir()
        if path.is_dir() and path.name != "__pycache__"
    }


def _folders_with_status(status: str) -> set[str]:
    return {
        folder
        for folder, entry in _registry()["folders"].items()
        if entry["status"] == status
    }


def test_registry_names_exactly_the_source_folders():
    registered = set(_registry()["folders"])
    folders = _source_folders()

    assert sorted(folders - registered) == [], (
        "source folders without an entry in docs/source-publishers.yaml; "
        "add one naming the publisher and its status"
    )
    assert sorted(registered - folders) == [], (
        "docs/source-publishers.yaml entries with no packages/ or db/data/ folder"
    )


def test_source_folders_include_names_with_leading_dots_or_underscores(tmp_path):
    (tmp_path / "packages" / "_publisher").mkdir(parents=True)
    (tmp_path / "db" / "data" / ".publisher").mkdir(parents=True)
    (tmp_path / "packages" / "__pycache__").mkdir()

    assert _source_folders(tmp_path) == {"_publisher", ".publisher"}


def test_every_folder_has_a_publisher_and_a_known_status():
    registry = _registry()
    assert registry["schema_version"] == "chronicle.source_publishers.v1"

    for folder, entry in registry["folders"].items():
        assert entry["publisher"].strip(), folder
        assert entry["status"] in STATUSES, folder
        if entry["status"] == "edge_case":
            assert entry["edge_case"] in EDGE_CASES, folder
        else:
            assert "edge_case" not in entry, folder


def test_no_new_non_government_source_folders():
    non_government = _folders_with_status("non_government")

    assert non_government <= PREDATING_NON_GOVERNMENT, (
        "Chronicle admits only government-produced records; "
        f"new non-government folders: {sorted(non_government - PREDATING_NON_GOVERNMENT)}"
    )


def test_no_new_edge_case_source_folders():
    edge_cases = _folders_with_status("edge_case")

    assert edge_cases <= PREDATING_EDGE_CASE, (
        "a new folder in an edge-case category waits for a ruling on the open "
        "questions in the 2026-10-21 amendment to "
        "docs/adr-chronicle-facts-only.md; "
        f"new edge-case folders: {sorted(edge_cases - PREDATING_EDGE_CASE)}"
    )


def test_grandfathered_folders_keep_their_status():
    # A name stays in a grandfathered set only while its folder exists with that
    # status. When a folder is migrated away, its name leaves the set in the same
    # change, so a later folder cannot reuse the name to pass the guard.
    for status, grandfathered in (
        ("non_government", PREDATING_NON_GOVERNMENT),
        ("edge_case", PREDATING_EDGE_CASE),
    ):
        missing = grandfathered - _folders_with_status(status)
        assert not missing, (
            f"grandfathered {status} folders reclassified or removed: "
            f"{sorted(missing)}; if a folder was migrated away, remove its name "
            "from the set in tests/test_source_publishers.py"
        )


def _duplicate_keys(node: yaml.Node, path: str = "") -> list[str]:
    duplicates = []
    if isinstance(node, yaml.MappingNode):
        seen = set()
        for key_node, value_node in node.value:
            key = key_node.value
            if key in seen:
                duplicates.append(f"{path}/{key}")
            seen.add(key)
            duplicates += _duplicate_keys(value_node, f"{path}/{key}")
    elif isinstance(node, yaml.SequenceNode):
        for index, item in enumerate(node.value):
            duplicates += _duplicate_keys(item, f"{path}[{index}]")
    return duplicates


def test_registry_has_no_duplicate_keys():
    # YAML loaders keep the last of two equal keys, so a second entry for a
    # folder would silently replace the first.
    assert _duplicate_keys(yaml.compose(REGISTRY_PATH.read_text())) == []
