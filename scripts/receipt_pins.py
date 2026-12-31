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
    # paths below dir, so each one outside releases/ is also listed bare:
    # otherwise a symlink or file committed at dir itself would be
    # unclassified, and dropped on the data path.
    #
    # Under releases/ only the files in anchors/ are listed. Apart from a new
    # release's files in manifests/, Receipt refuses every other change there:
    # a stray file or a replaced directory beside an append, on its own, and
    # beside a gate change. An entry here would turn that refusal into a named
    # gate-only proposal, which skips the release checks. So releases/anchors
    # itself and releases/.gitattributes stay off this list.
    #
    # Not covered: modules on the judge's import path that this list cannot
    # name in advance.
    # - The judge runs a script in scripts/, so scripts/ is sys.path[0], and
    #   both pull request jobs also put it on PYTHONPATH. A new module there
    #   shadows an import: a scripts/tempfile.py, a scripts/receipt/ package,
    #   or another spelling of sitecustomize or receipt_pins (a package, a
    #   sourceless .pyc, an extension module).
    # - uv installs this project editable, and the .pth file that adds puts
    #   the repository root on sys.path. So a new module at the root, such as
    #   a sitecustomize/ package, can be imported at startup, and the editable
    #   build also reads README.md.
    # Listing all of scripts/ would close the first, but it would also refuse
    # a catalog-builder change shipped with its regenerated
    # ledger/series_catalog.json (as in #128), which the catalog tests require
    # to land together. The fix for both is in how the workflow runs the
    # judge: isolated (python -I), without installing this project, and with
    # these pins handed to it, because it finds receipt_pins through scripts/.
    gate_surface=frozenset(
        {
            "scripts/check_thesis_facts_append.py",
            "scripts/verify_release_chain.py",
            "scripts/canonical_json.py",
            "scripts/cut_release_manifest.py",
            "scripts/receipt_pins.py",
            # Python runs a sitecustomize.py it finds on PYTHONPATH, or on
            # the path the editable install adds, at startup, and loads an
            # unchecked-hash .pyc from __pycache__ in place of its source.
            "scripts/sitecustomize.py",
            "sitecustomize.py",
            "scripts/__pycache__",
            "scripts/__pycache__/**",
            ".github/workflows/thesis-facts-append.yml",
            # `uv sync --locked --no-dev --project <base>` builds the judge's
            # environment from these, including the receipt version that
            # implements the gate. uv also reads the project's uv.toml and
            # .python-version (or .python-versions), and reuses a .venv it
            # finds there. It installs this project with hatchling, which
            # reads hatch.toml and runs a hatch_build.py hook when one is
            # configured.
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
            # is listed, except releases/.gitattributes (see above). The root
            # file decides the bytes of the anchors the judge pins. The
            # scripts/ file reaches the gate's Python, and the .github/ files
            # reach no entry here but the workflow, which the judge does not
            # read. Receipt refuses filter, ident and working-tree-encoding on
            # every surface path, and Python reads either line ending, so
            # these three cannot change a verdict today. They are listed so
            # that this does not depend on the receipt version.
            ".gitattributes",
            "scripts/.gitattributes",
            ".github/.gitattributes",
            ".github/workflows/.gitattributes",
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
