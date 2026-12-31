"""Exercise receipt's released commit-addressed gate through the Chronicle shim.

The shim supplies a full candidate OID, freezes the caller's git environment,
and prints the OIDs returned by the package. The installed wheel reads the
named commit's objects, so HEAD, the index and workspace may disagree without
changing its verdict. These subprocess tests cover all three workflow paths,
committed refusals, environment/configuration boundaries and scratch cleanup.

The former exact-checkout tests are removed where their subject was a private
worktree, its index, byte comparison or registration: the 0.6 shim creates none.
Cases for committed unsafe entries and caller configuration remain because the
package now enforces those refusals itself.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
from importlib import metadata

import pytest


ROOT = pathlib.Path(__file__).resolve().parents[1]
SHIM_SCRIPTS = ROOT / "scripts"
SHIM = SHIM_SCRIPTS / "check_thesis_facts_append.py"

RELEASE_FILE_SUFFIXES = (
    ".json",
    ".producer.sig",
    ".freetsa.tsr",
    ".digicert.tsr",
)
LEDGER_RELATIVE = "ledger/official_observations.jsonl"

REFUSED = "thesis-facts append check refused: "
FAILED = "thesis-facts append check failed: "

CANDIDATE_LINE = re.compile(
    r"(?m)^candidate commit (?P<commit>[0-9a-f]{40,64}) "
    r"tree (?P<tree>[0-9a-f]{40,64})"
    r"(?: base commit (?P<base>[0-9a-f]{40,64}) tree (?P<base_tree>[0-9a-f]{40,64}))?$"
)


def _subject_line(clone: pathlib.Path, candidate: str, base: str | None) -> str:
    """The shim's second line: the candidate pair, and the base pair when given."""

    line = f"candidate commit {candidate} tree {_git(clone, 'rev-parse', candidate + '^{tree}')}"
    if base is not None:
        line += f" base commit {base} tree {_git(clone, 'rev-parse', base + '^{tree}')}"
    return line


# A commit id of the right shape that no repository holds.
ABSENT_OBJECT_ID = "0" * 40


@pytest.fixture(scope="module", autouse=True)
def _released_receipt_wheel():
    """Every subprocess uses the released installed distribution, not a checkout."""

    import receipt.append_gate

    distribution = metadata.distribution("receipt")
    assert distribution.version == "0.7.0"
    assert distribution.read_text("WHEEL") is not None
    direct_url = distribution.read_text("direct_url.json")
    if direct_url is not None:
        source = json.loads(direct_url)
        assert "archive_info" in source
        assert source["url"].endswith("receipt-0.7.0-py3-none-any.whl")
    installed = pathlib.Path(distribution.locate_file("")).resolve()
    assert (
        pathlib.Path(receipt.append_gate.__file__).resolve().is_relative_to(installed)
    )


def _release_manifests() -> list[pathlib.Path]:
    return sorted((ROOT / "releases" / "manifests").glob("[0-9]" * 4 + "-*.json"))


_HEAD_RELEASE = json.loads(_release_manifests()[-1].read_text(encoding="utf-8"))
NEW_RELEASE_STEM = _release_manifests()[-1].stem
RELEASE_INDEX = int(_HEAD_RELEASE["releaseIndex"])
CANDIDATE_LINE_COUNT = int(_HEAD_RELEASE["state"]["lineCount"])
BASE_LINE_COUNT = int(_HEAD_RELEASE["append"]["previousLineCount"])
APPENDED_ROW_COUNT = int(_HEAD_RELEASE["append"]["appendedRowCount"])
PREFIX_LINE_COUNT = int(
    json.loads((ROOT / "ledger" / "immutable_prefix.json").read_text(encoding="utf-8"))[
        "prefixLineCount"
    ]
)
APPEND_GATE_OK = (
    f"thesis-facts append check OK: {CANDIDATE_LINE_COUNT} rows, "
    f"immutable prefix {PREFIX_LINE_COUNT}, "
    f"+{APPENDED_ROW_COUNT} appended vs base, release {RELEASE_INDEX}"
)


