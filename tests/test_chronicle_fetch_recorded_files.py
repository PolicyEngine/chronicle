import hashlib
import json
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


def test_unreadable_manifest_stops_fetch(recorded):
    source, folder, _ = recorded
    (folder / "manifest-bad.yml").write_text("files: [")
    before = snapshot(folder)
    report = fetch(recorded)
    assert not report.valid and "manifest-bad.yml" in report.errors[0]
    assert snapshot(folder) == before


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
    assert files(folder)[2023]["storage"] == {"r2": report.r2_location.to_dict()}
