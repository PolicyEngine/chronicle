"""Tests for Chronicle concept-alignment validation."""

from __future__ import annotations

import json
import sys
import textwrap
from dataclasses import replace

import pytest

from chronicle.concepts import (
    collect_concept_alignments,
    validate_concept_alignments,
)
from chronicle.core import (
    Aggregation,
    EntityDimension,
    GeographyDimension,
    Measure,
    PeriodDimension,
    SourceProvenance,
    AggregateFact,
    build_fact_key,
)
from chronicle.harness import main as harness_main
from chronicle.harness import validate_concept_alignment_file
from chronicle.store import save_facts_jsonl

AXIOM_CREDIT_CONCEPT = "us:statutes/26/45A/a#indian_employment_credit"
MISSING_CTC_CONCEPT = "us:statutes/26/24#child_tax_credit"
SOURCE_CREDIT_CONCEPT = "irs_soi.indian_employment_credit"


def _credit_fact(**overrides):
    fact = AggregateFact(
        value=123_000_000,
        period=PeriodDimension(type="tax_year", value=2023),
        geography=GeographyDimension(
            level="country",
            id="0100000US",
            vintage="2020_census",
            name="United States",
        ),
        entity=EntityDimension(name="return", role="filing_unit"),
        measure=Measure(
            concept=AXIOM_CREDIT_CONCEPT,
            unit="usd",
            source_concept=SOURCE_CREDIT_CONCEPT,
            concept_relation="exact",
            concept_authority="ledger-us",
            concept_evidence_notes=(
                "Synthetic fixture asserting a source credit column exactly "
                "adopts an encoded Axiom tax-credit concept."
            ),
            legal_vintage="tax_year_2023",
        ),
        aggregation=Aggregation(method="sum"),
        provenance_class="administrative",
        filters={"filing_status": "all"},
        source=SourceProvenance(
            source_name="irs_soi",
            source_table="Synthetic credit table",
            source_file="synthetic-credit.jsonl",
            url="https://example.org/synthetic-credit",
            vintage="tax_year_2023",
            extracted_at="2026-05-04",
            extraction_method="test fixture",
            method_notes="Synthetic concept-alignment fixture.",
        ),
        source_record_id="irs_soi.ty2023.synthetic.indian_employment_credit",
        label="United States 2023 tax year sum Indian employment credit",
    )
    return AggregateFact(**{**fact.__dict__, **overrides})


def test_collect_concept_alignments_deduplicates_assertions():
    fact = _credit_fact()
    duplicate_assertion = _credit_fact(value=456_000_000)

    alignments = collect_concept_alignments([fact, duplicate_assertion])

    assert len(alignments) == 1
    assert alignments[0].canonical_concept == AXIOM_CREDIT_CONCEPT
    assert alignments[0].source_concept == SOURCE_CREDIT_CONCEPT


def test_collect_concept_alignments_keeps_first_row_of_one_measure():
    first = _credit_fact(source_record_id="first")
    second = replace(
        first, source_record_id="second", filters={"filing_status": "single"}
    )

    assert build_fact_key(first) != build_fact_key(second)
    (alignment,) = collect_concept_alignments([first, second])

    assert alignment.fact_key == build_fact_key(first)
    assert alignment.source_record_id == first.source_record_id


@pytest.mark.parametrize(
    "evidence",
    [
        {"concept_evidence_notes": "Independent evidence for this credit."},
        {"concept_evidence_url": "https://example.org/credit"},
    ],
)
def test_collect_concept_alignments_preserves_distinct_fact_evidence(evidence):
    first = _credit_fact()
    second = replace(first, measure=replace(first.measure, **evidence))

    alignments = collect_concept_alignments([first, second])

    assert len(alignments) == 2
    assert alignments[0].fact_key == build_fact_key(first)
    assert alignments[0].source_record_id == first.source_record_id
    assert alignments[0].evidence_notes == first.measure.concept_evidence_notes
    assert alignments[1].fact_key == build_fact_key(second)
    assert alignments[1].source_record_id == second.source_record_id
    assert alignments[1].evidence_notes == second.measure.concept_evidence_notes
    assert alignments[1].evidence_url == second.measure.concept_evidence_url


