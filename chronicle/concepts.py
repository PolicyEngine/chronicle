"""Concept-alignment validation for Chronicle facts."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Never, Sequence

from chronicle.core import AggregateFact, build_fact_key


@dataclass(frozen=True)
class ConceptAlignment:
    """One source-to-canonical concept alignment asserted by Chronicle."""

    canonical_concept: str
    source_concept: str
    relation: str
    fact_key: str
    source_record_id: str | None
    authority: str | None
    evidence_url: str | None
    evidence_notes: str | None
    legal_vintage: str | None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable alignment."""
        data = asdict(self)
        return {key: value for key, value in data.items() if value is not None}


@dataclass(frozen=True)
class ConceptAlignmentIssue:
    """One concept-alignment validation issue."""

    code: str
    message: str
    canonical_concept: str | None = None
    source_concept: str | None = None
    fact_key: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable issue."""
        data = asdict(self)
        return {key: value for key, value in data.items() if value is not None}


@dataclass(frozen=True)
class ConceptAlignmentReport:
    """Validation report for source-to-canonical concept alignments."""

    alignment_count: int
    checked_count: int
    alignments: tuple[ConceptAlignment, ...]
    errors: tuple[ConceptAlignmentIssue, ...]
    warnings: tuple[ConceptAlignmentIssue, ...] = ()

    @property
    def valid(self) -> bool:
        """Whether no validation errors were found."""
        return not self.errors

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report."""
        return {
            "valid": self.valid,
            "alignment_count": self.alignment_count,
            "checked_count": self.checked_count,
            "alignments": [alignment.to_dict() for alignment in self.alignments],
            "errors": [issue.to_dict() for issue in self.errors],
            "warnings": [issue.to_dict() for issue in self.warnings],
        }


def collect_concept_alignments(
    facts: list[AggregateFact],
) -> tuple[ConceptAlignment, ...]:
    """Collect unique source-to-canonical concept alignments from facts.

    Group by canonical_concept, source_concept, relation, authority,
    evidence_url, evidence_notes, and legal_vintage in first-seen order.
    Keep the first fact's fact_key and source_record_id for each group.
    """
    alignments, errors = _collect_concept_alignments(facts)
    if errors:
        raise ValueError(errors[0].message)
    return alignments


def _collect_concept_alignments(
    facts: list[AggregateFact],
) -> tuple[tuple[ConceptAlignment, ...], list[ConceptAlignmentIssue]]:
    alignments: dict[tuple[str | None, ...], ConceptAlignment] = {}
    errors = []
    for index, fact in enumerate(facts):
        measure = fact.measure
        if measure.source_concept is None and measure.concept_relation is None:
            continue
        field_error = _malformed_alignment_field(fact)
        if field_error:
            errors.append(
                ConceptAlignmentIssue(
                    code="malformed_concept_alignment",
                    message=f"Fact {index} field {field_error}.",
                )
            )
            continue
        if not measure.source_concept or not measure.concept_relation:
            continue
        key = (
            measure.concept,
            measure.source_concept,
            measure.concept_relation,
            measure.concept_authority,
            measure.concept_evidence_url,
            measure.concept_evidence_notes,
            measure.legal_vintage,
        )
        if key in alignments:
            continue
        alignments[key] = ConceptAlignment(
            canonical_concept=measure.concept,
            source_concept=measure.source_concept,
            relation=measure.concept_relation,
            fact_key=build_fact_key(fact),
            source_record_id=fact.source_record_id,
            authority=measure.concept_authority,
            evidence_url=measure.concept_evidence_url,
            evidence_notes=measure.concept_evidence_notes,
            legal_vintage=measure.legal_vintage,
        )
    return tuple(alignments.values()), errors


def _axiom_argument_error(value: str) -> str | None:
    if "\x00" in value:
        return "must not contain NUL"
    try:
        os.fsencode(value)
    except UnicodeEncodeError:
        return "cannot be encoded for the Axiom CLI"
    return None


def _malformed_alignment_field(fact: AggregateFact) -> str | None:
    if not isinstance(fact.measure.concept, str):
        return "measure.concept must be a string"
    if error := _axiom_argument_error(fact.measure.concept):
        return f"measure.concept {error}"
    for field in (
        "source_concept",
        "concept_relation",
        "concept_authority",
        "concept_evidence_url",
        "concept_evidence_notes",
        "legal_vintage",
    ):
        value = getattr(fact.measure, field)
        if value is not None and not isinstance(value, str):
            return f"measure.{field} must be a string if supplied"
    if fact.source_record_id is not None and not isinstance(fact.source_record_id, str):
        return "source_record_id must be a string if supplied"
    return None


