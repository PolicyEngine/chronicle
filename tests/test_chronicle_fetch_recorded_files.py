import hashlib
import json
import os
from unittest.mock import Mock

import pytest
import yaml

from chronicle import artifacts
from chronicle.harness import main


@pytest.fixture
def recorded(tmp_path):
    source = tmp_path / "table.csv"
    source.write_bytes(b"old")
    folder = tmp_path / "package"
    folder.mkdir()
    (folder / source.name).write_bytes(source.read_bytes())
    entry = {
        "filename": source.name,
        "sha256": hashlib.sha256(b"old").hexdigest(),
        "size_bytes": 3,
        "fetched_at": "2023-01-01",
        "storage": {"local": False, "r2": {"key": "original"}},
        "note": "keep this",
    }
    (folder / "manifest.yaml").write_text(yaml.safe_dump({"files": {2023: entry}}))
    return source, folder, entry


def fetch(recorded, year=2023, **kwargs):
    source, folder, _ = recorded
    return artifacts.fetch_source_artifact(
        str(source),
        source_id="test",
        package_id="table",
        year=year,
        output_dir=folder,
        **kwargs,
    )


def snapshot(folder):
    return {path.name: path.read_bytes() for path in folder.iterdir()}


def files(folder):
    return yaml.safe_load((folder / "manifest.yaml").read_text())["files"]


@pytest.mark.parametrize("remote", [False, True])
def test_changed_bytes_stop_before_upload(recorded, monkeypatch, remote):
    source, folder, entry = recorded
    if remote:
        (folder / source.name).unlink()
    before = snapshot(folder)
    source.write_bytes(b"new")
    upload = Mock()
    monkeypatch.setattr(artifacts, "_upload_r2_object", upload)
    report = fetch(recorded, upload_r2=True)
    assert not report.valid
    for detail in (
        "manifest.yaml",
        "2023",
        source.name,
        entry["sha256"],
        hashlib.sha256(b"new").hexdigest(),
        "--new-version",
    ):
        assert detail in report.errors[0]
    upload.assert_not_called()
    assert snapshot(folder) == before


def test_new_year_cannot_overwrite_shared_file(recorded):
    source, folder, _ = recorded
    before = snapshot(folder)
    source.write_bytes(b"new")
    report = fetch(recorded, year=2024)
    assert not report.valid
    assert "2023" in report.errors[0] and "--filename" in report.errors[0]
    assert snapshot(folder) == before


@pytest.mark.parametrize("name", ["manifest-other.yml", "manifest2.yaml"])
def test_label_blocks_even_explicit_replacement(recorded, name):
    source, folder, entry = recorded
    (folder / name).write_text(yaml.safe_dump({"files": {"source_capture": entry}}))
    source.write_bytes(b"new")
    before = snapshot(folder)
    report = fetch(recorded, new_version=True)
    assert not report.valid
    for detail in (name, "source_capture", "--filename"):
        assert detail in report.errors[0]
    assert snapshot(folder) == before
    assert fetch(recorded, new_version=True, filename="other.csv").valid
    assert (folder / source.name).read_bytes() == b"old"
    assert (folder / name).read_bytes() == before[name]