def test_collect_concept_alignments_keeps_stable_input_order():
    fact = _credit_fact()
    facts = [
        replace(
            fact,
            source_record_id=str(index),
            measure=replace(fact.measure, concept_authority=f"authority-{index}"),
        )
        for index in (2, 0, 2, 1)
    ]

    alignments = collect_concept_alignments(facts)

    assert [alignment.source_record_id for alignment in alignments] == ["2", "0", "1"]


@pytest.mark.parametrize(
    "field, value",
    [
        ("concept", []),
        ("concept", None),
        ("source_concept", []),
        ("concept_relation", {}),
        ("concept_authority", 1),
        ("concept_evidence_url", {}),
        ("concept_evidence_notes", []),
        ("legal_vintage", 2023),
        ("source_record_id", []),
    ],
)
def test_malformed_alignment_names_the_field(field, value):
    fact = _credit_fact()
    if field == "source_record_id":
        bad = replace(fact, source_record_id=value)
    else:
        bad = replace(fact, measure=replace(fact.measure, **{field: value}))

    with pytest.raises(ValueError, match=field):
        collect_concept_alignments([bad])
    report = validate_concept_alignments([bad, fact])

    assert report.alignment_count == 1
    assert [error.code for error in report.errors] == ["malformed_concept_alignment"]
    assert field in report.errors[0].message


@pytest.mark.parametrize(
    "source, relation",
    [
        (None, None),
        (None, "exact"),
        ("", "exact"),
        (SOURCE_CREDIT_CONCEPT, None),
        (SOURCE_CREDIT_CONCEPT, ""),
    ],
)
def test_incomplete_alignment_is_skipped(source, relation):
    fact = _credit_fact()
    measure = replace(fact.measure, source_concept=source, concept_relation=relation)
    report = validate_concept_alignments([replace(fact, measure=measure)])

    assert report.valid
    assert report.alignment_count == 0
    assert report.warnings == ()


def test_malformed_row_does_not_supply_alignment_provenance():
    bad = _credit_fact(source_record_id=[])
    good = replace(bad, filters={"filing_status": "single"}, source_record_id="good")

    report = validate_concept_alignments([bad, good])

    assert [error.code for error in report.errors] == ["malformed_concept_alignment"]
    assert report.alignment_count == 1
    assert report.alignments[0].fact_key == build_fact_key(good)
    assert report.alignments[0].source_record_id == good.source_record_id


def test_nul_in_canonical_concept_skips_only_that_fact(tmp_path):
    good = _credit_fact()
    bad = replace(good, measure=replace(good.measure, concept="a\x00b"))
    command = _write_fake_axiom_cli(tmp_path)

    report = validate_concept_alignments([bad, good], axiom_command=[str(command)])

    assert [error.code for error in report.errors] == ["malformed_concept_alignment"]
    assert "measure.concept" in report.errors[0].message
    assert "NUL" in report.errors[0].message
    assert report.alignment_count == report.checked_count == 1
    assert report.alignments[0].canonical_concept == AXIOM_CREDIT_CONCEPT


def test_nul_in_axiom_root_is_rejected_before_launch(tmp_path):
    command, call_log = _write_call_counting_axiom_cli(tmp_path)
    with pytest.raises(ValueError, match="axiom_roots.*NUL"):
        validate_concept_alignments(
            [_credit_fact()],
            axiom_command=[str(command)],
            axiom_roots=[tmp_path, "a\x00b"],
        )
    assert json.loads(call_log.read_text()) == []


def test_unencodable_concept_in_jsonl_skips_only_that_fact(tmp_path):
    good = _credit_fact()
    bad = replace(good, measure=replace(good.measure, concept="a\ud800b"))
    fact_path = tmp_path / "facts.jsonl"
    save_facts_jsonl([bad, good], fact_path)
    command, call_log = _write_call_counting_axiom_cli(tmp_path)

    report = validate_concept_alignment_file(fact_path, axiom_command=[str(command)])

    assert [error.code for error in report.errors] == ["malformed_concept_alignment"]
    assert "measure.concept" in report.errors[0].message
    assert report.alignment_count == report.checked_count == 1
    assert report.alignments[0].canonical_concept == AXIOM_CREDIT_CONCEPT
    assert json.loads(call_log.read_text()) == [AXIOM_CREDIT_CONCEPT]