def _git(root: pathlib.Path, *arguments: str) -> str:
    """Run git in a fixture repository, ignoring the machine's own settings."""

    # Every GIT_-prefixed name goes, as in the shim: GIT_CONFIG_COUNT and its
    # numbered channels outrank every file, and GIT_DIR or GIT_WORK_TREE would
    # point the fixture at another repository (peer review, round 2).
    environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    environment.update(
        {
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
        }
    )
    completed = subprocess.run(
        ["git", *arguments],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip()


def _copy_custody_tree(destination: pathlib.Path) -> pathlib.Path:
    root = destination / "root"
    shutil.copytree(ROOT / "ledger", root / "ledger")
    shutil.copytree(ROOT / "releases", root / "releases")
    return root


def _initialize(root: pathlib.Path) -> None:
    _git(root, "init", "--quiet")
    _git(root, "config", "user.email", "shim-isolation@example.invalid")
    _git(root, "config", "user.name", "Shim Isolation")


def _commit(root: pathlib.Path, message: str, index_mutation=None) -> str:
    """Commit the working tree, and any entry only the index can carry.

    ``index_mutation`` runs between the add and the commit, because an entry
    with no file behind it -- a gitlink, say -- would be staged for deletion by
    the add if it were written first.
    """

    _git(root, "add", "-A")
    if index_mutation is not None:
        index_mutation(root)
    _git(root, "commit", "--quiet", "--allow-empty", "-m", message)
    return _git(root, "rev-parse", "HEAD")


def _release_file(root: pathlib.Path, suffix: str) -> pathlib.Path:
    return root / "releases" / "manifests" / f"{NEW_RELEASE_STEM}{suffix}"


def _replay_latest_release(
    destination: pathlib.Path,
    *,
    prepare=None,
    mutate=None,
    mutate_index=None,
) -> tuple[pathlib.Path, str, str]:
    """Build the prior release as base and the witnessed append as candidate.

    ``prepare`` runs before the base commit, so whatever it writes is in both
    commits and is therefore not part of the diff the gate judges. ``mutate``
    runs after the release files are restored and before the candidate commit,
    so whatever it writes is part of the candidate and of nothing else.
    ``mutate_index`` does the same for an entry that exists only in the index.
    """

    root = _copy_custody_tree(destination)
    ledger = root / LEDGER_RELATIVE
    full_ledger = ledger.read_bytes()
    rows = full_ledger.splitlines(keepends=True)
    assert len(rows) == CANDIDATE_LINE_COUNT
    ledger.write_bytes(b"".join(rows[:BASE_LINE_COUNT]))
    for suffix in RELEASE_FILE_SUFFIXES:
        _release_file(root, suffix).unlink()

    _initialize(root)
    if prepare is not None:
        prepare(root)
    base = _commit(root, "release base")

    ledger.write_bytes(full_ledger)
    for suffix in RELEASE_FILE_SUFFIXES:
        shutil.copyfile(_release_file(ROOT, suffix), _release_file(root, suffix))
    if mutate is not None:
        mutate(root)
    return root, base, _commit(root, "witnessed append", mutate_index)


def _replay_current_state(destination: pathlib.Path) -> tuple[pathlib.Path, str]:
    """Commit the repository's present custody tree as the base to diff against.

    Used by the cases that ask what the gate says about a change made on top of
    the state as it stands, rather than about the last witnessed release.
    """

    root = _copy_custody_tree(destination)
    _initialize(root)
    return root, _commit(root, "current state")


DRIVER = """\
import subprocess
import sys

sys.path.insert(0, {scripts!r})

import check_thesis_facts_append as shim  # noqa: E402

{injection}

raise SystemExit(shim.main())
"""


def _run_shim(
    clone: pathlib.Path,
    *,
    commit: str,
    base_ref: str | None = None,
    temporary_root: pathlib.Path,
    injection: str | None = None,
    workspace: pathlib.Path | None = None,
    environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the shim over ``clone`` with its scratch directories under our eye.

    ``temporary_root`` becomes the child's ``TMPDIR``, so the private directory
    the shim creates lands somewhere a test can look at afterwards and assert
    that nothing was left behind.
    """

    temporary_root.mkdir(parents=True, exist_ok=True)
    if injection is None:
        script = SHIM
    else:
        assert workspace is not None
        workspace.mkdir(parents=True, exist_ok=True)
        script = workspace / "driver.py"
        script.write_text(
            DRIVER.format(scripts=str(SHIM_SCRIPTS), injection=injection),
            encoding="utf-8",
        )

    child = os.environ.copy() if environment is None else dict(environment)
    child["TMPDIR"] = str(temporary_root)
    command = [
        sys.executable,
        str(script),
        "--root",
        str(clone),
        "--commit",
        commit,
    ]
    if base_ref is not None:
        command.extend(["--base-ref", base_ref])
    return subprocess.run(
        command,
        cwd=clone,
        env=child,
        capture_output=True,
        text=True,
        check=False,
    )


def _assert_nothing_left_behind(
    clone: pathlib.Path, temporary_root: pathlib.Path
) -> None:
    """No scratch directory survives, and no registration names one."""

    leftovers = sorted(temporary_root.iterdir())
    assert leftovers == [], leftovers
    listing = _git(clone, "worktree", "list", "--porcelain")
    assert "thesis-facts-gate-" not in listing, listing


def test_checkout_line_endings_do_not_change_the_committed_verdict(tmp_path):
    """Raw committed blobs stay authoritative when eol rewrites the workspace."""

    def _convert_the_ledger_to_crlf(root: pathlib.Path) -> None:
        (root / ".gitattributes").write_text(
            f"{LEDGER_RELATIVE} text eol=crlf\n", encoding="utf-8"
        )

    clone, base, candidate = _replay_latest_release(
        tmp_path, prepare=_convert_the_ledger_to_crlf
    )
    tree = _git(clone, "rev-parse", f"{candidate}^{{tree}}")
    ledger = clone / LEDGER_RELATIVE
    ledger.write_bytes(ledger.read_bytes().replace(b"\n", b"\r\n"))
    assert _git(clone, "hash-object", "--no-filters", LEDGER_RELATIVE) != _git(
        clone, "rev-parse", f"{candidate}:{LEDGER_RELATIVE}"
    )

    completed = _run_shim(
        clone,
        commit=candidate,
        base_ref=base,
        temporary_root=tmp_path / "tmp",
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == (
        f"{APPEND_GATE_OK}\n{_subject_line(clone, candidate, base)}\n"
    )
    assert tree in completed.stdout
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


def _commit_a_symlink_under_releases(root: pathlib.Path) -> None:
    link = root / "releases" / "manifests" / "0000-shortcut.json"
    link.symlink_to(pathlib.Path("..") / ".." / "ledger" / "immutable_prefix.json")


def _stage_a_gitlink_under_releases(root: pathlib.Path) -> None:
    """Record a submodule boundary under the release root, in the index only.

    A gitlink names a commit in another repository. Whatever a checkout puts at
    that path belongs to that repository and is no part of this commit, so
    nothing under it can be compared against anything this commit fixes.
    """

    head = _git(root, "rev-parse", "HEAD")
    _git(
        root,
        "update-index",
        "--add",
        "--cacheinfo",
        f"160000,{head},releases/manifests/0000-elsewhere",
    )


@pytest.mark.parametrize(
    ("case", "mutate", "mutate_index", "path", "mode"),
    [
        (
            "symlink",
            _commit_a_symlink_under_releases,
            None,
            "releases/manifests/0000-shortcut.json",
            "120000",
        ),
        (
            "gitlink",
            None,
            _stage_a_gitlink_under_releases,
            "releases/manifests/0000-elsewhere",
            "160000",
        ),
    ],
)
def test_a_protected_path_that_is_not_a_file_is_refused(
    tmp_path, case, mutate, mutate_index, path, mode
):
    """The package refuses committed links and gitlinks without following them."""

    clone, base, candidate = _replay_latest_release(
        tmp_path / case, mutate=mutate, mutate_index=mutate_index
    )

    assert _git(clone, "ls-tree", candidate, "--", path).startswith(mode)

    completed = _run_shim(
        clone,
        commit=candidate,
        base_ref=base,
        temporary_root=tmp_path / "tmp",
    )

    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert completed.stdout == ""
    assert FAILED in completed.stderr
    assert path in completed.stderr
    assert ("symlink" if mode == "120000" else "not regular") in completed.stderr
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


def test_a_symlink_materialised_as_a_file_is_still_refused(tmp_path):
    """A repaired regular workspace file cannot hide a committed symlink."""

    clone, base, candidate = _replay_latest_release(
        tmp_path, mutate=_commit_a_symlink_under_releases
    )
    _git(clone, "config", "core.symlinks", "false")
    link = clone / "releases" / "manifests" / "0000-shortcut.json"
    target = os.readlink(link)
    link.unlink()
    link.write_text(target, encoding="utf-8")
    assert link.is_file() and not link.is_symlink()

    completed = _run_shim(
        clone,
        commit=candidate,
        base_ref=base,
        temporary_root=tmp_path / "tmp",
    )

    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert FAILED in completed.stderr
    assert "symlink" in completed.stderr
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


def test_an_absent_candidate_object_is_refused_without_a_verdict(tmp_path):
    """An unavailable named object fails closed and leaves no scratch state."""

    clone, _base, _candidate = _replay_latest_release(tmp_path)
    before = _git(clone, "worktree", "list", "--porcelain")

    completed = _run_shim(
        clone,
        commit=ABSENT_OBJECT_ID,
        temporary_root=tmp_path / "tmp",
    )

    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert completed.stdout == ""
    assert FAILED in completed.stderr
    assert ABSENT_OBJECT_ID in completed.stderr
    assert _git(clone, "worktree", "list", "--porcelain") == before
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


# Braces are everywhere in this one, so the recording path is spliced in by
# name rather than by str.format.
ENVIRONMENT_SPY = """\
import json
import os
import pathlib
import sys as _sys

RECORDING = __RECORDING__

_real_run = subprocess.run
_real_popen = subprocess.Popen
_records = []


def _record(args, kwargs, caller):
    argv = args[0] if args else kwargs.get("args")
    given = kwargs.get("env")
    effective = dict(given) if given is not None else dict(os.environ)
    _records.append(
        {
            "argv": [str(item) for item in argv],
            "caller": caller,
            "explicit": given is not None,
            "git": {
                name: value
                for name, value in effective.items()
                if name.startswith("GIT_")
            },
        }
    )


def _spy_run(*args, **kwargs):
    _record(args, kwargs, _sys._getframe(1).f_globals.get("__name__", "?"))
    return _real_run(*args, **kwargs)


def _spy_popen(*args, **kwargs):
    _record(args, kwargs, _sys._getframe(1).f_globals.get("__name__", "?"))
    return _real_popen(*args, **kwargs)


subprocess.run = _spy_run
subprocess.Popen = _spy_popen


def _record_and_exit(code):
    pathlib.Path(RECORDING).write_text(json.dumps(_records), encoding="utf-8")
    return code


_real_main = shim.main
shim.main = lambda: _record_and_exit(_real_main())
"""


def test_no_inherited_git_variable_reaches_any_child(tmp_path):
    """No inherited GIT_ value reaches shim calls or the package's batch child.

    The shim drops all names by prefix; receipt then freezes its own object
    reader environment. Recording both run and Popen includes the long-lived
    cat-file child, not just discovery/configuration calls.
    """

    clone, base, candidate = _replay_latest_release(tmp_path)
    recording = tmp_path / "subprocess-environments.json"

    module = SHIM.read_text(encoding="utf-8")
    documented = re.search(r"There are (\d+) of them\.", module)
    assert documented is not None, "the tuple's comment no longer gives a count"

    hostile = os.environ.copy()
    for name in _documented_git_variables():
        hostile[name] = f"hostile-{name}"
    hostile["GIT_CONFIG_COUNT"] = "1"
    hostile["GIT_CONFIG_KEY_0"] = "core.hooksPath"
    hostile["GIT_CONFIG_VALUE_0"] = str(tmp_path / "hostile-hooks")

    completed = _run_shim(
        clone,
        commit=candidate,
        base_ref=base,
        temporary_root=tmp_path / "tmp",
        injection=ENVIRONMENT_SPY.replace("__RECORDING__", repr(str(recording))),
        workspace=tmp_path / "driver",
        environment=hostile,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    records = json.loads(recording.read_text(encoding="utf-8"))
    git_calls = [record for record in records if record["argv"][0] == "git"]
    assert git_calls, records

    by_shim = [
        record
        for record in git_calls
        if record["caller"] == "check_thesis_facts_append"
    ]
    by_gate = [
        record for record in git_calls if record["caller"].startswith("receipt.")
    ]
    assert by_shim, [record["caller"] for record in git_calls]
    assert by_gate, [record["caller"] for record in git_calls]
    object_reads = [record for record in by_gate if "cat-file" in record["argv"]]
    assert object_reads
    for record in object_reads:
        assert f"--git-dir={(clone / '.git').resolve()}" in record["argv"]
    assert all("worktree" not in record["argv"] for record in git_calls)
    shim_globals = {record["git"]["GIT_CONFIG_GLOBAL"] for record in by_shim}
    assert all(
        record["git"]["GIT_CONFIG_GLOBAL"] not in shim_globals for record in by_gate
    )

    for record in git_calls:
        expected = {
            "GIT_NO_REPLACE_OBJECTS",
            "GIT_CONFIG_NOSYSTEM",
            "GIT_CONFIG_GLOBAL",
        }
        # After discovery, Receipt 0.7 pins the selected common directory
        # on object reads. This fixture is a regular, single-worktree clone.
        if any(arg.startswith("--git-dir=") for arg in record["argv"]):
            common = str((clone / ".git").resolve())
            assert f"--git-dir={common}" in record["argv"]
            assert record["git"]["GIT_COMMON_DIR"] == common
            expected.add("GIT_COMMON_DIR")
        assert set(record["git"]) == expected, record
        assert record["git"]["GIT_NO_REPLACE_OBJECTS"] == "1"
        assert record["git"]["GIT_CONFIG_NOSYSTEM"] == "1"
        assert not record["git"]["GIT_CONFIG_GLOBAL"].startswith("hostile-")


def _documented_git_variables() -> tuple[str, ...]:
    sys.path.insert(0, str(SHIM_SCRIPTS))
    from check_thesis_facts_append import DOCUMENTED_GIT_VARIABLES

    return DOCUMENTED_GIT_VARIABLES


def test_the_documented_variable_list_is_not_narrower_than_the_drop():
    """The prefix rule covers every name the tuple records, and the count holds.

    The shim drops by prefix, so this is a check on the documentation rather
    than on the code: if a future git documents a GIT_ variable the prefix rule
    would miss, there is no such name and this says so; if the tuple and the
    comment beside it disagree about how many names it holds, that is a stale
    comment and this says that too.
    """

    documented = _documented_git_variables()
    assert len(set(documented)) == len(documented)
    assert sorted(documented) == list(documented)
    for name in documented:
        assert name.startswith("GIT_"), name

    module = SHIM.read_text(encoding="utf-8")
    stated = re.search(r"There are (\d+) of them\.", module)
    assert stated is not None
    assert int(stated.group(1)) == len(documented)


def test_a_post_checkout_hook_in_the_clone_does_not_run(tmp_path):
    """Object reads never invoke the clone's executable post-checkout hook."""

    clone, base, candidate = _replay_latest_release(tmp_path)
    marker = tmp_path / "the-hook-ran"
    hook = clone / ".git" / "hooks" / "post-checkout"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(
        f"#!/bin/sh\nprintf 'ran' > {marker}\n",
        encoding="utf-8",
    )
    hook.chmod(0o755)

    completed = _run_shim(
        clone,
        commit=candidate,
        base_ref=base,
        temporary_root=tmp_path / "tmp",
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert not marker.exists()
    assert APPEND_GATE_OK in completed.stdout
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


@pytest.mark.parametrize(
    ("key", "value", "reported"),
    [
        ("filter.smuggle.clean", "cat", "filter.smuggle.clean"),
        ("core.hooksPath", "hooks", "core.hookspath"),
        ("core.fsmonitor", "true", "core.fsmonitor"),
        ("include.path", "extra-config", "include.path"),
    ],
)
def test_repository_configuration_redirects_are_refused(tmp_path, key, value, reported):
    """The package audits hooks, fsmonitor and includes; the shim keeps filters."""

    clone, _base, candidate = _replay_latest_release(tmp_path)
    _git(clone, "config", key, value)
    before = _git(clone, "worktree", "list", "--porcelain")

    completed = _run_shim(
        clone,
        commit=candidate,
        temporary_root=tmp_path / "tmp",
    )

    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert completed.stdout == ""
    assert (REFUSED if key.startswith("filter.") else FAILED) in completed.stderr
    assert reported in completed.stderr.lower()
    assert _git(clone, "worktree", "list", "--porcelain") == before
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


@pytest.mark.parametrize(
    "spelling",
    ["HEAD", "main", "codex/thesis-ledger-facts", "3a5ef7e", "A" * 40, ""],
)
def test_a_commit_that_is_not_a_full_object_id_is_refused_by_the_parser(
    tmp_path, spelling
):
    """A name the candidate can move, or an id short enough to be ambiguous.

    The parser refuses these, so the refusal costs nothing -- no directory is
    made, no git command runs -- and it is argparse's own exit status 2 rather
    than the gate's 1, because it is a usage error and not a verdict.
    """

    completed = subprocess.run(
        [
            sys.executable,
            str(SHIM),
            "--root",
            str(tmp_path),
            "--commit",
            spelling,
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 2, completed.stdout + completed.stderr
    assert completed.stdout == ""
    assert "argument --commit" in completed.stderr
    assert "a full object id is required" in completed.stderr


def test_a_commit_argument_is_required(tmp_path):
    completed = subprocess.run(
        [sys.executable, str(SHIM), "--root", str(tmp_path)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 2
    assert "--commit" in completed.stderr
    assert "required" in completed.stderr


def test_an_exception_during_verification_removes_the_frozen_configuration(tmp_path):
    """The cleanup is in a `finally`, so it does not need the run to succeed.

    The gate is replaced by something that raises, which stands for every way
    the run can end that is neither a verdict nor a refusal.
    """

    clone, base, candidate = _replay_latest_release(tmp_path)
    injection = """\
def _explode(*args, **kwargs):
    raise RuntimeError("the gate did not get to finish")


shim.verify_append_gate = _explode
"""
    completed = _run_shim(
        clone,
        commit=candidate,
        base_ref=base,
        temporary_root=tmp_path / "tmp",
        injection=injection,
        workspace=tmp_path / "driver",
    )

    assert completed.returncode != 0
    assert "RuntimeError: the gate did not get to finish" in completed.stderr
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


WORKFLOW_PATHS = ("pull_request_target", "candidate", "push")


def _workflow_arguments(clone, workflow, base, candidate):
    """Select the full OID exactly where each workflow obtains its argument."""

    if workflow == "pull_request_target":
        # GitHub's test merge has the accepted candidate tree and two parents.
        merge = _git(
            clone,
            "commit-tree",
            f"{candidate}^{{tree}}",
            "-p",
            base,
            "-p",
            candidate,
            "-m",
            "synthetic pull request merge",
        )
        environment = {"MERGE_SHA": merge, "BASE_SHA": base}
        return environment["MERGE_SHA"], environment["BASE_SHA"]
    if workflow == "candidate":
        return _git(clone, "rev-parse", "HEAD"), base
    assert workflow == "push"
    environment = {"GITHUB_SHA": candidate}
    return environment["GITHUB_SHA"], None


@pytest.mark.parametrize("workflow", WORKFLOW_PATHS)
def test_every_workflow_verifies_the_named_commit_when_local_state_disagrees(
    tmp_path, workflow
):
    """Each installed-wheel path prints its selected OIDs despite other state."""

    clone, base, candidate = _replay_latest_release(tmp_path)
    selected, base_ref = _workflow_arguments(clone, workflow, base, candidate)
    tree = _git(clone, "rev-parse", f"{selected}^{{tree}}")
    ledger = clone / LEDGER_RELATIVE
    committed_blob = _git(clone, "rev-parse", f"{selected}:{LEDGER_RELATIVE}")

    # HEAD, the index and the workspace each disagree with the selected tree.
    _git(clone, "update-ref", "HEAD", base)
    ledger.write_bytes(b"{}\n")
    _git(clone, "add", LEDGER_RELATIVE)
    ledger.write_bytes(b"[]\n")
    ledger.chmod(0o755)
    (clone / "untracked.txt").write_text("untracked\n", encoding="utf-8")
    (clone / ".git" / "info" / "exclude").write_text("ignored.txt\n", encoding="utf-8")
    (clone / "ignored.txt").write_text("ignored\n", encoding="utf-8")
    _git(clone, "config", "status.showUntrackedFiles", "no")
    assert _git(clone, "rev-parse", "HEAD") != selected
    assert _git(clone, "rev-parse", f":{LEDGER_RELATIVE}") != committed_blob
    assert _git(clone, "hash-object", "--no-filters", LEDGER_RELATIVE) != committed_blob

    completed = _run_shim(
        clone, commit=selected, base_ref=base_ref, temporary_root=tmp_path / "tmp"
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stderr == ""
    lines = completed.stdout.splitlines()
    assert len(lines) == 2
    assert lines[0].startswith("thesis-facts append check OK:")
    assert lines[1] == _subject_line(clone, selected, base_ref)
    assert tree in lines[1]
    if base_ref is not None:
        assert lines[0] == APPEND_GATE_OK
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


@pytest.mark.parametrize("workflow", WORKFLOW_PATHS)
def test_every_workflow_refuses_bad_committed_data_after_the_workspace_is_repaired(
    tmp_path, workflow
):
    """Repairing HEAD, index and disk cannot turn a refused candidate into PASS."""

    clone, base = _replay_current_state(tmp_path)
    ledger = clone / LEDGER_RELATIVE
    trusted = ledger.read_bytes()
    _drop_the_last_row(clone)
    candidate = _commit(clone, "truncate the committed ledger")
    selected, base_ref = _workflow_arguments(clone, workflow, base, candidate)
    before = _run_shim(
        clone, commit=selected, base_ref=base_ref, temporary_root=tmp_path / "tmp"
    )
    assert before.returncode == 1, before.stdout + before.stderr
    assert before.stdout == ""
    assert FAILED in before.stderr

    _git(clone, "update-ref", "HEAD", base)
    ledger.write_bytes(trusted)
    _git(clone, "add", LEDGER_RELATIVE)
    assert _git(clone, "rev-parse", "HEAD") != selected
    assert _git(clone, "rev-parse", f":{LEDGER_RELATIVE}") == _git(
        clone, "rev-parse", f"{base}:{LEDGER_RELATIVE}"
    )
    completed = _run_shim(
        clone, commit=selected, base_ref=base_ref, temporary_root=tmp_path / "tmp"
    )
    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert completed.stdout == ""
    assert FAILED in completed.stderr
    if base_ref is not None:
        assert "change truncates the ledger" in completed.stderr
        assert completed.stderr == before.stderr
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


def test_the_witnessed_release_passes_and_names_its_commit(tmp_path):
    """The accepting case, end to end, over a committed replay of the last
    release.

    stdout is the gate's own summary line and then one line the shim adds,
    naming the candidate commit and tree returned by the installed package.
    """

    clone, base, candidate = _replay_latest_release(tmp_path)
    tree = _git(clone, "rev-parse", f"{candidate}^{{tree}}")

    completed = _run_shim(
        clone,
        commit=candidate,
        base_ref=base,
        temporary_root=tmp_path / "tmp",
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stderr == ""
    assert completed.stdout == (
        f"{APPEND_GATE_OK}\n{_subject_line(clone, candidate, base)}\n"
    )
    match = CANDIDATE_LINE.search(completed.stdout)
    assert match is not None
    assert match.group("commit") == candidate
    assert match.group("tree") == tree
    assert match.group("base") == base
    assert match.group("base_tree") == _git(clone, "rev-parse", f"{base}^{{tree}}")
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


def _rewrite_the_first_unfrozen_row(root: pathlib.Path) -> None:
    ledger = root / LEDGER_RELATIVE
    rows = ledger.read_bytes().splitlines(keepends=True)
    rows[PREFIX_LINE_COUNT] = b" " + rows[PREFIX_LINE_COUNT]
    ledger.write_bytes(b"".join(rows))


def _drop_the_last_row(root: pathlib.Path) -> None:
    ledger = root / LEDGER_RELATIVE
    rows = ledger.read_bytes().splitlines(keepends=True)
    ledger.write_bytes(b"".join(rows[:-1]))


@pytest.mark.parametrize(
    ("case", "mutation", "marker"),
    [
        (
            "rewrite",
            _rewrite_the_first_unfrozen_row,
            f"change rewrites existing line {PREFIX_LINE_COUNT + 1}",
        ),
        (
            "truncate",
            _drop_the_last_row,
            (
                f"change truncates the ledger: {CANDIDATE_LINE_COUNT} -> "
                f"{CANDIDATE_LINE_COUNT - 1} rows"
            ),
        ),
    ],
)
def test_the_append_only_diff_is_still_enforced_end_to_end(
    tmp_path, case, mutation, marker
):
    """A rewritten historical line and a truncated ledger, through the shim.

    These two outcomes used to be asserted by calling the gate's append-only
    check directly with a list of lines. They are asserted here the way the
    gate is actually used: two commits in a repository, the second judged
    against the first, with the refusal read off the process's stderr. The
    refusal is the gate's, spelled "failed", which is also how these cases say
    that the shim handed the gate a tree rather than refusing it one.
    """

    clone, base = _replay_current_state(tmp_path / case)
    mutation(clone)
    candidate = _commit(clone, f"candidate: {case}")

    completed = _run_shim(
        clone,
        commit=candidate,
        base_ref=base,
        temporary_root=tmp_path / "tmp",
    )

    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert completed.stdout == ""
    assert f"{FAILED}" in completed.stderr
    assert marker in completed.stderr
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


def test_a_true_append_is_accepted_end_to_end(tmp_path):
    """And the third outcome: a real append is accepted.

    The append the old unit test accepted was any whole line added to the end.
    End to end an append also has to carry its witnessed release, so what is
    accepted here is the last real release of this ledger, replayed against the
    one before it.
    """

    clone, base, candidate = _replay_latest_release(tmp_path)

    completed = _run_shim(
        clone,
        commit=candidate,
        base_ref=base,
        temporary_root=tmp_path / "tmp",
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert f"+{APPENDED_ROW_COUNT} appended vs base" in completed.stdout
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


# Files that decide a verdict when they sit in the judging checkout, one per
# way in: the pins the shim imports, the uv and hatchling inputs the workflow
# provisions the judge from, the attributes git checks the judge out with,
# and files that are not there today but would be read if added.
# Before PolicyEngine/chronicle#308 the first three were off the gate surface,
# so a resolver-shaped append that also edited them was judged as plain data
# and never named them (PolicyEngine/chronicle#299 review).
GATE_DECIDERS = (
    "scripts/receipt_pins.py",
    "pyproject.toml",
    "uv.lock",
    "uv.toml",
    ".python-version",
    ".python-versions",
    "hatch.toml",
    "hatch_build.py",
    "scripts/sitecustomize.py",
    "sitecustomize.py",
    "scripts/__pycache__/receipt_pins.cpython-314.pyc",
    ".venv/lib/python3.14/site-packages/zz_injected.pth",
    ".gitattributes",
    "scripts/.gitattributes",
    ".github/.gitattributes",
    ".github/workflows/.gitattributes",
)

# A "dir/**" entry matches only paths below dir, so these directories are also
# on the surface bare: a symlink committed in their place is a decider too.
# releases/anchors is not listed bare: off the surface, Receipt refuses a
# change of it on every route (test_a_release_path_off_the_surface_is_refused).
SURFACE_DIRECTORIES = (".venv", "scripts/__pycache__")


def _change_gate_decider(relative: str):
    """Return a mutation that changes one decider, or adds it if absent."""

    def mutate(root: pathlib.Path) -> None:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write("# a change riding the proposal\n")

    return mutate


def _force_add(relative: str):
    """Stage one path even where an ignore file lists it.

    ``__pycache__`` and ``.venv`` are commonly ignored, and the default global
    ignore file applies even with GIT_CONFIG_GLOBAL unset, so ``git add -A``
    alone could leave the decider out of the candidate.
    """

    def stage(root: pathlib.Path) -> None:
        _git(root, "add", "--force", "--", relative)

    return stage


def _copy_existing_gate_deciders(root: pathlib.Path) -> None:
    """Put the repository's own copy of every decider it has into the base."""

    for relative in GATE_DECIDERS:
        source = ROOT / relative
        if source.is_file():
            destination = root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)


@pytest.mark.parametrize("relative", GATE_DECIDERS)
def test_an_append_that_also_changes_a_gate_decider_is_refused_as_mixed(
    tmp_path, relative
):
    """The witnessed append plus one decider change cannot pass as data.

    The refusal comes before any ledger check and names the decider, so a trust
    change can no longer ride an append that the resolver merges on its own.
    """

    clone, base, candidate = _replay_latest_release(
        tmp_path,
        prepare=_copy_existing_gate_deciders,
        mutate=_change_gate_decider(relative),
        mutate_index=_force_add(relative),
    )

    completed = _run_shim(
        clone, commit=candidate, base_ref=base, temporary_root=tmp_path / "tmp"
    )

    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert completed.stdout == ""
    assert f"{FAILED}mixed data/gate proposal is forbidden: " in completed.stderr
    assert (
        f"; GATE_SURFACE changes={[relative]!r}; split them into separate pull requests"
    ) in completed.stderr
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


@pytest.mark.parametrize("relative", GATE_DECIDERS)
def test_a_gate_decider_change_alone_is_a_named_gate_only_proposal(tmp_path, relative):
    clone, base = _replay_current_state(tmp_path)
    _copy_existing_gate_deciders(clone)
    base = _commit(clone, "deciders in the base")
    _change_gate_decider(relative)(clone)
    candidate = _commit(clone, f"change {relative}", _force_add(relative))

    completed = _run_shim(
        clone, commit=candidate, base_ref=base, temporary_root=tmp_path / "tmp"
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout.splitlines() == [
        "thesis-facts append check OK: gate-only proposal; DATA_SURFACE "
        f"unchanged; GATE_SURFACE changes={[relative]!r}",
        _subject_line(clone, candidate, base),
    ]
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


def _link_surface_directory(relative: str):
    """Return a mutation that commits a symlink where a surface directory goes."""

    def mutate(root: pathlib.Path) -> None:
        path = root / relative
        if path.is_symlink() or path.is_file():
            path.unlink()
        elif path.exists():
            shutil.rmtree(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to("ledger" if "/" not in relative else "../ledger")

    return mutate


@pytest.mark.parametrize("relative", SURFACE_DIRECTORIES)
def test_an_append_beside_a_symlinked_surface_directory_is_refused_as_mixed(
    tmp_path, relative
):
    clone, base, candidate = _replay_latest_release(
        tmp_path,
        mutate=_link_surface_directory(relative),
        mutate_index=_force_add(relative),
    )
    assert _git(clone, "ls-tree", candidate, "--", relative).startswith("120000 ")

    completed = _run_shim(
        clone, commit=candidate, base_ref=base, temporary_root=tmp_path / "tmp"
    )

    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert completed.stdout == ""
    assert f"{FAILED}mixed data/gate proposal is forbidden: " in completed.stderr
    assert f"GATE_SURFACE changes=[{relative!r}" in completed.stderr
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


def _replace_the_anchors_with_a_symlink(root: pathlib.Path) -> None:
    shutil.rmtree(root / "releases" / "anchors")
    (root / "releases" / "anchors").symlink_to("manifests")


def _replace_the_anchors_with_a_file(root: pathlib.Path) -> None:
    shutil.rmtree(root / "releases" / "anchors")
    (root / "releases" / "anchors").write_text("not a directory\n", encoding="utf-8")


def _add_release_attributes(root: pathlib.Path) -> None:
    (root / "releases" / ".gitattributes").write_text(
        "anchors/* text eol=crlf\n", encoding="utf-8"
    )


@pytest.mark.parametrize("route", ["alone", "beside a gate change", "beside an append"])
@pytest.mark.parametrize(
    "change",
    [
        _replace_the_anchors_with_a_symlink,
        _replace_the_anchors_with_a_file,
        _add_release_attributes,
    ],
)
def test_a_release_path_off_the_surface_is_refused(tmp_path, change, route):
    """On the gate surface these would be named gate-only proposals, and pass.

    A gate-only verdict skips the release checks, so listing a path under
    releases/ there loosens the gate. Only the files in anchors/ are listed.
    """

    if route == "beside an append":
        clone, base, candidate = _replay_latest_release(tmp_path, mutate=change)
    else:
        clone, base = _replay_current_state(tmp_path)
        change(clone)
        if route == "beside a gate change":
            _change_gate_decider("pyproject.toml")(clone)
        candidate = _commit(clone, "change a release path")

    completed = _run_shim(
        clone, commit=candidate, base_ref=base, temporary_root=tmp_path / "tmp"
    )

    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert completed.stdout == ""
    assert completed.stderr.startswith(FAILED), completed.stderr
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


def _touch(*relatives: str):
    """Return a mutation that adds a blank line to files the gate doesn't parse."""

    def mutate(root: pathlib.Path) -> None:
        for relative in relatives:
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write("\n")

    return mutate


CATALOG = "ledger/series_catalog.json"
REGISTRY = "ledger/series_uuid_registry.jsonl"


def test_an_append_beside_unchanged_gate_deciders_still_passes(tmp_path):
    """The resolver's shape: rows, catalog, registry, a curation fixture, a release."""

    fixture = "tests/fixtures/series_catalog/curation.json"
    clone, base, candidate = _replay_latest_release(
        tmp_path,
        prepare=_copy_existing_gate_deciders,
        mutate=_touch(CATALOG, REGISTRY, fixture),
    )
    changed = set(_git(clone, "diff", "--name-only", base, candidate).splitlines())
    assert {LEDGER_RELATIVE, CATALOG, REGISTRY, fixture} <= changed, changed
    assert all(
        path.startswith(("ledger/", "releases/manifests/")) or path == fixture
        for path in changed
    ), changed

    completed = _run_shim(
        clone, commit=candidate, base_ref=base, temporary_root=tmp_path / "tmp"
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == (
        f"{APPEND_GATE_OK}\n{_subject_line(clone, candidate, base)}\n"
    )
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


def test_an_append_beside_a_catalog_builder_change_is_still_data(tmp_path):
    """A script the gate never reads stays off the surface.

    PolicyEngine/chronicle#128 shipped scripts/build_series_catalog.py with the
    ledger/series_catalog.json it generates, and the catalog tests require the
    two to land together. With all of scripts/ on the surface, that shape would
    be refused as mixed and could not be split.
    """

    builder = "scripts/build_series_catalog.py"

    def prepare(root: pathlib.Path) -> None:
        (root / "scripts").mkdir(exist_ok=True)
        shutil.copyfile(ROOT / builder, root / builder)

    clone, base, candidate = _replay_latest_release(
        tmp_path, prepare=prepare, mutate=_touch(builder, CATALOG)
    )
    changed = set(_git(clone, "diff", "--name-only", base, candidate).splitlines())
    assert {builder, CATALOG} <= changed, changed

    completed = _run_shim(
        clone, commit=candidate, base_ref=base, temporary_root=tmp_path / "tmp"
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == (
        f"{APPEND_GATE_OK}\n{_subject_line(clone, candidate, base)}\n"
    )
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


OPENED_FILES_DRIVER = """\
import json
import os
import pathlib
import sys

opened = set()


def _record(event, arguments):
    if event == "open" and isinstance(arguments[0], (str, bytes, os.PathLike)):
        opened.add(os.fsdecode(arguments[0]))


sys.addaudithook(_record)
sys.path.insert(0, {scripts!r})

import check_thesis_facts_append as shim  # noqa: E402

try:
    code = shim.main()
finally:
    opened.update(
        getattr(module, "__file__", None) or "" for module in list(sys.modules.values())
    )
    pathlib.Path({report!r}).write_text(json.dumps(sorted(opened)), encoding="utf-8")
raise SystemExit(code)
"""


def test_every_file_the_gate_reads_from_its_own_checkout_is_on_the_gate_surface(
    tmp_path,
):
    """The invariant behind GATE_SURFACE, measured on an accepting run.

    Every file the gate process opens or imports from inside the judging
    checkout is on the surface. That is the pins, the gate's scripts, the
    trust anchors, and the installed receipt wheel, which lives in the
    checkout's own .venv just as it does in the workflow's base-gate clone.
    """

    from receipt.append_gate import _matches_surface

    from scripts.receipt_pins import APPEND_GATE_SPEC

    clone, base, candidate = _replay_latest_release(tmp_path)
    report = tmp_path / "opened.json"
    driver = tmp_path / "driver" / "driver.py"
    driver.parent.mkdir()
    driver.write_text(
        OPENED_FILES_DRIVER.format(scripts=str(SHIM_SCRIPTS), report=str(report)),
        encoding="utf-8",
    )

    completed = subprocess.run(
        [
            sys.executable,
            str(driver),
            "--root",
            str(clone),
            "--commit",
            candidate,
            "--base-ref",
            base,
        ],
        cwd=clone,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr

    root = ROOT.resolve()
    inside = set()
    for name in json.loads(report.read_text(encoding="utf-8")):
        if not name:
            continue
        path = pathlib.Path(name)
        if not path.is_absolute():
            path = clone / path
        resolved = path.resolve()
        if resolved.is_relative_to(root):
            inside.add(resolved.relative_to(root).as_posix())
    assert "scripts/receipt_pins.py" in inside
    assert any(path.startswith("releases/anchors/") for path in inside), inside
    off_surface = sorted(
        path
        for path in inside
        if not _matches_surface(path, APPEND_GATE_SPEC.gate_surface)
    )
    assert off_surface == [], off_surface


def test_the_gate_surface_covers_the_judges_import_path_and_environment():
    """What a run cannot show: files that would decide a verdict if added.

    The judge runs a script in scripts/, so scripts/ is sys.path[0], and both
    pull request jobs also put it on PYTHONPATH, where a sitecustomize.py runs
    at startup. Python also loads an unchecked-hash .pyc from
    scripts/__pycache__ in place of its source. The judge's environment comes
    from the base's own uv project, built with hatchling, so its inputs are on
    the surface too, and so is every .gitattributes git applies to a surface
    file when it checks the judge out, except the one in releases/, which
    Receipt refuses on every route. The rest of scripts/ is not: the
    catalog builder ships with the catalog it generates.
    """

    from receipt.append_gate import _matches_surface

    from scripts.receipt_pins import APPEND_GATE_SPEC

    workflow = (ROOT / ".github" / "workflows" / "thesis-facts-append.yml").read_text(
        encoding="utf-8"
    )
    assert 'PYTHONPATH="$base_gate/scripts"' in workflow
    assert 'uv sync --locked --no-dev --project "$base_gate"' in workflow
    assert SHIM.parent.relative_to(ROOT).as_posix() == "scripts"
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'build-backend = "hatchling.build"' in pyproject
    assert APPEND_GATE_SPEC.gate_surface == {
        "scripts/check_thesis_facts_append.py",
        "scripts/verify_release_chain.py",
        "scripts/canonical_json.py",
        "scripts/cut_release_manifest.py",
        "scripts/receipt_pins.py",
        "scripts/sitecustomize.py",
        "sitecustomize.py",
        "scripts/__pycache__",
        "scripts/__pycache__/**",
        ".github/workflows/thesis-facts-append.yml",
        "pyproject.toml",
        "uv.lock",
        "uv.toml",
        ".python-version",
        ".python-versions",
        ".venv",
        ".venv/**",
        "hatch.toml",
        "hatch_build.py",
        ".gitattributes",
        "scripts/.gitattributes",
        ".github/.gitattributes",
        ".github/workflows/.gitattributes",
        "releases/anchors/**",
    }
    # Every "dir/**" entry outside releases/ is also listed bare, so dir itself
    # is covered. Under releases/ nothing but the anchor files is listed.
    for pattern in APPEND_GATE_SPEC.gate_surface:
        if pattern.startswith("releases"):
            assert pattern == "releases/anchors/**"
        elif pattern.endswith("/**"):
            assert pattern[: -len("/**")] in APPEND_GATE_SPEC.gate_surface, pattern
    # Every .gitattributes above a surface entry is on the surface; one inside
    # a "dir/**" entry is covered by that entry.
    for pattern in APPEND_GATE_SPEC.gate_surface:
        parts = pattern.removesuffix("/**").split("/")
        for depth in range(len(parts)):
            attributes = "/".join((*parts[:depth], ".gitattributes"))
            if attributes == "releases/.gitattributes":
                continue
            assert _matches_surface(attributes, APPEND_GATE_SPEC.gate_surface), (
                pattern,
                attributes,
            )
    assert not _matches_surface(
        "scripts/build_series_catalog.py", APPEND_GATE_SPEC.gate_surface
    )


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason=(
        "open limit: a new module on the judge's import path (under scripts/, "
        "or at the root through the editable install) that shadows one of its "
        "imports is not on the gate surface; the fix is to run the judge "
        "isolated (python -I) without installing this project"
    ),
)
@pytest.mark.parametrize(
    "shadow",
    [
        "scripts/tempfile.py",
        "scripts/receipt/__init__.py",
        "scripts/receipt_pins/__init__.py",
        "scripts/sitecustomize/__init__.py",
        "sitecustomize/__init__.py",
    ],
)
def test_a_module_that_shadows_a_gate_import_is_on_the_gate_surface(shadow):
    from receipt.append_gate import _matches_surface

    from scripts.receipt_pins import APPEND_GATE_SPEC

    assert _matches_surface(shadow, APPEND_GATE_SPEC.gate_surface)


def test_the_scratch_directory_is_private_to_the_run(tmp_path):
    """The private directory is created 0700, and the shim asserts that it was.

    The shim keeps its frozen global safe.directory configuration under this
    private directory and removes it when verification ends.
    """

    clone, base, candidate = _replay_latest_release(tmp_path)
    observed = tmp_path / "observed-mode.txt"
    injection = f"""\
import pathlib
import stat

_real_scratch = shim._scratch_root


def _record_the_mode():
    root = _real_scratch()
    pathlib.Path({str(observed)!r}).write_text(
        oct(stat.S_IMODE(root.stat().st_mode)), encoding="utf-8"
    )
    return root


shim._scratch_root = _record_the_mode
"""
    completed = _run_shim(
        clone,
        commit=candidate,
        base_ref=base,
        temporary_root=tmp_path / "tmp",
        injection=injection,
        workspace=tmp_path / "driver",
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert observed.read_text(encoding="utf-8") == oct(stat.S_IRWXU)
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


def _sparse_patterns(root: pathlib.Path, *patterns: str) -> None:
    info = root / ".git" / "info"
    info.mkdir(parents=True, exist_ok=True)
    (info / "sparse-checkout").write_text(
        "".join(f"{p}\n" for p in patterns), encoding="utf-8"
    )


@pytest.mark.parametrize("scope", ["local", "worktree"])
def test_the_shim_retains_its_sparse_checkout_policy(tmp_path, scope):
    """The caller retains sparse-configuration refusals receipt does not audit."""

    def prepare(root: pathlib.Path) -> None:
        (root / "notes.txt").write_text("unprotected, tracked\n", encoding="utf-8")

    clone, base, candidate = _replay_latest_release(tmp_path, prepare=prepare)
    _sparse_patterns(clone, "/ledger/", "/releases/")
    if scope == "worktree":
        _git(clone, "config", "extensions.worktreeConfig", "true")
        _git(clone, "config", "--worktree", "core.sparseCheckout", "true")
    else:
        _git(clone, "config", "core.sparseCheckout", "true")

    completed = _run_shim(clone, commit=candidate, temporary_root=tmp_path / "tmp")
    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert completed.stdout == ""
    assert completed.stderr.startswith(REFUSED)
    assert "core.sparsecheckout" in completed.stderr.lower()
    _assert_nothing_left_behind(clone, tmp_path / "tmp")


def test_the_documented_variable_list_covers_the_installed_manual(tmp_path):
    """The tuple is held to git's own documentation where it is installed.

    Every ``GIT_`` name the installed ``git(1)`` manual page mentions must be
    in the tuple; the prefix rule drops them all regardless, so this is a
    check that the list has not fallen behind the git on the machine. Skips,
    never passes, where the manual page cannot be found.
    """

    import gzip

    completed = subprocess.run(
        ["git", "--man-path"], capture_output=True, text=True, check=False
    )
    if completed.returncode != 0 or not completed.stdout.strip():
        pytest.skip("git --man-path is unavailable")
    man = pathlib.Path(completed.stdout.strip()) / "man1"
    candidates = [man / "git.1", man / "git.1.gz"]
    page = next((c for c in candidates if c.exists()), None)
    if page is None:
        pytest.skip(f"git(1) manual page not installed under {man}")
    raw = (
        gzip.decompress(page.read_bytes())
        if page.suffix == ".gz"
        else page.read_bytes()
    )
    text = raw.decode("utf-8", "replace").replace("\\-", "-").replace("\\_", "_")
    # roff writes most names as \\fBGIT_DIR\\fR, so a leading word boundary
    # would miss them (peer review, round 2); the class itself ends the match.
    mentioned = set(re.findall(r"GIT_[A-Z0-9_]+\b", text))
    mentioned.discard("GIT_")
    documented = set(_documented_git_variables())
    missing = sorted(
        name for name in mentioned if name not in documented and not name.endswith("_")
    )
    assert missing == [], f"documented in git(1) but not in the tuple: {missing}"