def test_cli_filename_change_requires_new_version(recorded, capsys):
    source, folder, entry = recorded
    before = snapshot(folder)
    args = [
        "fetch-artifact",
        "--url",
        str(source),
        "--source-id",
        "test",
        "--package-id",
        "table",
        "--year",
        "2023",
        "--out-dir",
        str(folder),
        "--filename",
        "other.csv",
    ]
    assert main(args) != 0
    error = json.loads(capsys.readouterr().out)["errors"][0]
    assert "table.csv" in error and "other.csv" in error
    assert snapshot(folder) == before
    source.write_bytes(b"new")
    assert main([*args, "--new-version"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["previous_version"] == {
        key: value for key, value in entry.items() if key != "note"
    }
    current = files(folder)[2023]
    assert current["note"] == entry["note"]
    assert "storage" not in current
    assert (folder / "other.csv").read_bytes() == b"new"


def test_failed_upload_does_not_reuse_old_storage(recorded, monkeypatch):
    source, folder, entry = recorded
    source.write_bytes(b"new")
    result = artifacts.ArtifactCommandResult((), 1, "", "failed")
    monkeypatch.setattr(artifacts, "_upload_r2_object", Mock(return_value=result))
    report = fetch(recorded, new_version=True, upload_r2=True)
    assert report.errors == ("r2_upload_failed",)
    assert report.previous_version["storage"] == entry["storage"]
    assert "storage" not in files(folder)[2023]
    assert files(folder)[2023]["sha256"] == hashlib.sha256(b"new").hexdigest()
    assert (folder / source.name).read_bytes() == b"new"


UNREADABLE = ["files: [", "[1]", "[]", "false", "0", "files: 0", "files: []"]
UNREADABLE += ["files: {2021: x}", "files: {2021: false}", "files: {2021: []}"]


@pytest.mark.parametrize("name", ["manifest.yaml", "manifest-bad.yml"])
@pytest.mark.parametrize("text", UNREADABLE)
def test_unreadable_manifest_stops_fetch(recorded, name, text):
    """What it records isn't known, so nothing may be written over it."""
    _, folder, _ = recorded
    (folder / name).write_text(text)
    before = snapshot(folder)
    for new_version in (False, True):
        report = fetch(recorded, new_version=new_version)
        assert not report.valid and name in report.errors[0]
        assert snapshot(folder) == before


@pytest.mark.parametrize("target", ["gone.yml", "x" * 300])
def test_a_manifest_linked_to_nothing_stops_the_fetch(recorded, target):
    _, folder, _ = recorded
    (folder / "manifest-bad.yml").symlink_to(target)
    report = fetch(recorded)
    assert not report.valid and "manifest-bad.yml" in report.errors[0]
    assert set(files(folder)) == {2023}


def test_interrupted_stream_keeps_recorded_files(recorded, monkeypatch):
    _, folder, _ = recorded
    before = snapshot(folder)

    def interrupted(url):
        yield b"partial"
        raise OSError("interrupted")

    monkeypatch.setattr(artifacts, "_artifact_chunks", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        fetch(recorded)
    assert snapshot(folder) == before


def test_missing_checksum_and_quoted_year(recorded):
    _, folder, entry = recorded
    checksum = entry.pop("sha256")
    (folder / "manifest.yaml").write_text(yaml.safe_dump({"files": {"2023": entry}}))
    assert fetch(recorded).valid
    assert list(files(folder)) == ["2023"]
    assert files(folder)["2023"]["sha256"] == checksum


@pytest.mark.parametrize("upload_code", [None, 0, 1])
def test_same_bytes_keep_metadata(recorded, monkeypatch, upload_code):
    _, folder, entry = recorded
    if upload_code is not None:
        result = artifacts.ArtifactCommandResult((), upload_code, "", "")
        monkeypatch.setattr(artifacts, "_upload_r2_object", Mock(return_value=result))
    report = fetch(recorded, upload_r2=upload_code is not None)
    assert report.valid == (upload_code != 1)
    assert report.previous_version is None
    current = files(folder)[2023]
    assert current["note"] == entry["note"]
    expected = entry["storage"].copy()
    if upload_code == 0:
        expected["r2"] = report.r2_location.to_dict()
    assert current["storage"] == expected


def test_new_bytes_get_only_fresh_storage(recorded, monkeypatch):
    source, folder, entry = recorded
    source.write_bytes(b"new")
    result = artifacts.ArtifactCommandResult((), 0, "", "")
    monkeypatch.setattr(artifacts, "_upload_r2_object", Mock(return_value=result))
    report = fetch(recorded, new_version=True, upload_r2=True)
    assert report.valid
    assert report.previous_version["storage"] == entry["storage"]
    assert files(folder)[2023]["storage"] == {
        "local": False,
        "r2": report.r2_location.to_dict(),
    }


@pytest.mark.parametrize("year,new_version", [(2024, False), (2024, True)])
@pytest.mark.parametrize("name", ["Table.csv", "TABLE.CSV"])
def test_names_in_other_capitals_are_one_file(recorded, name, year, new_version):
    """A Mac would put the new bytes into the recorded file."""
    source, folder, _ = recorded
    before = snapshot(folder)
    for content in (b"new", b"old"):
        source.write_bytes(content)
        report = fetch(recorded, year=year, filename=name, new_version=new_version)
        assert not report.valid
        assert "table.csv" in report.errors[0] and name in report.errors[0]
        assert snapshot(folder) == before


def test_a_file_of_the_same_name_in_a_subfolder_is_another_file(recorded):
    source, folder, entry = recorded
    entry["filename"] = "sub/table.csv"
    (folder / "manifest.yaml").write_text(yaml.safe_dump({"files": {2023: entry}}))
    source.write_bytes(b"new")
    assert fetch(recorded, year=2024).valid
    assert files(folder)[2023] == entry


@pytest.mark.parametrize("new_version", [False, True])
def test_a_manifest_in_capitals_stops_the_fetch(recorded, new_version):
    """A Mac would write the new manifest over it, and every entry would go."""
    source, folder, _ = recorded
    (folder / "manifest.yaml").rename(folder / "Manifest.yaml")
    before = snapshot(folder)
    source.write_bytes(b"new")
    for year in (2023, 2024):
        report = fetch(recorded, year=year, new_version=new_version)
        assert not report.valid
        assert "Rename" in report.errors[0] and "Manifest.yaml" in report.errors[0]
        assert snapshot(folder) == before


def test_accents_in_either_form_are_one_file(recorded):
    source, folder, entry = recorded
    entry["filename"] = "re\u0301gion.csv"
    (folder / "manifest.yaml").write_text(yaml.safe_dump({"files": {2023: entry}}))
    source.write_bytes(b"new")
    before = snapshot(folder)
    assert not fetch(recorded, year=2024, filename="r\u00e9gion.csv").valid
    assert snapshot(folder) == before


@pytest.mark.parametrize("new_version", [False, True])
def test_another_entry_without_a_checksum_keeps_its_file(recorded, new_version):
    source, folder, entry = recorded
    del entry["sha256"]
    (folder / "manifest.yaml").write_text(yaml.safe_dump({"files": {2023: entry}}))
    before = snapshot(folder)
    source.write_bytes(b"new")
    report = fetch(recorded, year=2024, new_version=new_version)
    assert not report.valid and "2023" in report.errors[0]
    assert snapshot(folder) == before
    source.write_bytes(b"old")
    assert fetch(recorded, year=2024).valid


@pytest.mark.parametrize("case", ["renamed", "no checksum"])
def test_storage_goes_when_it_may_describe_another_file(recorded, case):
    _, folder, entry = recorded
    options = {"filename": "other.csv", "new_version": True}
    if case == "no checksum":
        del entry["sha256"]
        (folder / "manifest.yaml").write_text(yaml.safe_dump({"files": {2023: entry}}))
        options = {}
    assert fetch(recorded, **options).valid
    current = files(folder)[2023]
    assert "storage" not in current and current["note"] == entry["note"]


def test_a_recorded_name_is_offered(recorded):
    report = fetch(recorded, filename="other.csv")
    assert "--filename table.csv" in report.errors[0]


@pytest.mark.parametrize(
    "name", ["sub/table.csv", "..", "manifest-2.yaml", "Manifest_B.YML"]
)
def test_a_filename_stays_in_the_folder_and_is_no_manifest(recorded, name):
    _, folder, _ = recorded
    before = snapshot(folder)
    with pytest.raises(ValueError, match="--filename"):
        fetch(recorded, filename=name)
    assert snapshot(folder) == before


def test_a_year_recorded_twice_stops_the_fetch(recorded):
    _, folder, entry = recorded
    entries = {2023: entry, "2023": entry}
    (folder / "manifest.yaml").write_text(yaml.safe_dump({"files": entries}))
    before = snapshot(folder)
    report = fetch(recorded)
    assert not report.valid and "ambiguous entries for 2023" in report.errors[0]
    assert snapshot(folder) == before


def test_a_fetched_file_has_the_usual_mode(recorded):
    _, folder, _ = recorded
    usual = os.umask(0o022)
    try:
        assert fetch(recorded, year=2024, filename="other.csv").valid
    finally:
        os.umask(usual)
    assert (folder / "other.csv").stat().st_mode & 0o777 == 0o644


@pytest.mark.parametrize("step", ["_artifact_chunks", "build_r2_key"])
def test_two_fetches_in_one_folder_keep_both_entries(recorded, monkeypatch, step):
    """The second runs while the first downloads, or before it writes its entry."""
    _, folder, entry = recorded
    original, waiting = getattr(artifacts, step), [True]

    def meanwhile(*args, **kwargs):
        if waiting:
            waiting.clear()
            assert fetch(recorded, year=2025, filename="2025.csv").valid
        return original(*args, **kwargs)

    monkeypatch.setattr(artifacts, step, meanwhile)
    assert fetch(recorded, year=2024, filename="2024.csv").valid
    assert set(files(folder)) == {2023, 2024, 2025}
    assert files(folder)[2023] == entry
    names = {"manifest.yaml", "table.csv", "2024.csv", "2025.csv"}
    assert set(snapshot(folder)) == names


def test_two_manifests_that_differ_in_capitals_are_both_kept(recorded):
    _, folder, _ = recorded
    (folder / "MANIFEST.yaml").write_text("files: {}")
    if (folder / "manifest.yaml").samefile(folder / "MANIFEST.yaml"):
        pytest.skip("this file system ignores capitals")
    before = snapshot(folder)
    report = fetch(recorded)
    assert "MANIFEST.yaml" in report.errors[0] and "remove" in report.errors[0]
    assert snapshot(folder) == before
    (folder / "MANIFEST.yaml").unlink()
    assert fetch(recorded).valid


@pytest.mark.parametrize("text", ["", "files:", "files: {2024: }"])
@pytest.mark.parametrize("name", ["manifest.yaml", "manifest-other.yaml"])
def test_a_manifest_that_records_nothing_stops_no_fetch(recorded, name, text):
    _, folder, _ = recorded
    (folder / name).write_text(text)
    assert fetch(recorded, year=2024).valid
    assert files(folder)[2024]["filename"] == "table.csv"


@pytest.mark.parametrize("name", ["manifest-backup.yaml", "MANIFEST.yml"])
def test_a_folder_named_like_a_manifest_stops_no_fetch(recorded, name):
    _, folder, _ = recorded
    (folder / name).mkdir()
    assert fetch(recorded, year=2024).valid
    assert set(files(folder)) == {2023, 2024}


def test_a_folder_in_the_manifests_place_stops_the_fetch(recorded):
    _, folder, _ = recorded
    (folder / "manifest.yaml").unlink()
    (folder / "manifest.yaml").mkdir()
    (folder / "table.csv").write_bytes(b"kept")
    report = fetch(recorded)
    assert not report.valid and "manifest.yaml" in report.errors[0]
    assert (folder / "table.csv").read_bytes() == b"kept"