def test_unencodable_axiom_root_is_rejected_before_launch(tmp_path):
    command, call_log = _write_call_counting_axiom_cli(tmp_path)
    with pytest.raises(ValueError, match="axiom_roots.*encod"):
        validate_concept_alignments(
            [_credit_fact()],
            axiom_command=[str(command)],
            axiom_roots=[tmp_path, tmp_path / "a\ud800b"],
        )
    assert json.loads(call_log.read_text()) == []


def test_missing_evidence_is_not_hidden_by_a_sibling_records_evidence():
    fact_with_evidence = _credit_fact(
        source_record_id="irs_soi.ty2023.synthetic.indian_employment_credit.with_evidence",
    )
    fact_without_evidence = _credit_fact(
        source_record_id="irs_soi.ty2023.synthetic.indian_employment_credit.without_evidence",
        measure=Measure(
            concept=AXIOM_CREDIT_CONCEPT,
            unit="usd",
            source_concept=SOURCE_CREDIT_CONCEPT,
            concept_relation="exact",
            concept_authority="ledger-us",
            legal_vintage="tax_year_2023",
        ),
    )

    report = validate_concept_alignments([fact_with_evidence, fact_without_evidence])

    assert report.alignment_count == 2
    assert not report.valid
    assert [error.code for error in report.errors] == ["missing_concept_evidence"]
    assert report.errors[0].fact_key == build_fact_key(fact_without_evidence)


def test_validate_concept_alignments_warns_without_axiom_cli():
    report = validate_concept_alignments([_credit_fact()])

    assert report.valid
    assert report.alignment_count == 1
    assert report.checked_count == 0
    assert [warning.code for warning in report.warnings] == ["axiom_cli_not_configured"]


def test_exact_alignment_requires_evidence():
    fact = _credit_fact(
        measure=Measure(
            concept=AXIOM_CREDIT_CONCEPT,
            unit="usd",
            source_concept=SOURCE_CREDIT_CONCEPT,
            concept_relation="exact",
        )
    )

    report = validate_concept_alignments([fact])

    assert not report.valid
    assert [error.code for error in report.errors] == ["missing_concept_evidence"]


def test_validate_concept_alignments_checks_encoded_axiom_concept(tmp_path):
    axiom_cli = _write_fake_axiom_cli(tmp_path)

    report = validate_concept_alignments(
        [_credit_fact()],
        axiom_command=[str(axiom_cli)],
        axiom_roots=[tmp_path / "rules-us"],
        axiom_timeout=5,
    )

    assert report.valid
    assert report.alignment_count == 1
    assert report.checked_count == 1
    assert report.errors == ()


def test_validate_concept_alignments_reports_missing_axiom_concept(tmp_path):
    axiom_cli = _write_fake_axiom_cli(tmp_path)
    fact = _credit_fact(
        measure=Measure(
            concept=MISSING_CTC_CONCEPT,
            unit="usd",
            source_concept="irs_soi.child_tax_credit",
            concept_relation="exact",
            concept_authority="ledger-us",
            concept_evidence_notes="Synthetic CTC assertion before §24 exists.",
            legal_vintage="tax_year_2023",
        )
    )

    report = validate_concept_alignments(
        [fact],
        axiom_command=[str(axiom_cli)],
        axiom_roots=[tmp_path / "rules-us"],
    )

    assert not report.valid
    assert report.checked_count == 1
    assert [error.code for error in report.errors] == ["axiom_concept_invalid"]


def test_validate_concept_alignments_rejects_nonzero_exit_with_valid_true(tmp_path):
    axiom_cli = _write_scripted_axiom_cli(
        tmp_path,
        stdout_payload={
            "concept_id": AXIOM_CREDIT_CONCEPT,
            "valid": True,
            "errors": [],
        },
        exit_code=1,
    )

    report = validate_concept_alignments(
        [_credit_fact()],
        axiom_command=[str(axiom_cli)],
        axiom_roots=[tmp_path / "rules-us"],
    )

    assert not report.valid
    assert report.checked_count == 1
    assert [error.code for error in report.errors] == ["axiom_concept_invalid"]


