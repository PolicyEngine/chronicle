"""Every source folder names its publisher, and only government ones are added.

Chronicle admits only government-produced records (the 2026-10-21 amendment to
docs/adr-chronicle-facts-only.md). docs/source-publishers.yaml classifies the
publisher of each folder under packages/ and db/data/.

The guard checks folder entries and keeps the grandfathered folders as they
are. It has limits that review covers: it trusts the status written for a new
folder, so a non-government folder labelled ``government`` passes; and it does
not check the publisher of each package inside a folder.

It lists folders from Git's index. A new folder counts once a file in it is
staged, a removed folder counts until its removal is staged, and a folder with
only ignored or untracked files does not count. Outside a Git checkout, or where
Git is not installed, it lists the folders on disk.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path, PurePosixPath

import pytest
import yaml

from chronicle.yaml_io import safe_load


ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = ROOT / "docs" / "source-publishers.yaml"
SOURCE_PARENTS = (PurePosixPath("packages"), PurePosixPath("db/data"))

STATUSES = {"government", "edge_case", "non_government"}
EDGE_CASES = {"central_bank", "regulator", "public_body", "supranational"}
# Folders added before the amendment took effect. Neither set may grow: a new
# non-government folder is not admitted, and a new folder in an edge-case
# category waits for a ruling on the open questions in the 2026-10-21
# amendment.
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


def _tracked_paths(root: Path) -> list[PurePosixPath] | None:
    """Paths in Git's index under the source parents.

    None means that ``root`` is not inside a Git checkout or that Git is not
    installed. Any other failure raises.
    """
    try:
        listing = subprocess.run(
            ["git", "-C", root, "ls-files", "-z", "--", *SOURCE_PARENTS],
            env={**os.environ, "LC_ALL": "C"},  # keeps the message below in English
            capture_output=True,
        )
    except FileNotFoundError:
        return None
    if listing.returncode != 0:
        # Git gives the same message for a .git it cannot read as for none.
        no_checkout = b"not a git repository (or any" in listing.stderr
        if no_checkout and not os.path.lexists(root / ".git"):
            return None
        raise RuntimeError(
            f"git ls-files failed in {root}: {os.fsdecode(listing.stderr).strip()}"
        )
    return [
        PurePosixPath(os.fsdecode(path)) for path in listing.stdout.split(b"\0") if path
    ]


def _source_folders(root: Path = ROOT) -> set[str]:
    tracked = _tracked_paths(root)
    if tracked is None:
        folders = {
            path.name
            for parent in SOURCE_PARENTS
            for path in (root / parent).iterdir()
            if path.is_dir()
        }
    else:
        folders = {
            path.relative_to(parent).parts[0]
            for parent in SOURCE_PARENTS
            for path in tracked
            if path.is_relative_to(parent)
            # Git lists a link to a folder as one entry, with nothing inside it.
            and (path.parent != parent or (root / path).is_dir())
        }
    return folders - {"__pycache__"}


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


@pytest.fixture
def isolated_git(monkeypatch, tmp_path):
    """Keep Git in tmp_path away from any other checkout and the user's settings."""
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def _write(root: Path, *names: str) -> None:
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("content\n")


def _git(root: Path, *arguments: str) -> None:
    identity = ("-c", "user.name=Test", "-c", "user.email=test@example.org")
    subprocess.run(["git", "-C", root, *identity, *arguments], check=True)


@pytest.mark.usefixtures("isolated_git")
def test_source_folders_are_the_ones_git_tracks(tmp_path):
    _write(
        tmp_path,
        "packages/__init__.py",
        "packages/__pycache__/module.pyc",
        "packages/committed/2025/source_package.yaml",
        "packages/with space/source_package.yaml",
        "packages/removed/source_package.yaml",
        "db/data/.dotted/manifest.yaml",
        "db/data/société/manifest.yaml",
        "elsewhere/manifest.yaml",
    )
    (tmp_path / "db" / "data" / "linked").symlink_to(tmp_path / "elsewhere")
    (tmp_path / ".gitignore").write_text("*.zip\n")
    _git(tmp_path, "init", "--quiet")
    _git(tmp_path, "add", "--all")
    _git(tmp_path, "commit", "--quiet", "--message", "Add folders")

    _write(tmp_path, "packages/staged/source_package.yaml")
    _git(tmp_path, "add", "packages/staged")
    _write(tmp_path, "packages/untracked/notes.txt", "db/data/ignored/release.zip")
    shutil.rmtree(tmp_path / "packages" / "removed")  # and not staged

    assert _source_folders(tmp_path) == {
        "committed",
        "with space",
        "removed",
        ".dotted",
        "société",
        "linked",
        "staged",
    }


@pytest.mark.usefixtures("isolated_git")
@pytest.mark.parametrize("folder", ["_publisher", "two\nlines"])
def test_tracked_folder_name_is_preserved(tmp_path, folder):
    _git(tmp_path, "init", "--quiet")
    _write(tmp_path, f"packages/{folder}/source_package.yaml")
    _git(tmp_path, "add", "packages")

    assert _source_folders(tmp_path) == {folder}


@pytest.mark.usefixtures("isolated_git")
def test_source_folders_come_from_disk_outside_a_checkout(tmp_path):
    _write(tmp_path, "packages/__init__.py", "packages/one/a.yaml", "db/data/two/b.csv")

    assert _source_folders(tmp_path) == {"one", "two"}


@pytest.mark.usefixtures("isolated_git")
def test_source_folders_come_from_disk_when_git_is_not_installed(tmp_path, monkeypatch):
    _write(tmp_path, "packages/one/a.yaml", "db/data/two/b.csv")
    _git(tmp_path, "init", "--quiet")
    assert _source_folders(tmp_path) == set()

    monkeypatch.setenv("PATH", str(tmp_path / "no-programs"))
    assert _source_folders(tmp_path) == {"one", "two"}


@pytest.mark.usefixtures("isolated_git")
@pytest.mark.parametrize("damaged", ["index", "HEAD"])
def test_an_unexpected_git_error_is_raised(tmp_path, damaged):
    _write(tmp_path, "packages/one/a.yaml", "db/data/two/b.csv")
    _git(tmp_path, "init", "--quiet")
    (tmp_path / ".git" / damaged).write_text("damaged\n")

    with pytest.raises(RuntimeError, match="git ls-files failed"):
        _source_folders(tmp_path)


@pytest.mark.usefixtures("isolated_git")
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