DEFAULT_AXIOM_VALIDATE_TIMEOUT_SECONDS = 30.0
MAX_AXIOM_VALIDATE_TIMEOUT_SECONDS = 86_400


def validate_concept_alignments(
    facts: list[AggregateFact],
    *,
    axiom_command: Sequence[str] | None = None,
    axiom_roots: Sequence[str | Path] = (),
    axiom_timeout: float = DEFAULT_AXIOM_VALIDATE_TIMEOUT_SECONDS,
) -> ConceptAlignmentReport:
    """Validate Chronicle concept alignments against optional Axiom CLI metadata."""
    if (
        isinstance(axiom_timeout, bool)
        or not isinstance(axiom_timeout, (int, float))
        or not 0 < axiom_timeout <= MAX_AXIOM_VALIDATE_TIMEOUT_SECONDS
    ):
        raise ValueError(
            "axiom_timeout must be positive and no greater than "
            f"{MAX_AXIOM_VALIDATE_TIMEOUT_SECONDS} seconds."
        )
    for root in axiom_roots:
        if error := _axiom_argument_error(str(root)):
            raise ValueError(f"axiom_roots {error}.")
    alignments, errors = _collect_concept_alignments(facts)
    errors.extend(_alignment_metadata_errors(alignments))
    warnings: list[ConceptAlignmentIssue] = []
    checked_count = 0

    if not alignments:
        return ConceptAlignmentReport(
            alignment_count=0,
            checked_count=0,
            alignments=(),
            errors=tuple(errors),
            warnings=(),
        )

    if axiom_command is None:
        warnings.append(
            ConceptAlignmentIssue(
                code="axiom_cli_not_configured",
                message="Axiom CLI validation skipped because no command was provided.",
            )
        )
        return ConceptAlignmentReport(
            alignment_count=len(alignments),
            checked_count=checked_count,
            alignments=alignments,
            errors=tuple(errors),
            warnings=tuple(warnings),
        )

    result_cache: dict[str, dict[str, Any]] = {}
    for alignment in alignments:
        result = result_cache.get(alignment.canonical_concept)
        if result is None:
            try:
                result = _run_axiom_validate(
                    axiom_command,
                    alignment.canonical_concept,
                    axiom_roots=axiom_roots,
                    timeout=axiom_timeout,
                )
            except _AxiomValidateUnavailable as unavailable:
                warnings.append(
                    ConceptAlignmentIssue(
                        code=unavailable.code,
                        message=unavailable.message,
                        canonical_concept=alignment.canonical_concept,
                        source_concept=alignment.source_concept,
                        fact_key=alignment.fact_key,
                    )
                )
                break
            result_cache[alignment.canonical_concept] = result
        checked_count += 1
        if not result.get("valid"):
            message = _axiom_error_message(result)
            errors.append(
                ConceptAlignmentIssue(
                    code="axiom_concept_invalid",
                    message=message,
                    canonical_concept=alignment.canonical_concept,
                    source_concept=alignment.source_concept,
                    fact_key=alignment.fact_key,
                )
            )

    return ConceptAlignmentReport(
        alignment_count=len(alignments),
        checked_count=checked_count,
        alignments=alignments,
        errors=tuple(errors),
        warnings=tuple(warnings),
    )


def _alignment_metadata_errors(
    alignments: tuple[ConceptAlignment, ...],
) -> tuple[ConceptAlignmentIssue, ...]:
    errors = []
    for alignment in alignments:
        if alignment.relation == "exact" and not (
            alignment.evidence_url or alignment.evidence_notes
        ):
            errors.append(
                ConceptAlignmentIssue(
                    code="missing_concept_evidence",
                    message="Exact source-to-canonical concept alignments need evidence.",
                    canonical_concept=alignment.canonical_concept,
                    source_concept=alignment.source_concept,
                    fact_key=alignment.fact_key,
                )
            )
    return tuple(errors)


