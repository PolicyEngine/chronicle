"""Consumer-owned trust and append-gate configuration for receipt."""

from __future__ import annotations

import pathlib

from receipt.append_gate import AppendGateSpec
from receipt.release_chain import AnchorSpec, ChainSpec, PinnedSigner


LEDGER_SPEC = ChainSpec(
    manifest_relative=pathlib.PurePosixPath("releases/manifests"),
    state_relative=pathlib.PurePosixPath("ledger/official_observations.jsonl"),
    prefix_relative=pathlib.PurePosixPath("ledger/immutable_prefix.json"),
    anchor_relative=pathlib.PurePosixPath("releases/anchors"),
    release_root_relative=pathlib.PurePosixPath("releases"),
    schema_version="thesis_ledger_release_v1",
    producer_public_key_filename="producer-ed25519.pub",
    producer_spki_sha256=(
        "4a90eff40455ce0d853d4bab1608efbdae1efaf8c06054ead6e396c5b0c4846e"
    ),
    anchors={
        "freetsa": AnchorSpec(
            filename="freetsa-root-2016.pem",
            pem_sha256=(
                "2151b61137ffa86bf664691ba67e7da0b19f98c758e3d228d5d8ebf27e044438"
            ),
            policy_oid="1.2.3.4.1",
            signer_certificate_sha256=(
                "32e841a95cc1164101ffde41298ef2fc75c1c4372ef095e88a6bbd47dfb191fc"
            ),
            signer_spki_sha256=(
                "fa02bd555e3e483d62b4e70be6218692068d2b0b0a7525db58dcbf2901cdb072"
            ),
        ),
        "digicert": AnchorSpec(
            filename="digicert-trusted-root-g4.pem",
            pem_sha256=(
                "ce7d6b44f5d510391be98c8d76b18709400a30cd87659bfebe1c6f97ff5181ee"
            ),
            policy_oid="2.16.840.1.114412.7.1",
            signer_certificate_sha256=(
                "4aa03fa22cd75c84c55c938f828e676b9caecab33fe36d269aa334f146110a33"
            ),
            signer_spki_sha256=(
                "7abda95ed7301ac94bded350babc319903d0b4f16c4e7e39346dba5f9e992b72"
            ),
            # DigiCert moved timestamp.digicert.com to a new responder under the
            # same pinned root in early September 2026. Releases 0000 to 0020
            # carry receipts from the responder pinned above, so both are pinned.
            # "DigiCert SHA256 RSA4096 Timestamp Responder 2026 1", serial
            # 084FDC334F7E454EDBC30F8FF9921835, issued by "DigiCert Trusted G4
            # TimeStamping RSA4096 SHA256 2025 CA1", valid 2026-08-05 to
            # 2037-11-04, extended key usage Time Stamping (critical). The
            # digests match the receipt the gate refused on 2026-09-27
            # (0021-a49e4e1aa0f35949.digicert.tsr) and a receipt fetched
            # independently on 2026-09-28 (tests/fixtures/production_tsa); both
            # verify under the pinned root at their own signing time. The
            # thesis repository pins the same responder (ThesisInstitute/thesis#255).
            additional_signers=(
                PinnedSigner(
                    certificate_sha256=(
                        "2da09da7f4131f9fe72db6c5e6e9c9656755af043f1ea742cc0d2120e141ebfc"
                    ),
                    spki_sha256=(
                        "753596b60a629061144cbd312017bbfb77510eac20b7eadc5fafb7cabe142fd5"
                    ),
                ),
            ),
        ),
    },
)