def test_validate_concept_alignments_rejects_nonboolean_valid_field(tmp_path):
    axiom_cli = _write_scripted_axiom_cli(
        tmp_path,
        stdout_payload={
            "concept_id": AXIOM_CREDIT_CONCEPT,
            "valid": "true",
            "errors": [],
        },
        exit_code=0,
    )

    report = validate_concept_alignments(
        [_credit_fact()],
        axiom_command=[str(axiom_cli)],
        axiom_roots=[tmp_path / "rules-us"],
    )

    assert not report.valid
    assert report.checked_count == 1
    assert [error.code for error in report.errors] == ["axiom_concept_invalid"]


def test_validate_concept_alignments_rejects_missing_valid_field(tmp_path):
    axiom_cli = _write_scripted_axiom_cli(
        tmp_path,
        stdout_payload={"concept_id": AXIOM_CREDIT_CONCEPT},
        exit_code=0,
    )

    report = validate_concept_alignments(
        [_credit_fact()],
        axiom_command=[str(axiom_cli)],
        axiom_roots=[tmp_path / "rules-us"],
    )

    assert not report.valid
    assert report.checked_count == 1
    assert [error.code for error in report.errors] == ["axiom_concept_invalid"]
    assert "'valid' field must be a boolean" in report.errors[0].message


@pytest.mark.parametrize(
    "stdout, stderr, diagnostic",
    [
        (b'{"valid":true,"note":"\xff"}', b"", "UTF-8"),
        (b'{"valid":true}', b"\xff", None),
        (b"not JSON", b"bad input: \xff", "bad input: \ufffd"),
    ],
)
def test_axiom_cli_decodes_stdout_strictly_and_replaces_bad_stderr(
    stdout, stderr, diagnostic
):
    script = (
        f"import sys\nsys.stdout.buffer.write({stdout!r})\n"
        f"sys.stderr.buffer.write({stderr!r})"
    )
    report = validate_concept_alignments(
        [_credit_fact()], axiom_command=[sys.executable, "-c", script]
    )

    assert report.checked_count == 1
    if diagnostic is None:
        assert report.valid
    else:
        assert [error.code for error in report.errors] == ["axiom_concept_invalid"]
        assert diagnostic in report.errors[0].message


@pytest.mark.parametrize(
    "stdout, diagnostic",
    [
        (
            b'{"valid":true,"errors":[{"message":"missing"}],"errors":[]}',
            "repeated field 'errors'",
        ),
        (b'{"valid":false,"valid":true}', "repeated field 'valid'"),
        (b'{"valid":true,"data":[{"x":1,"x":1}]}', "repeated field 'x'"),
        (b'{"valid":true,"score":NaN}', "NaN"),
        (b'{"valid":true,"score":Infinity}', "Infinity"),
        (b'{"valid":true,"score":-Infinity}', "-Infinity"),
    ],
)
def test_axiom_rejects_repeated_fields_and_constants(tmp_path, stdout, diagnostic):
    command = _write_raw_stdout_axiom_cli(tmp_path, stdout, exit_code=0)
    report = validate_concept_alignments([_credit_fact()], axiom_command=[str(command)])

    assert report.checked_count == 1
    assert [error.code for error in report.errors] == ["axiom_concept_invalid"]
    assert diagnostic in report.errors[0].message


@pytest.mark.parametrize("too_deep", [False, True], ids=["oversized-integer", "depth"])
def test_axiom_parse_failure_allows_next_concept(tmp_path, monkeypatch, too_deep):
    stdout = (
        b'{"valid":true,"data":[]}' if too_deep else b'{"valid":' + b"9" * 5000 + b"}"
    )
    good = _credit_fact()
    bad = replace(good, measure=replace(good.measure, concept=MISSING_CTC_CONCEPT))
    command = _write_raw_stdout_axiom_cli(
        tmp_path, stdout, exit_code=0, valid_concept=AXIOM_CREDIT_CONCEPT
    )
    if too_deep:
        # The nesting depth that fails to decode depends on the platform's stack,
        # so raise the decoder's error for this response directly.
        decode = json.loads

        def loads(text, **kwargs):
            if '"data"' in text:
                raise RecursionError("maximum recursion depth exceeded")
            return decode(text, **kwargs)

        monkeypatch.setattr(json, "loads", loads)

    report = validate_concept_alignments([bad, good], axiom_command=[str(command)])

    assert report.checked_count == 2
    assert [error.code for error in report.errors] == ["axiom_concept_invalid"]
    assert report.errors[0].canonical_concept == MISSING_CTC_CONCEPT
    assert report.errors[0].message.startswith("Could not decode Axiom CLI JSON")


