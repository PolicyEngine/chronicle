# Concept-alignment report semantics

`validate_concept_alignments` in `chronicle/concepts.py` checks local evidence
and optionally asks Axiom to validate each canonical concept.

## Alignment identity

`alignment_count` counts distinct combinations of `canonical_concept`,
`source_concept`, `relation`, `authority`, `evidence_url`, `evidence_notes`
and `legal_vintage`. Alignments appear in first-seen order. Each keeps the
first well-formed fact's `fact_key` and `source_record_id` for provenance.

Rows that repeat a measure share one alignment. Measures with different
authority or evidence stay separate, so an exact alignment without evidence
still produces `missing_concept_evidence` even if another measure supplies it.

Chronicle skips rows with neither a source concept nor a relation. Otherwise
the canonical concept must be a string that contains no NUL characters and
can be encoded as a command-line argument with `os.fsencode`. Other supplied
alignment fields must be strings. A malformed field produces
`malformed_concept_alignment` with the field name. Chronicle skips that row
and checks the remaining facts. A well-formed row with a missing or empty
source concept or relation contributes no alignment.

## `checked_count` and Axiom-CLI memoization

`checked_count` counts alignments that received a result, including failures
and cached results. Chronicle runs the CLI at most once per canonical concept
reached before checking stops. Two distinct alignments for one concept can
therefore count as two checks from a single invocation. The cache lasts for
one call to `validate_concept_alignments`.

## What counts as a successful Axiom check

The process must exit 0 and write a UTF-8 JSON object to stdout.

- Field names must be unique within each object, including nested objects.
- `NaN`, `Infinity` and `-Infinity` are invalid JSON tokens.
- `valid` must be the boolean `true`.
- `concept_id` may be absent. If supplied, it must be a string matching the
  requested ID.
- `errors` may be absent. If supplied, it must be an empty list.
- An explicit `null` fails either optional field's check.

A completed check that fails any condition produces `axiom_concept_invalid`.
This includes responses that exceed the decoder's integer or nesting limits.
Chronicle counts the check and continues with the next concept. It reports a
non-string `concept_id` without printing its value. When Axiom reports an
invalid concept, Chronicle uses the first error's `message` if it is a nonempty
string. Otherwise it uses “Axiom CLI reported invalid concept.” It replaces
undecodable bytes in stderr diagnostics.

The per-process `axiom_timeout` defaults to 30 seconds. It must be a positive
`int` or `float` no greater than 86,400 seconds (one day). A boolean or other
invalid timeout raises `ValueError` before collection. The same applies if any
`axiom_roots` path contains NUL or cannot be encoded with `os.fsencode`.
A timeout (`axiom_cli_timeout`) or launch failure
(`axiom_cli_unavailable`) issues a warning and leaves that alignment and all
later ones unchecked. Warnings alone leave the report valid. Suites and
bundles with `--require-axiom-validation` fail if any alignment is unchecked.

## Axiom Rules Engine CLI

TheAxiomFoundation/axiom-rules-engine ships the [`axiom` entry point](https://github.com/TheAxiomFoundation/axiom-rules-engine/blob/944d931c54379688e79e4cfd8c8eb1837d9af74e/python/pyproject.toml#L8-L10).
Its [concept commands](https://github.com/TheAxiomFoundation/axiom-rules-engine/blob/944d931c54379688e79e4cfd8c8eb1837d9af74e/python/axiom_rules_engine/cli.py#L133-L147)
include [this validation command](https://github.com/TheAxiomFoundation/axiom-rules-engine/blob/944d931c54379688e79e4cfd8c8eb1837d9af74e/README.md#L266).

```bash
axiom concepts validate us:statutes/26/62#adjusted_gross_income --root /path/to/rulespec-us --json
```

Chronicle passes each `--axiom-root` through as [`--root`](https://github.com/TheAxiomFoundation/axiom-rules-engine/blob/944d931c54379688e79e4cfd8c8eb1837d9af74e/python/axiom_rules_engine/cli.py#L103-L117).
Supply at least one. Each must be the [absolute, unaliased path to a real directory named `rulespec-<country>`](https://github.com/TheAxiomFoundation/axiom-rules-engine/blob/944d931c54379688e79e4cfd8c8eb1837d9af74e/python/axiom_rules_engine/concepts.py#L259-L297).
The CLI [writes the result and exits 0 or 1](https://github.com/TheAxiomFoundation/axiom-rules-engine/blob/944d931c54379688e79e4cfd8c8eb1837d9af74e/python/axiom_rules_engine/cli.py#L57-L67).
Its [JSON payload](https://github.com/TheAxiomFoundation/axiom-rules-engine/blob/944d931c54379688e79e4cfd8c8eb1837d9af74e/python/axiom_rules_engine/concepts.py#L85-L107)
includes `concept_id`, boolean `valid` and an `errors` list.

Chronicle's tests use fake executables to exercise the command, response
handling, timeouts and caching. They do not run the installed Rules Engine
against a RuleSpec checkout.