APPEND_GATE_SPEC = AppendGateSpec(
    chain=LEDGER_SPEC,
    prefix_schema_version="thesis_facts_immutable_prefix_v1",
    release_manifest_prefix="releases/manifests/",
    genesis_support_files=frozenset(
        {
            "releases/README.md",
            *(
                f"releases/anchors/{anchor.filename}"
                for anchor in LEDGER_SPEC.anchors.values()
            ),
            (f"releases/anchors/{LEDGER_SPEC.producer_public_key_filename}"),
        }
    ),
    # The files in the judging (base) checkout that decide the gate's verdict:
    # the gate's code and pins, the trust anchors, the files that build its
    # interpreter and environment, the append workflow, and the .gitattributes
    # files git applies to any of them. A proposal that changes one of them
    # together with the ledger is refused as mixed, and a proposal that
    # changes only these is reported by name. A "dir/**" entry matches only
    # paths below dir, so each one is also listed bare: otherwise a symlink or
    # file committed at dir itself would be unclassified, and dropped on the
    # data path.
    #
    # The rest of scripts/ stays off the surface. A catalog-builder change
    # ships with the ledger/series_catalog.json it regenerates (as in #128),
    # and the catalog tests require the two to land together. Nor can this
    # list name in advance every module that could shadow one the judge
    # imports: a scripts/tempfile.py, a scripts/receipt/ package, a root
    # sitecustomize/ package, or another spelling of sitecustomize or
    # receipt_pins (a sourceless .pyc, an extension module). None of them can
    # reach the judge. The append workflow builds its environment without
    # installing this project (uv sync --no-install-project), so the base
    # checkout's root is not on sys.path, and starts it with python -I and no
    # PYTHONPATH, so scripts/ is not either. The gate loads this file by path.
    #
    # The one exception is a base whose gate still imports these pins by
    # name, which it can only do as scripts.receipt_pins, through the root.
    # The workflow installs the project for that base alone, still with
    # python -I, so scripts/ stays off sys.path but the root is on it, last:
    # a module that old gate looks up there (a root receipt_pins.py, a
    # scripts/__init__.py or a scripts/receipt_pins/ package) still reaches
    # it.
    gate_surface=frozenset(
        {
            "scripts/check_thesis_facts_append.py",
            "scripts/verify_release_chain.py",
            "scripts/canonical_json.py",
            "scripts/cut_release_manifest.py",
            "scripts/receipt_pins.py",
            # Older pairings still read these. A gate started with scripts/
            # on PYTHONPATH, or with the project installed (which puts the
            # root on sys.path), runs a sitecustomize.py found there at
            # startup, and a gate that imports the pins by name loads an
            # unchecked-hash .pyc from __pycache__ in place of their source.
            "scripts/sitecustomize.py",
            "sitecustomize.py",
            "scripts/__pycache__",
            "scripts/__pycache__/**",
            ".github/workflows/thesis-facts-append.yml",
            # `uv sync --locked --no-dev --no-install-project --project
            # <base>` builds the judge's environment from these, including
            # the receipt version that implements the gate. uv also reads the
            # project's uv.toml and .python-version (or .python-versions),
            # and reuses a .venv it finds there. For a base whose gate still
            # imports its pins by name, the workflow also installs this
            # project, with hatchling, which reads hatch.toml and runs a
            # hatch_build.py hook when one is configured.
            "pyproject.toml",
            "uv.lock",
            "uv.toml",
            ".python-version",
            ".python-versions",
            ".venv",
            ".venv/**",
            "hatch.toml",
            "hatch_build.py",
            # Git applies the .gitattributes in each directory above a file
            # when it checks out the judge, so every one above an entry here
            # is listed. The root and releases/ files decide the bytes of the
            # anchors the judge pins. The scripts/ file reaches the gate's
            # Python, and the .github/ files reach no entry here but the
            # workflow, which the judge does not read. Receipt refuses filter,
            # ident and working-tree-encoding on every surface path, and
            # Python reads either line ending, so these three cannot change a
            # verdict today. They are listed so that this does not depend on
            # the receipt version. The append workflow's pull request jobs
            # check the base gate out with an empty attribute tree, so none of
            # these reaches the judge there; they still reach a gate checked
            # out with its attributes, as on the push path or in a local run.
            ".gitattributes",
            "releases/.gitattributes",
            "scripts/.gitattributes",
            ".github/.gitattributes",
            ".github/workflows/.gitattributes",
            "releases/anchors",
            "releases/anchors/**",
        }
    ),
    data_surface=frozenset(
        {
            "ledger/**",
            "releases/manifests/**",
        }
    ),
    assertion_content_keys=(
        "source_record_id",
        "value",
        "observed_at",
        "period",
        "geography",
        "entity",
        "aggregation",
        "filters",
        "domain",
    ),
)