@pytest.mark.parametrize(
    "prefix, suffix, diagnostic",
    [
        (
            b'{"valid":true,"concept_id":',
            b"}",
            "Axiom CLI 'concept_id' field must be a string.",
        ),
        (
            b'{"valid":false,"errors":[{"message":',
            b"}]}",
            "Axiom CLI reported invalid concept.",
        ),
    ],
    ids=["concept-id", "error-message"],
)
def test_axiom_non_string_field_allows_next_concept(
    tmp_path, prefix, suffix, diagnostic
):
    good = _credit_fact()
    bad = replace(good, measure=replace(good.measure, concept=MISSING_CTC_CONCEPT))
    # Decoding and formatting hit different, platform-dependent stack limits.
    for depth in (50_000, 43_000, 1):
        nested = b"[" * depth + b"0" + b"]" * depth
        command = _write_raw_stdout_axiom_cli(
            tmp_path,
            prefix + nested + suffix,
            exit_code=0,
            valid_concept=AXIOM_CREDIT_CONCEPT,
        )
        report = validate_concept_alignments([bad, good], axiom_command=[str(command)])

        assert report.alignment_count == report.checked_count == 2
        (error,) = report.errors
        assert error.code == "axiom_concept_invalid"
        assert error.canonical_concept == MISSING_CTC_CONCEPT
        if not error.message.startswith("Could not decode Axiom CLI JSON"):
            break
    assert error.message == diagnostic


def test_validate_concept_alignments_rejects_non_object_json(tmp_path):
    scalar_cli = _write_raw_stdout_axiom_cli(tmp_path, b"true", exit_code=0)

    report = validate_concept_alignments(
        [_credit_fact()],
        axiom_command=[str(scalar_cli)],
        axiom_roots=[tmp_path / "rules-us"],
    )

    assert not report.valid
    assert report.checked_count == 1
    assert [error.code for error in report.errors] == ["axiom_concept_invalid"]


def test_validate_concept_alignments_rejects_list_json(tmp_path):
    list_cli = _write_raw_stdout_axiom_cli(tmp_path, b"[]", exit_code=0)

    report = validate_concept_alignments(
        [_credit_fact()],
        axiom_command=[str(list_cli)],
        axiom_roots=[tmp_path / "rules-us"],
    )

    assert not report.valid
    assert report.checked_count == 1
    assert [error.code for error in report.errors] == ["axiom_concept_invalid"]


def test_validate_concept_alignments_rejects_contradictory_valid_true_with_errors(
    tmp_path,
):
    axiom_cli = _write_scripted_axiom_cli(
        tmp_path,
        stdout_payload={
            "concept_id": AXIOM_CREDIT_CONCEPT,
            "valid": True,
            "errors": [{"code": "stale_review", "message": "Needs re-review."}],
        },
        exit_code=0,
    )

    report = validate_concept_alignments(
        [_credit_fact()],
        axiom_command=[str(axiom_cli)],
        axiom_roots=[tmp_path / "rules-us"],
    )

    assert not report.valid
    assert report.checked_count == 1
    assert [error.code for error in report.errors] == ["axiom_concept_invalid"]
    assert "alongside validation errors" in report.errors[0].message


@pytest.mark.parametrize("errors", [{"message": "missing"}, "missing", 1, None])
def test_validate_concept_alignments_rejects_non_list_errors_field(tmp_path, errors):
    command = _write_scripted_axiom_cli(
        tmp_path, stdout_payload={"valid": True, "errors": errors}, exit_code=0
    )
    report = validate_concept_alignments([_credit_fact()], axiom_command=[str(command)])

    assert report.checked_count == 1
    assert [error.code for error in report.errors] == ["axiom_concept_invalid"]
    assert "'errors' field must be a list" in report.errors[0].message