class _AxiomValidateUnavailable(Exception):
    """Raised when the Axiom CLI could not be invoked or timed out."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _run_axiom_validate(
    axiom_command: Sequence[str],
    concept_id: str,
    *,
    axiom_roots: Sequence[str | Path],
    timeout: float = DEFAULT_AXIOM_VALIDATE_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Run the Axiom CLI's concept-validate protocol for one concept.

    Returns a dict report (a synthesized invalid report if the CLI's
    response is malformed, contradictory, or for the wrong concept) or
    raises ``_AxiomValidateUnavailable`` if the CLI could not be run at
    all. Never treats an unavailable/timed-out run as a valid concept.
    """
    command = [
        *axiom_command,
        "concepts",
        "validate",
        concept_id,
        "--json",
    ]
    for root in axiom_roots:
        command.extend(["--root", str(root)])
    try:
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise _AxiomValidateUnavailable(
            code="axiom_cli_timeout",
            message=f"Axiom CLI validation timed out after {timeout:g}s.",
        ) from None
    except OSError as error:
        raise _AxiomValidateUnavailable(
            code="axiom_cli_unavailable",
            message=f"Axiom CLI validation skipped because command failed to run: {error}",
        ) from None
    try:
        payload = json.loads(
            completed.stdout.decode("utf-8"),
            object_pairs_hook=_axiom_json_object,
            parse_constant=_reject_axiom_json_constant,
        )
    except UnicodeDecodeError:
        return _invalid_axiom_result(
            "invalid_axiom_cli_output",
            "Axiom CLI stdout is not valid UTF-8.",
        )
    except json.JSONDecodeError:
        return _invalid_axiom_result(
            "invalid_axiom_cli_output",
            completed.stderr.decode("utf-8", errors="replace").strip()
            or "Axiom CLI did not emit JSON.",
        )
    except (ValueError, RecursionError) as error:
        return _invalid_axiom_result(
            "invalid_axiom_cli_output",
            f"Could not decode Axiom CLI JSON ({error}).",
        )
    if not isinstance(payload, dict):
        return _invalid_axiom_result(
            "invalid_axiom_cli_output",
            "Axiom CLI emitted non-object JSON.",
        )
    return _resolve_axiom_result(payload, concept_id, completed.returncode)


def _axiom_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"repeated field {name!r}")
        result[name] = value
    return result


def _reject_axiom_json_constant(token: str) -> Never:
    raise ValueError(f"invalid JSON constant {token}")


def _invalid_axiom_result(code: str, message: str) -> dict[str, Any]:
    return {
        "valid": False,
        "errors": [{"code": code, "message": message}],
    }


def _resolve_axiom_result(
    payload: dict[str, Any],
    concept_id: str,
    returncode: int,
) -> dict[str, Any]:
    """Apply strict boolean/exit-status checks to a parsed Axiom CLI response."""
    response_concept_id = payload.get("concept_id", concept_id)
    if not isinstance(response_concept_id, str):
        return _invalid_axiom_result(
            "invalid_axiom_cli_output",
            "Axiom CLI 'concept_id' field must be a string.",
        )
    if response_concept_id != concept_id:
        return _invalid_axiom_result(
            "axiom_cli_concept_mismatch",
            f"Axiom CLI response concept_id {response_concept_id!r} does not "
            f"match the requested concept {concept_id!r}.",
        )

    valid_field = payload.get("valid")
    if valid_field is not True and valid_field is not False:
        return _invalid_axiom_result(
            "invalid_axiom_cli_output",
            "Axiom CLI 'valid' field must be a boolean.",
        )

    errors_field = payload.get("errors", [])
    if not isinstance(errors_field, list):
        return _invalid_axiom_result(
            "invalid_axiom_cli_output",
            "Axiom CLI 'errors' field must be a list.",
        )

    if valid_field and errors_field:
        return _invalid_axiom_result(
            "axiom_cli_contradictory_response",
            "Axiom CLI reported valid=true alongside validation errors.",
        )
    if valid_field and returncode != 0:
        return _invalid_axiom_result(
            "axiom_cli_exit_mismatch",
            f"Axiom CLI exited {returncode} but reported valid=true; "
            "treating the concept as invalid.",
        )
    return payload


def _axiom_error_message(result: dict[str, Any]) -> str:
    errors = result.get("errors")
    if isinstance(errors, list) and errors:
        first = errors[0]
        if isinstance(first, dict):
            message = first.get("message")
            if isinstance(message, str) and message:
                return message
    return "Axiom CLI reported invalid concept."