@pytest.mark.parametrize("payload", [{"valid": True, "errors": []}, {"valid": True}])
def test_validate_concept_alignments_accepts_absent_concept_id(tmp_path, payload):
    command = _write_scripted_axiom_cli(tmp_path, stdout_payload=payload, exit_code=0)
    report = validate_concept_alignments([_credit_fact()], axiom_command=[str(command)])

    assert report.checked_count == 1
    assert report.valid


@pytest.mark.parametrize(
    "concept_id", [MISSING_CTC_CONCEPT, None], ids=["wrong", "null"]
)
def test_validate_concept_alignments_rejects_mismatched_concept_id(
    tmp_path, concept_id
):
    axiom_cli = _write_scripted_axiom_cli(
        tmp_path,
        stdout_payload={
            "concept_id": concept_id,
            "valid": True,
            "errors": [],
        },
        exit_code=0,
    )

    report = validate_concept_alignments(
        [_credit_fact()],
        axiom_command=[str(axiom_cli)],
        axiom_roots=[tmp_path / "rules-us"],
    )

    assert not report.valid
    assert report.checked_count == 1
    assert [error.code for error in report.errors] == ["axiom_concept_invalid"]
    assert "concept_id" in report.errors[0].message


@pytest.mark.parametrize(
    "bad_timeout",
    [
        None,
        float("nan"),
        float("inf"),
        float("-inf"),
        0,
        -1,
        -1.0,
        True,
        False,
        "5",
        86_401,
        -(10**400),
        10**400,
    ],
)
def test_validate_concept_alignments_rejects_invalid_axiom_timeout(bad_timeout):
    with pytest.raises(ValueError, match="axiom_timeout"):
        validate_concept_alignments([], axiom_timeout=bad_timeout)
    with pytest.raises(ValueError, match="axiom_timeout"):
        validate_concept_alignments(
            [_credit_fact()], axiom_command=["unused"], axiom_timeout=bad_timeout
        )


def test_axiom_timeout_accepts_one_day():
    assert validate_concept_alignments([], axiom_timeout=86_400).valid


def test_validate_concept_alignments_timeout_is_not_a_success(tmp_path):
    axiom_cli = _write_sleepy_axiom_cli(tmp_path, sleep_seconds=2)

    report = validate_concept_alignments(
        [_credit_fact()],
        axiom_command=[str(axiom_cli)],
        axiom_roots=[tmp_path / "rules-us"],
        axiom_timeout=0.05,
    )

    assert report.checked_count == 0
    assert report.errors == ()
    assert [warning.code for warning in report.warnings] == ["axiom_cli_timeout"]
    assert report.valid


def test_missing_command_leaves_all_assertions_unchecked(tmp_path):
    missing = tmp_path / "nonexistent-validator"
    first = _credit_fact()
    second = replace(first, measure=replace(first.measure, concept_authority="other"))
    report = validate_concept_alignments([first, second], axiom_command=[str(missing)])

    assert report.alignment_count == 2
    assert report.checked_count == 0
    assert report.errors == ()
    assert [warning.code for warning in report.warnings] == ["axiom_cli_unavailable"]


def test_zero_exit_cannot_override_explicit_invalid_concept(tmp_path):
    command = _write_scripted_axiom_cli(
        tmp_path, stdout_payload={"valid": False, "errors": []}, exit_code=0
    )
    report = validate_concept_alignments([_credit_fact()], axiom_command=[str(command)])
    assert report.checked_count == 1
    assert not report.valid
    assert [error.code for error in report.errors] == ["axiom_concept_invalid"]


def test_validate_concept_alignments_memoizes_repeated_concept_checks(tmp_path):
    axiom_cli, call_log = _write_call_counting_axiom_cli(tmp_path)
    first = _credit_fact(
        source_record_id="irs_soi.ty2023.synthetic.indian_employment_credit.first",
    )
    second = _credit_fact(
        source_record_id="irs_soi.ty2023.synthetic.indian_employment_credit.second",
        measure=Measure(
            concept=AXIOM_CREDIT_CONCEPT,
            unit="usd",
            source_concept=SOURCE_CREDIT_CONCEPT,
            concept_relation="exact",
            concept_authority="ledger-us",
            concept_evidence_notes=(
                "A second, independently sourced assertion of the same "
                "canonical/source concept pair with different evidence."
            ),
            legal_vintage="tax_year_2023",
        ),
    )

    report = validate_concept_alignments(
        [first, second],
        axiom_command=[str(axiom_cli)],
        axiom_roots=[tmp_path / "rules-us"],
    )

    assert report.alignment_count == 2
    assert report.checked_count == 2
    assert report.valid
    assert json.loads(call_log.read_text()) == [AXIOM_CREDIT_CONCEPT]


def test_validate_concept_alignment_cli_emits_json(tmp_path, capsys):
    axiom_cli = _write_fake_axiom_cli(tmp_path)
    fact_path = tmp_path / "facts.jsonl"
    save_facts_jsonl([_credit_fact()], fact_path)

    exit_code = harness_main(
        [
            "validate-concept-alignments",
            "--input",
            str(fact_path),
            "--axiom-cli",
            str(axiom_cli),
            "--axiom-root",
            str(tmp_path / "rules-us"),
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["valid"]
    assert payload["alignment_count"] == 1
    assert payload["checked_count"] == 1
    assert payload["errors"] == []


def _write_fake_axiom_cli(tmp_path):
    axiom_cli = tmp_path / "axiom"
    axiom_cli.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env python3
            import json
            import sys

            concept_id = sys.argv[sys.argv.index("validate") + 1]
            if concept_id == {AXIOM_CREDIT_CONCEPT!r}:
                print(json.dumps({{
                    "concept_id": concept_id,
                    "concept": {{
                        "concept_id": concept_id,
                        "status": "encoded",
                    }},
                    "errors": [],
                    "valid": True,
                }}))
                raise SystemExit(0)
            print(json.dumps({{
                "concept_id": concept_id,
                "errors": [
                    {{
                        "code": "concept_not_found",
                        "message": f"Concept {{concept_id}} is not available.",
                    }}
                ],
                "valid": False,
            }}))
            raise SystemExit(1)
            """
        )
    )
    axiom_cli.chmod(0o755)
    return axiom_cli


def _write_scripted_axiom_cli(tmp_path, *, stdout_payload, exit_code, name="axiom"):
    return _write_raw_stdout_axiom_cli(
        tmp_path,
        json.dumps(stdout_payload).encode(),
        exit_code=exit_code,
        name=name,
    )


def _write_raw_stdout_axiom_cli(
    tmp_path, stdout, *, exit_code, name="axiom", valid_concept=None
):
    axiom_cli = tmp_path / name
    axiom_cli.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env python3
            import sys
            if sys.argv[sys.argv.index("validate") + 1] == {valid_concept!r}:
                print('{{"valid":true}}')
                raise SystemExit(0)
            sys.stdout.buffer.write({stdout!r})
            raise SystemExit({exit_code!r})
            """
        )
    )
    axiom_cli.chmod(0o755)
    return axiom_cli


def _write_sleepy_axiom_cli(tmp_path, *, sleep_seconds):
    axiom_cli = tmp_path / "axiom"
    axiom_cli.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env python3
            import time
            time.sleep({sleep_seconds!r})
            print('{{"valid": true, "errors": []}}')
            raise SystemExit(0)
            """
        )
    )
    axiom_cli.chmod(0o755)
    return axiom_cli


def _write_call_counting_axiom_cli(tmp_path):
    call_log = tmp_path / "axiom-calls.json"
    call_log.write_text("[]")
    axiom_cli = tmp_path / "axiom"
    axiom_cli.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env python3
            import json
            import sys

            concept_id = sys.argv[sys.argv.index("validate") + 1]
            call_log = {str(call_log)!r}
            calls = json.loads(open(call_log).read())
            calls.append(concept_id)
            open(call_log, "w").write(json.dumps(calls))
            print(json.dumps({{
                "concept_id": concept_id,
                "errors": [],
                "valid": True,
            }}))
            raise SystemExit(0)
            """
        )
    )
    axiom_cli.chmod(0o755)
    return axiom_cli, call_log
