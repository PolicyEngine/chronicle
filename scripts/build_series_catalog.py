#!/usr/bin/env python3
"""Build ledger/series_catalog.json — the canonical series registry.

The observation file records facts; this catalog records the SERIES those
facts belong to, one row per (concept, geography level/id/vintage, entity
name/role) identity — the same identity dimensions the fact ADR uses,
including the geography boundary vintage — keyed by a UUID that is minted
exactly once. Consumers (Thesis's docket, bill mappers, permalink surfaces)
refer to series by catalog UUID or concept and never mint parallel
identities.

UUID authority is NOT this file: it is the append-only minting ledger at
``ledger/series_uuid_registry.jsonl``. Every binding the catalog has ever
shipped is a line there; the builder inherits UUIDs from the registry (then
from the existing catalog row for identities the registry has not met), and
appends a mint line for every new identity it binds. The catalog embeds the
registry digest (``uuid_registry_sha256``), ``--check`` verifies that every
catalog row agrees with its registry binding, and the registry itself may
only grow:

* in a git checkout, the working-tree registry must extend the HEAD blob
  byte-for-byte (checked on every build and ``--check``);
* in CI, ``--verify-registry-append-only BASE_FILE`` proves the PR keeps the
  base branch's registry as an exact byte prefix;
* an identity may change or lose its UUID only through an explicit
  ``--allow-remint --remint-note "..."`` run, which appends chained
  supersede/retire lines so every identity change is a reviewable event,
  never a silent regeneration. UUIDs are never reused by ordinary mints;
  the one sanctioned reuse is a retire + ``succeeds`` pair (placeholder
  enrichment). Catalog rows and live bindings are kept in bijection —
  same identity, same UUID, both directions — so re-keying or swapping
  identities cannot pass ``--check``.

Wholesale remints therefore fail ``--check`` twice over: the reminted
catalog disagrees with the committed registry, and any registry rewrite
breaks the append-only prefix.

Family derivation replaces period segments of ``source_record_id`` and
``measure.concept`` with ``{P}``. A dotted segment is treated as a period
segment only when it denotes the row's own declared period: either it is a
direct spelling of that period (``period_token_variants``), or it parses as
a calendar window (``fy2026``, ``2026-05``, ``2026_05_02``, ``may_2026``,
``february_to_april_2026``, ``q1_2026``, ``week_ending_2026_05_02``,
``after_mpc_june_2026``) that overlaps the row's period. Date-shaped
segments that do NOT match the row's period — a disjoint window, or an
impossible token like ``2026_13`` — are never stripped: they stay in the
identity and are reported in ``suspect_segments`` for curation. No strip
is invisible either way: every distinct stripped spelling is published in
``stripped_segments``, because a statute, cohort, or edition label that
happens to spell the row's own period is mechanically indistinguishable
from a period label — the audit list is where a curator catches that. The
test suite checks every strip against a curated map of reviewed decisions
(``stripped_segment_review_problems``). A decision covers one identifier
field of one concept in one ``strip_shape``: the field's family pattern
with each ``{P}`` written ``{P:<template>}``, so it fixes every kept
segment, where each stripped segment sits, and how it is spelled up to
the digits and month words ``period_spelling_template`` normalizes. A
strip that only continues a reviewed decision (same concept, same field,
same shape, a direct spelling of its own row's period) passes, so the
next weekly or monthly print does not re-open a question already
answered. Every other strip still needs a curator, including an
already-approved spelling template that turns up in a new field or
position. A malformed period (month 13, an impossible week date) is a
hard error, so corrupt metadata can never manufacture strippable
tokens.

Aliases are curated identity statements, not derived data. Observed concept
spellings of one identity become aliases automatically; everything else in
``aliases`` is hand curation and persists across regeneration. Source
labels (``measure.source_concept``) are provenance, recorded per row in
``source_concepts``, and never drive identity inheritance — a source label
may name a different series entirely (a derived share can cite its base
series). Generator versions < 3 mixed source labels into ``aliases``;
purging them (and re-adding the few that are genuine identity statements)
was a one-time curated migration of the committed catalog, reviewed line by
line in the generator-v3 change.

Alias/concept inheritance is scoped to the SAME (geography, entity): a name
match can heal a rename within one dimension slice but can never move a
UUID across geographies or entities. The one documented exception is
docket-placeholder enrichment: a docket-only row (no observations; entity
unknown; geography absent or matching on level/id, with no contradicting
declared vintage) may be claimed by the first observed rows of that
series, which upgrade it in place, keep its UUID, and record the move as
a retire + ``succeeds`` event pair.

Curated merges (two committed rows that are the same series) are performed
by hand: delete the absorbed row, add its concept to the survivor's
``aliases``, regenerate with ``--allow-remint --remint-note``; the absorbed
identity's observations inherit the survivor's UUID and the registry gains
a retire line for the absorbed binding (its old UUID goes dormant with
it).

Curated entity folds cover the one merge that recipe cannot express: two
committed lineages of one series whose rows carry different entities (a
hand-recorded early row and a resolver row written with the default
``economy/aggregate``). Alias inheritance never crosses an entity slice, so
regeneration would restore the split. The seed at
``ledger/seeds/entity_folds.json`` (``chronicle_entity_folds_v1``) lists
folds as (concept, geography, absorbed_entity, survivor_entity,
absorbed_names, note), optionally marked ``undone``. Before identities are
grouped, every current row of that concept and geography carrying the
absorbed entity and spelled by one of the absorbed names is read as carrying
the survivor entity; the observation file itself is never changed. The absorbed row's
curated names join the survivor's ``aliases``, its live binding is retired
with the ``--remint-note``, and the survivor keeps its UUID. The catalog
commits to the seed as ``entity_folds_sha256`` (absent when there is no
seed). Once a committed catalog declares it, regenerating without the seed
is a hard error, because it would silently split the folded lineages again.
Any change to the seed (a new fold, a retargeted survivor, an undone fold)
is an identity change: it needs ``--allow-remint --remint-note`` even when
it plans no registry event, because it moves observations between
lineages. (The comparison is with the committed catalog's
``entity_folds_sha256``; like every generated artifact, that header is
trusted not to be hand-edited.) Undo a fold by marking it ``undone: true``;
deleting the entry is refused while git HEAD still holds it. An undone fold
stops folding, its absorbed identity revives with its original UUID, rows
spelled by the names it had absorbed by earlier same-dimension merges rejoin
it, and the fold's ``absorbed_names`` move back off the survivor. Only an
undone fold's absorbed identity can be rejoined this way, and no UUID
crosses entities. Each fold declares ``absorbed_names``, the absorbed row's
concept and aliases, checked for equality against that row while it is
committed: folding matches only those spellings, so a spelling only the
survivor holds never pulls an absorbed-entity row across. A fold that
matches no current row is inert rather than an error, so a correction that
supersedes absorbed rows never makes the fold itself fail. A fold must name
an absorbed identity the registry has bound and a survivor the committed
catalog holds, so a mistyped fold is refused instead of ignored.

Inputs are pinned: the observation JSONL (``observations_sha256``), the
committed docket seed at ``ledger/seeds/thesis_docket_series.json``
(``docket_seed_sha256``) — a MISSING seed is a hard error, never a silent
shrink — and the UUID registry (``uuid_registry_sha256``). Bare ``--check``
uses the committed inputs, so CI needs no external files.

Idempotent: same inputs + same registry + same existing catalog ->
byte-identical output and an unchanged registry. Unit or cadence conflicts
within one identity are a hard error, never a silent modal pick. UUIDs must
be canonical lowercase UUIDv4 text, and uniqueness is enforced on the
parsed 128-bit value, not the string spelling.
"""

from __future__ import annotations

import argparse
import calendar
import datetime as dt
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import unicodedata
import uuid as uuid_module
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
OBSERVATIONS = ROOT / "ledger" / "official_observations.jsonl"
CATALOG = ROOT / "ledger" / "series_catalog.json"
DOCKET_SEED = ROOT / "ledger" / "seeds" / "thesis_docket_series.json"
UUID_REGISTRY = ROOT / "ledger" / "series_uuid_registry.jsonl"
IDENTITY_ANCHOR = (
    ROOT / "tests" / "fixtures" / "series_catalog" / "identity_anchor.json"
)
ENTITY_FOLDS = ROOT / "ledger" / "seeds" / "entity_folds.json"
ENTITY_FOLDS_SCHEMA = "chronicle_entity_folds_v1"
ENTITY_FOLD_FIELDS = (
    "concept", "geography", "absorbed_entity", "survivor_entity",
    "absorbed_names", "note",
)

GENERATOR_VERSION = 3

MONTHS_FULL = [
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
]
# Exactly twelve, indexable by month-1. "sept" is an accepted alternate
# spelling for parsing only — generator v2 kept it inside this list, which
# silently shifted the derived abbreviations for October-December.
MONTHS_ABBREV = [
    "jan", "feb", "mar", "apr", "may", "jun",
    "jul", "aug", "sep", "oct", "nov", "dec",
]
_MONTH_NUM: dict[str, int] = {}
for _i, _name in enumerate(MONTHS_FULL):
    _MONTH_NUM[_name] = _i + 1
    _MONTH_NUM[MONTHS_ABBREV[_i]] = _i + 1
_MONTH_NUM["sept"] = 9
_MONTH_ALT = "|".join(sorted(_MONTH_NUM, key=len, reverse=True))

# Docket cadence words -> ledger period types.
CADENCE_TO_PERIOD_TYPE = {
    "weekly": "week_ending",
    "monthly": "month",
    "quarterly": "quarter",
    "annual": "year",
    "fiscal_year": "fiscal_year",
}

# ISO country codes as used by observed non-US rows; US uses the Census id.
COUNTRY_GEOGRAPHY = {
    "US": {"level": "country", "id": "0100000US", "name": "United States"},
    "CA": {"level": "country", "id": "CA", "name": None},
    "GB": {"level": "country", "id": "GB", "name": None},
    "AU": {"level": "country", "id": "AU", "name": None},
    "JP": {"level": "country", "id": "JP", "name": None},
    "BE": {"level": "country", "id": "BE", "name": None},
}

# Wide enough to flag plausible-but-out-of-window years (1899_13,
# 2999_13, 3000_13) without tripping on catalog table ids like 0434.
_YEAR_HINT = re.compile(r"(?:1[89]\d{2}|2\d{3}|30\d{2})")

# Calendar tokens are only meaningful in a sane modern window; anything
# outside neither strips nor crashes date arithmetic (fy0000, 0000_01,
# week_ending_0001_01_01 were previously accepted or raised).
_YEAR_MIN, _YEAR_MAX = 1900, 2999


def _valid_year(year: int) -> bool:
    return _YEAR_MIN <= year <= _YEAR_MAX

_FY_RE = re.compile(r"fy(\d{4})")
_NUMERIC_DATE_RE = re.compile(r"(\d{4})[-_](\d{2})(?:[-_](\d{2}))?")
_MONTH_NAME_RE = re.compile(r"(%s)_(\d{4})" % _MONTH_ALT)
_MONTH_RANGE_RE = re.compile(r"(%s)_to_(%s)_(\d{4})" % (_MONTH_ALT, _MONTH_ALT))
_QUARTER_RE = re.compile(r"q([1-4])_(\d{4})|(\d{4})_q([1-4])")
_WEEK_RE = re.compile(r"week_(?:ending_)?(\d{4})[-_](\d{2})[-_](\d{2})")
_TOKEN_SHAPES = (
    _FY_RE, _NUMERIC_DATE_RE, _MONTH_NAME_RE, _MONTH_RANGE_RE, _QUARTER_RE,
    _WEEK_RE,
)


def _period_shaped(segment: str) -> bool:
    """Whether a segment merely LOOKS like a period token (any grammar
    shape), regardless of whether it denotes a real in-window date.
    Mirrors the parser's ``after_<words>_`` qualifier stripping so
    qualified out-of-window noise is flagged too."""
    if segment.startswith("after_"):
        rest = segment[len("after_"):]
        while rest:
            if any(shape.fullmatch(rest) for shape in _TOKEN_SHAPES):
                return True
            if "_" not in rest:
                return False
            rest = rest.split("_", 1)[1]
        return False
    return any(shape.fullmatch(segment) for shape in _TOKEN_SHAPES)


def _month_span(year: int, month: int) -> tuple[dt.date, dt.date] | None:
    if not _valid_year(year) or not 1 <= month <= 12:
        return None
    last = calendar.monthrange(year, month)[1]
    return dt.date(year, month, 1), dt.date(year, month, last)


def _day(year: int, month: int, day: int) -> dt.date | None:
    if not _valid_year(year):
        return None
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def parse_period_token(segment: str) -> tuple | None:
    """Parse one dotted segment as a period token.

    Returns ``("fiscal_year", year)`` or ``("span", (start, end))`` with
    inclusive ``datetime.date`` bounds, or ``None`` when the segment is not
    a well-formed period token. ``after_``-qualified compounds
    (``after_june_2026``, ``after_mpc_june_2026``) parse as their base
    token. Date-shaped strings that denote no real window — ``2026_13``,
    ``2026-02-30`` — return ``None``.

    >>> parse_period_token("fy2026")
    ('fiscal_year', 2026)
    >>> parse_period_token("2026_05")
    ('span', (datetime.date(2026, 5, 1), datetime.date(2026, 5, 31)))
    >>> parse_period_token("after_mpc_june_2026")
    ('span', (datetime.date(2026, 6, 1), datetime.date(2026, 6, 30)))
    >>> parse_period_token("week_ending_2026_06_06")
    ('span', (datetime.date(2026, 5, 31), datetime.date(2026, 6, 6)))
    >>> parse_period_token("2026_13") is None
    True
    >>> parse_period_token("m3") is None
    True
    """
    if segment.startswith("after_"):
        rest = segment[len("after_"):]
        while rest:
            parsed = parse_period_token(rest)
            if parsed is not None:
                return parsed
            if "_" not in rest:
                return None
            rest = rest.split("_", 1)[1]
        return None
    m = _FY_RE.fullmatch(segment)
    if m:
        year = int(m.group(1))
        return ("fiscal_year", year) if _valid_year(year) else None
    m = _WEEK_RE.fullmatch(segment)
    if m:
        end = _day(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if end is None:
            return None
        return ("span", (end - dt.timedelta(days=6), end))
    m = _NUMERIC_DATE_RE.fullmatch(segment)
    if m:
        year, month = int(m.group(1)), int(m.group(2))
        if m.group(3) is None:
            span = _month_span(year, month)
            return ("span", span) if span else None
        day = _day(year, month, int(m.group(3)))
        return ("span", (day, day)) if day else None
    m = _MONTH_RANGE_RE.fullmatch(segment)
    if m:
        first, last = _MONTH_NUM[m.group(1)], _MONTH_NUM[m.group(2)]
        year = int(m.group(3))
        if first > last or not _valid_year(year):
            return None
        start = dt.date(year, first, 1)
        end = _month_span(year, last)[1]
        return ("span", (start, end))
    m = _MONTH_NAME_RE.fullmatch(segment)
    if m:
        span = _month_span(int(m.group(2)), _MONTH_NUM[m.group(1)])
        return ("span", span) if span else None
    m = _QUARTER_RE.fullmatch(segment)
    if m:
        quarter = int(m.group(1) or m.group(4))
        year = int(m.group(2) or m.group(3))
        if not _valid_year(year):
            return None
        start = dt.date(year, 3 * quarter - 2, 1)
        end = _month_span(year, 3 * quarter)[1]
        return ("span", (start, end))
    return None


def is_period_segment(segment: str) -> bool:
    """Whether one dotted segment parses as a real period token.

    >>> [is_period_segment(s) for s in (
    ...     "2026_05", "2026-05", "feb_2026", "week_ending_2026_06_06",
    ...     "after_june_2026", "after_mpc_june_2026", "2026_06_18",
    ...     "february_to_april_2026", "week_2026-06-13", "fy2026", "2026_q2",
    ... )]
    [True, True, True, True, True, True, True, True, True, True, True]
    >>> [is_period_segment(s) for s in (
    ...     "36-10-0434-01", "g17", "adv44x72", "j5ii", "m3", "2026_13",
    ...     "first_print", "third_estimate", "original_submission",
    ...     "total_nonfarm_payroll_change", "australia",
    ... )]
    [False, False, False, False, False, False, False, False, False, False, False]
    """
    return parse_period_token(segment) is not None


_MONTH_WORD_RE = re.compile(r"(?<![a-z])(%s)(?![a-z])" % _MONTH_ALT)


def period_spelling_template(segment: str) -> str:
    """The way a period spelling is written, with its calendar values
    abstracted: every digit becomes ``9`` and every month word, full or
    abbreviated, ``<month>`` ("may" is both, so the two styles cannot be
    told apart for every month), wherever they occur, qualifiers included
    (``after_2024_mpc_june_2026`` and ``after_2025_mpc_may_2026`` share a
    template). Separators and other literal words (``week_``, ``ending_``,
    ``after_``, ``mpc_``, ``fy``, ``q``, ``_to_``) are kept. So two
    spellings share a template exactly when they agree after that
    normalization, whatever period they name. Templates fill the slots of
    a ``strip_shape``; a concept's identifier field in one shape is the
    unit a curator reviews in ``stripped_segment_review_problems``.

    >>> period_spelling_template("week_2026-08-29")
    'week_9999-99-99'
    >>> period_spelling_template("week_2026_06_13")
    'week_9999_99_99'
    >>> sorted({period_spelling_template(s) for s in (
    ...     "may_2026", "june_2026", "jun_2026", "sept_2026")})
    ['<month>_9999']
    >>> period_spelling_template("after_mpc_june_2026")
    'after_mpc_<month>_9999'
    >>> period_spelling_template("february_to_april_2026")
    '<month>_to_<month>_9999'
    >>> [period_spelling_template(s) for s in ("fy2024", "2026_q2", "2026")]
    ['fy9999', '9999_q9', '9999']
    """
    return re.sub(r"\d", "9", _MONTH_WORD_RE.sub("<month>", segment))


# The identifier fields whose period segments are stripped, named by their
# path in an observation row.
IDENTIFIER_FIELDS = ("measure.concept", "source_record_id")


def strip_shape(identifier: str, period: dict | None = None) -> str:
    """``family_pattern`` with each ``{P}`` written ``{P:<template>}``, the
    ``period_spelling_template`` of the segment it replaced.

    Two identifiers share a shape exactly when they have the same kept
    segments, stripped slots in the same positions, and the same
    normalized template in each slot: they differ only in what the
    template abstracts (digits, and month words, full or abbreviated, also
    inside a slot's qualifier). One concept's shape in one identifier field
    is the unit a curator reviews in ``stripped_segment_review_problems``. Literal ``{P}`` and
    ``{P:...}`` segments are reserved (``_reserved_segment_problem``), so a
    shape never confuses a kept segment with a stripped one.

    >>> strip_shape("abs.cpi.all_groups.yoy.2026_08.first_print",
    ...             {"type": "month", "value": "2026-08"})
    'abs.cpi.all_groups.yoy.{P:9999_99}.first_print'
    >>> strip_shape("abs.cpi.2026_09.all_groups.yoy",
    ...             {"type": "month", "value": "2026-09"})
    'abs.cpi.{P:9999_99}.all_groups.yoy'
    >>> strip_shape("boe.bank_rate.after_mpc_june_2026",
    ...             {"type": "month", "value": "2026-06"})
    'boe.bank_rate.{P:after_mpc_<month>_9999}'
    >>> strip_shape("agency.rate.2025_12", {"type": "month", "value": "2026-06"})
    'agency.rate.2025_12'
    """
    return _strip_shape(classify_segments(identifier, period))


def _strip_shape(classified: list[tuple[str, str]]) -> str:
    return ".".join(
        segment if kind == "kept"
        else "{P:%s}" % period_spelling_template(segment)
        for segment, kind in classified
    )


def shape_slot_templates(shape: str) -> list[str]:
    """The spelling templates of a ``strip_shape``'s stripped slots, in order.

    >>> shape_slot_templates("x.{P:9999_99}.y.{P:<month>_9999}.first_print")
    ['9999_99', '<month>_9999']
    """
    return [
        segment[len("{P:"):-1]
        for segment in shape.split(".")
        if segment.startswith("{P:") and segment.endswith("}")
    ]


def period_token_variants(period: dict) -> set[str]:
    """Every direct spelling of ``period`` that may appear as an id segment."""
    ptype, value = period.get("type"), period.get("value")
    tokens: set[str] = set()
    if value is None:
        return tokens
    value = str(value)
    if ptype == "fiscal_year":
        if value.isdigit() and _valid_year(int(value)):
            tokens.add(f"fy{value}")
    elif ptype in ("year", "calendar_year", "tax_year"):
        # Bare years are deliberately not in the token grammar (too
        # collision-prone to strip by shape), but a segment spelling the
        # row's OWN annual period is a direct variant and must strip, or
        # year-suffixed annual ids split into per-year identities.
        if value.isdigit() and _valid_year(int(value)):
            tokens.add(value)
    elif ptype == "month":
        m = re.fullmatch(r"(\d{4})-(\d{2})", value)
        if m:
            year, month = m.group(1), int(m.group(2))
            if not 1 <= month <= 12:
                return tokens
            tokens.update({f"{year}-{month:02d}", f"{year}_{month:02d}"})
            tokens.add(f"{MONTHS_FULL[month - 1]}_{year}")
            tokens.add(f"{MONTHS_ABBREV[month - 1]}_{year}")
    elif ptype == "quarter":
        m = re.fullmatch(r"(\d{4})-(\d{2})", value)
        if m:
            year, month = m.group(1), int(m.group(2))
            if not 1 <= month <= 12:
                return tokens
            quarter = (month - 1) // 3 + 1
            tokens.update({f"q{quarter}_{year}", f"{year}_q{quarter}"})
    elif ptype == "week_ending":
        iso = value
        tokens.update({
            f"week_{iso}", f"week_{iso.replace('-', '_')}",
            f"week_ending_{iso}", f"week_ending_{iso.replace('-', '_')}",
        })
    return tokens


def period_descriptor(period: dict | None) -> tuple | None:
    """The row period as a comparable descriptor (same shapes as tokens)."""
    if not period:
        return None
    ptype = period.get("type")
    value = period.get("value")
    if value is None:
        return None
    value = str(value)
    if ptype == "fiscal_year":
        if value.isdigit() and _valid_year(int(value)):
            return ("fiscal_year", int(value))
        return None
    if ptype == "month":
        m = re.fullmatch(r"(\d{4})-(\d{2})", value)
        if m:
            span = _month_span(int(m.group(1)), int(m.group(2)))
            return ("span", span) if span else None
        return None
    if ptype == "quarter":
        m = re.fullmatch(r"(\d{4})-(\d{2})", value)
        if m:
            year, month = int(m.group(1)), int(m.group(2))
            if not _valid_year(year) or not 1 <= month <= 12:
                return None
            quarter = (month - 1) // 3 + 1
            start = dt.date(year, 3 * quarter - 2, 1)
            return ("span", (start, _month_span(year, 3 * quarter)[1]))
        return None
    if ptype == "week_ending":
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value)
        if m:
            end = _day(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if end is None:
                return None
            return ("span", (end - dt.timedelta(days=6), end))
        return None
    if ptype in ("year", "calendar_year"):
        if value.isdigit() and _valid_year(int(value)):
            year = int(value)
            return ("year", year, (dt.date(year, 1, 1), dt.date(year, 12, 31)))
        return None
    if ptype == "tax_year":
        # Jurisdiction-dependent bounds (UK April-to-April vs US calendar):
        # no calendar window is assumed, so only direct spellings of the
        # row's own year strip; every other date-shaped segment stays and
        # is flagged.
        if value.isdigit() and _valid_year(int(value)):
            return ("tax_year", int(value))
        return None
    return None


def _matches_period(token: tuple, period_desc: tuple) -> bool:
    """Whether a parsed token denotes the row's own period.

    Sub-year windows compare by calendar overlap. Year-grained labels
    (fiscal, tax, calendar) agree only by NUMBER and only against
    year-grained periods: fiscal calendars differ by jurisdiction (US
    October-September, UK/AU April and July starts), so no calendar span
    is ever assumed for an fy token — on month/quarter/week rows fiscal
    labels stay in the identity and are flagged for curation.
    """
    if period_desc[0] == "tax_year":
        return False
    if token[0] == "fiscal_year":
        if period_desc[0] in ("fiscal_year", "year"):
            return token[1] == period_desc[1]
        return False
    if period_desc[0] == "fiscal_year":
        return False
    b = period_desc[2] if period_desc[0] == "year" else period_desc[1]
    a = token[1]
    return a[0] <= b[1] and b[0] <= a[1]


def family_pattern(identifier: str, period: dict | None = None) -> str:
    """Replace segments denoting the row's own period with ``{P}``.

    A segment is stripped only when it is a direct spelling of the row
    period or parses to a calendar window overlapping it. Date-shaped
    segments disjoint from the row period survive (and are flagged by
    ``suspect_segments``), so a statute year, cohort, or edition can never
    be silently deleted from an identity.

    >>> family_pattern("bls.eci.private_wages_salaries_qoq.2026_q2.first_print",
    ...                {"type": "quarter", "value": "2026-04"})
    'bls.eci.private_wages_salaries_qoq.{P}.first_print'
    >>> family_pattern("census.m3.durable_goods_new_orders_mom.2026_06",
    ...                {"type": "month", "value": "2026-06"})
    'census.m3.durable_goods_new_orders_mom.{P}'
    >>> family_pattern("boe.bank_rate.after_mpc_june_2026",
    ...                {"type": "month", "value": "2026-06"})
    'boe.bank_rate.{P}'
    >>> family_pattern("dol.eta.initial_claims.sa.week_ending_2026_06_06",
    ...                {"type": "month", "value": "2026-06"})
    'dol.eta.initial_claims.sa.{P}'
    >>> family_pattern("agency.rate.2025_12", {"type": "month", "value": "2026-06"})
    'agency.rate.2025_12'
    >>> family_pattern("abs.cpi.all_groups.yoy", {"type": "month", "value": "2026-05"})
    'abs.cpi.all_groups.yoy'
    """
    return ".".join(
        "{P}" if kind in ("derived", "overlap") else segment
        for segment, kind in classify_segments(identifier, period)
    )


def classify_segments(
    identifier: str, period: dict | None = None
) -> list[tuple[str, str]]:
    """Classify each dotted segment: ``derived``, ``overlap``, or ``kept``.

    ``derived`` segments are direct spellings of the row period;
    ``overlap`` segments parse to a calendar window overlapping it (these
    strip too, but are additionally reported in the catalog's
    ``overlap_stripped_segments`` audit list — a table, statute, cohort, or
    edition label that happens to spell a window overlapping the row's own
    period is mechanically indistinguishable from a period label, so every
    such strip stays visible for curation); everything else is ``kept``.
    """
    derived = period_token_variants(period or {})
    period_desc = period_descriptor(period)
    classified: list[tuple[str, str]] = []
    for segment in identifier.split("."):
        if segment in derived:
            classified.append((segment, "derived"))
            continue
        token = parse_period_token(segment)
        if (
            token is not None
            and period_desc is not None
            and _matches_period(token, period_desc)
        ):
            classified.append((segment, "overlap"))
            continue
        classified.append((segment, "kept"))
    return classified


def concept_for(pattern: str) -> str:
    """The human-facing canonical concept: the pattern minus placeholders."""
    return ".".join(s for s in pattern.split(".") if s != "{P}")


def suspect_segments(pattern: str) -> list[str]:
    """Surviving segments that smell of a date — flagged, never stripped.

    Covers both period-shaped segments that contradicted the row's own
    period (kept in the identity by ``family_pattern``) and free-form
    year-bearing segments.

    >>> suspect_segments("agency.rate.2025_12")
    ['2025_12']
    >>> suspect_segments("agency.series.mid2026wave")
    ['mid2026wave']
    >>> suspect_segments("bls.eci.private_wages_salaries_qoq.{P}.first_print")
    []
    """
    return [
        s for s in pattern.split(".")
        if s != "{P}"
        and (
            is_period_segment(s)
            or _YEAR_HINT.search(s)
            or _period_shaped(s)
        )
    ]


def _geo_key(geography: dict | None) -> str:
    """Injective geography key: JSON-encoded, so no delimiter collisions.

    A separator-joined key would let distinct dimension values collide
    (level ``a|b`` + id ``c`` vs level ``a`` + id ``b|c``); JSON encoding
    escapes everything and keeps None distinct from ``"None"``.

    >>> _geo_key({"level": "a|b", "id": "c"}) == _geo_key(
    ...     {"level": "a", "id": "b|c"})
    False
    >>> _geo_key({"level": "None"}) == _geo_key(None)
    False
    """
    g = geography or {}
    return json.dumps([g.get("level"), g.get("id"), g.get("vintage")])


def _entity_key(entity: dict | None) -> str:
    e = entity or {}
    return json.dumps([e.get("name"), e.get("role")])


def _identity_geography(geography: dict | None) -> dict | None:
    if geography is None:
        return None
    return {
        "level": geography.get("level"),
        "id": geography.get("id"),
        "vintage": geography.get("vintage"),
    }


def _identity_entity(entity: dict | None) -> dict | None:
    if entity is None:
        return None
    return {"name": entity.get("name"), "role": entity.get("role")}


def canonical_uuid_problem(value: object) -> str | None:
    """Why ``value`` is not a canonical lowercase UUIDv4 string, else None."""
    if not isinstance(value, str):
        return f"uuid {value!r} is not a string"
    try:
        parsed = uuid_module.UUID(value)
    except ValueError:
        return f"uuid {value!r} does not parse"
    if str(parsed) != value:
        return f"uuid {value!r} is not canonical lowercase form ({parsed})"
    if parsed.version != 4:
        return f"uuid {value} is not UUIDv4"
    return None


def load_entity_folds(path: pathlib.Path | None) -> tuple[list[dict], bytes | None]:
    """The curated entity-fold seed: (folds, raw bytes), or ([], None).

    Strict JSON, closed-world keys, and the same identity-field rules as
    observation rows, so a fold can only name an identity a row could carry.
    """
    if path is None or not path.exists():
        return [], None
    raw = path.read_bytes()
    try:
        doc = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_json_constants,
        )
    except (UnicodeDecodeError, ValueError) as exc:
        raise SystemExit(f"entity folds {path}: not strict JSON ({exc})")
    if not isinstance(doc, dict):
        raise SystemExit(f"entity folds {path}: must be a JSON object")
    unknown = set(doc) - {"schemaVersion", "comment", "folds"}
    if unknown:
        raise SystemExit(f"entity folds {path}: unknown fields {sorted(unknown)}")
    if doc.get("schemaVersion") != ENTITY_FOLDS_SCHEMA:
        raise SystemExit(
            f"entity folds {path}: schemaVersion must be {ENTITY_FOLDS_SCHEMA!r}"
        )
    if "comment" in doc and not isinstance(doc["comment"], str):
        raise SystemExit(f"entity folds {path}: comment must be a string")
    folds = doc.get("folds")
    if not isinstance(folds, list):
        raise SystemExit(f"entity folds {path}: folds must be a list")
    seen: set[tuple[str, str, str]] = set()
    absorbed_keys: set[tuple[str, str, str]] = set()
    survivor_keys: set[tuple[str, str, str]] = set()
    for index, fold in enumerate(folds):
        where = f"entity folds {path}: fold {index}"
        if not isinstance(fold, dict):
            raise SystemExit(f"{where} must be an object")
        if not set(ENTITY_FOLD_FIELDS) <= set(fold) or (
            set(fold) - set(ENTITY_FOLD_FIELDS) - {"undone"}
        ):
            raise SystemExit(
                f"{where} must have exactly the fields {list(ENTITY_FOLD_FIELDS)}"
                " (plus an optional undone: true)"
            )
        if "undone" in fold and fold["undone"] is not True:
            raise SystemExit(f"{where}: undone must be true when present")
        concept = fold["concept"]
        if not isinstance(concept, str) or not concept:
            raise SystemExit(f"{where}: concept must be a nonempty string")
        for problem in (
            _reserved_segment_problem(concept),
            _cosmetic_problem(concept),
        ):
            if problem:
                raise SystemExit(f"{where}: concept {problem}")
        problem = _dimension_problem(
            fold["geography"], ("level", "id", "vintage", "name"),
            "geography", ("level", "id"),
        )
        if problem or fold["geography"] is None:
            raise SystemExit(f"{where}: {problem or 'geography is required'}")
        for side in ("absorbed_entity", "survivor_entity"):
            problem = _dimension_problem(
                fold[side], ("name", "role"), side, ("name", "role")
            )
            if problem or fold[side] is None:
                raise SystemExit(f"{where}: {problem or side + ' is required'}")
        if not _usable_note(fold["note"]):
            raise SystemExit(f"{where}: note must be a nonempty string")
        names = fold["absorbed_names"]
        if (
            not isinstance(names, list)
            or not names
            or not all(isinstance(n, str) and n for n in names)
            or names != sorted(set(names))
        ):
            raise SystemExit(
                f"{where}: absorbed_names must be a sorted list of distinct "
                "nonempty strings"
            )
        if concept not in names:
            raise SystemExit(f"{where}: absorbed_names must include the concept")
        for name in names:
            for problem in (_reserved_segment_problem(name), _cosmetic_problem(name)):
                if problem:
                    raise SystemExit(f"{where}: absorbed name {problem}")
        geo_key = _geo_key(fold["geography"])
        absorbed_key = (concept, geo_key, _entity_key(fold["absorbed_entity"]))
        survivor_key = (concept, geo_key, _entity_key(fold["survivor_entity"]))
        if absorbed_key == survivor_key:
            raise SystemExit(f"{where} folds an entity into itself")
        if absorbed_key in seen:
            raise SystemExit(f"{where} repeats the fold of {absorbed_key}")
        seen.add(absorbed_key)
        if not fold.get("undone"):
            absorbed_keys.add(absorbed_key)
            survivor_keys.add(survivor_key)
    chained = absorbed_keys & survivor_keys
    if chained:
        raise SystemExit(
            f"entity folds {path}: {sorted(chained)} is both absorbed and a "
            "survivor — fold straight into the final survivor"
        )
    return folds, raw


def entity_fold_key(fold: dict) -> tuple[str, str, str]:
    """The absorbed identity a fold names: its key in a seed."""
    return (
        fold["concept"],
        _geo_key(fold["geography"]),
        _entity_key(fold["absorbed_entity"]),
    )


def prepare_entity_folds(
    folds: list[dict], existing: "ExistingCatalog", registry: "UuidRegistry"
) -> tuple[
    dict[tuple[str, str], dict[str, dict]],
    dict[tuple[str, str], list[tuple[str, tuple[str, str, str], set[str]]]],
]:
    """Validate folds against committed state and move naming memory.

    Returns the row matcher for active folds: (geo_key, absorbed entity_key)
    -> concept spelling -> fold. The spellings are exactly the fold's declared
    ``absorbed_names`` (checked against the absorbed row while it is still
    committed), so alias-spelled absorbed rows fold too, and a spelling only
    the survivor holds never pulls an absorbed-entity row across.

    Also returns the return index for folds marked ``undone``: (geo_key,
    absorbed entity_key) -> [(fold concept, survivor key, absorbed names)].
    Only those entries let a row rejoin a retired identity through names held
    in another entity slice; nothing else does.
    """
    matcher: dict[tuple[str, str], dict[str, dict]] = {}
    returns: dict[
        tuple[str, str], list[tuple[str, tuple[str, str, str], set[str]]]
    ] = {}
    for fold in folds:
        concept = fold["concept"]
        geo_key = _geo_key(fold["geography"])
        absorbed_key = entity_fold_key(fold)
        survivor_key = (concept, geo_key, _entity_key(fold["survivor_entity"]))
        survivor = existing.by_identity.get(survivor_key)
        if survivor is None or survivor.get("status") != "observed":
            raise SystemExit(
                f"entity fold {absorbed_key} -> {survivor_key}: the survivor "
                "has no committed observed catalog row"
            )
        if registry.latest.get(absorbed_key) is None:
            raise SystemExit(
                f"entity fold {absorbed_key}: the registry has never bound "
                "the absorbed identity — check the concept, geography and "
                "entity spelling"
            )
        declared = set(fold["absorbed_names"])
        if fold.get("undone"):
            returns.setdefault((geo_key, absorbed_key[2]), []).append(
                (concept, survivor_key, declared)
            )
            continue
        absorbed = existing.by_identity.get(absorbed_key)
        survivor_slice = existing.by_dim.get((geo_key, survivor_key[2]), [])
        moved = declared - {concept}
        if absorbed is not None:
            held = {absorbed["concept"], *absorbed.get("aliases", [])}
            if declared != held:
                raise SystemExit(
                    f"entity fold {absorbed_key}: absorbed_names must be "
                    f"exactly the absorbed row's names {sorted(held)}, got "
                    f"{sorted(declared)}"
                )
            # Shared ownership would make the undo inexact: the builder could
            # not tell which of the survivor's names were its own.
            shared = sorted(
                name
                for row in survivor_slice
                for name in moved & {row["concept"], *row.get("aliases", [])}
            )
            if shared:
                raise SystemExit(
                    f"entity fold {absorbed_key}: {shared} already belong to "
                    "a row in the survivor's slice; resolve that ownership "
                    "before folding"
                )
            existing.absorb(absorbed_key, survivor)
        else:
            # While a fold stands, the survivor alone holds the moved names;
            # a hand edit that gives one to another series would route folded
            # rows to that series.
            missing = sorted(moved - set(survivor.get("aliases", [])))
            elsewhere = sorted(
                name
                for row in survivor_slice
                if row is not survivor
                for name in moved & {row["concept"], *row.get("aliases", [])}
            )
            if missing or elsewhere:
                raise SystemExit(
                    f"entity fold {absorbed_key}: the survivor must hold every "
                    f"absorbed name alone; missing {missing}, held elsewhere "
                    f"{elsewhere}"
                )
        slot = matcher.setdefault((geo_key, absorbed_key[2]), {})
        for name in declared:
            slot[name] = fold
    return matcher, returns


def apply_entity_folds(
    rows: list[dict], matcher: dict[tuple[str, str], dict[str, dict]]
) -> tuple[list[dict], Counter]:
    """Rows with folded entities read as their survivor entity.

    Matched rows are copied, never mutated, so the observation journal and
    every caller's rows keep the entity they were recorded with. Returns the
    rows and a count of folded rows per absorbed identity.
    """
    if not matcher:
        return rows, Counter()
    applied: Counter = Counter()
    out: list[dict] = []
    for index, row in enumerate(rows):
        slot = matcher.get(
            (_geo_key(row.get("geography")), _entity_key(row.get("entity")))
        )
        fold = None
        if slot:
            measure = row.get("measure") or {}
            concept = concept_for(
                family_pattern(measure.get("concept", ""), row.get("period") or {})
            )
            fold = slot.get(concept)
        if fold is None:
            out.append(row)
            continue
        # The fold replaces this entity, so validate it first: build_identities
        # only ever sees the survivor's entity for this row.
        problem = _dimension_problem(
            row.get("entity"), ("name", "role"), "entity", ("name", "role")
        )
        if problem:
            raise SystemExit(f"observation row {index}: {problem}")
        folded = dict(row)
        folded["entity"] = dict(fold["survivor_entity"])
        out.append(folded)
        applied[(
            fold["concept"],
            _geo_key(fold["geography"]),
            _entity_key(fold["absorbed_entity"]),
        )] += 1
    return out, applied


# Chronicle stores plain numbers (Max, 2026-10-21): 7716000 in count, not 7.716
# in millions, with the printed pair in source.recorded_value and
# source.recorded_unit. This reads current observations only. A superseded row
# keeps the unit it was written in, and a docket-only row's unit is the unit a
# forecast contract registers in.
SCALE_WORD = re.compile(r"thousand|million|billion|trillion", re.IGNORECASE)


def build_identities(rows: list[dict]) -> dict[tuple[str, str, str], dict]:
    """Group observation rows by (concept, geography, entity) identity."""
    identities: dict[tuple[str, str, str], dict] = {}
    for index, row in enumerate(rows):
        rid = row.get("source_record_id")
        measure = row.get("measure") or {}
        concept_raw = measure.get("concept")
        if not isinstance(rid, str) or not isinstance(concept_raw, str):
            raise SystemExit(
                f"observation row {index} missing source_record_id or "
                f"measure.concept: {json.dumps(row)[:200]}"
            )
        raw_period = row.get("period")
        if raw_period is not None and not isinstance(raw_period, dict):
            raise SystemExit(
                f"observation row {index}: period must be an object or null"
            )
        if raw_period == {}:
            raise SystemExit(
                f"observation row {index}: period must be null when absent, "
                "never an empty object"
            )
        period = raw_period or {}
        if period:
            ptype = period.get("type")
            # Mirrors arch/core.py ALLOWED_PERIOD_TYPES, plus the docket's
            # generic "year".
            if ptype not in (
                "month", "quarter", "week_ending", "fiscal_year",
                "calendar_year", "tax_year", "year",
            ):
                raise SystemExit(
                    f"observation row {index}: unknown period type {ptype!r}"
                )
            if period.get("value") is None:
                raise SystemExit(
                    f"observation row {index}: period.value is required"
                )
        unit = measure.get("unit")
        if unit is not None and (not isinstance(unit, str) or not unit):
            raise SystemExit(
                f"observation row {index}: measure.unit must be a nonempty "
                "string or null"
            )
        if unit is not None and SCALE_WORD.search(unit):
            raise SystemExit(
                f"observation row {index} ({rid}): unit {unit!r} carries a "
                "scale word. Chronicle stores plain numbers: store the value "
                "in its base unit, with the printed pair in "
                "source.recorded_value and source.recorded_unit"
            )
        raw_source_concept = measure.get("source_concept")
        if raw_source_concept is not None and (
            not isinstance(raw_source_concept, str) or not raw_source_concept
        ):
            raise SystemExit(
                f"observation row {index}: measure.source_concept must be a "
                "nonempty string or null"
            )
        raw_source = row.get("source")
        if raw_source is not None and not isinstance(raw_source, dict):
            raise SystemExit(
                f"observation row {index}: source must be an object or null"
            )
        source_name = (raw_source or {}).get("source_name")
        if source_name is not None and (
            not isinstance(source_name, str) or not source_name
        ):
            raise SystemExit(
                f"observation row {index}: source.source_name must be a "
                "nonempty string or null"
            )
        for identifier in (concept_raw, rid):
            reserved = _reserved_segment_problem(identifier)
            if reserved:
                raise SystemExit(f"observation row {index}: {reserved}")
        for what, allowed, required in (
            ("geography", ("level", "id", "vintage", "name"),
             ("level", "id")),
            ("entity", ("name", "role"), ("name", "role")),
        ):
            raw_dim = row.get(what)
            if raw_dim is None:
                continue
            # Validate the RAW value: "" or [] must fail loudly, never
            # collapse into the null identity.
            domain = _dimension_problem(raw_dim, allowed, what, required)
            if domain:
                raise SystemExit(f"observation row {index}: {domain}")
        if (
            period.get("value") is not None
            and period_descriptor(period) is None
        ):
            raise SystemExit(
                f"observation row {index} has a malformed period "
                f"{json.dumps(period)} — refusing to derive period tokens "
                "from it (fix the period type/value upstream)"
            )
        pattern = family_pattern(concept_raw, period)
        geography = row.get("geography") or None
        entity = row.get("entity") or None
        key = (concept_for(pattern), _geo_key(geography), _entity_key(entity))
        ident = identities.setdefault(
            key,
            {
                "patterns": set(),
                "concepts": set(),
                "source_concepts": set(),
                "rid_patterns": set(),
                "suspects": set(),
                "stripped": set(),
                "strips": {},
                "geo_names": set(),
                "units": Counter(),
                "period_types": Counter(),
                "geography": geography,
                "entity": entity,
                "sources": set(),
                "period_values": [],
                "count": 0,
            },
        )
        ident["patterns"].add(pattern)
        ident["concepts"].add(concept_raw)
        source_concept = measure.get("source_concept")
        if isinstance(source_concept, str):
            ident["source_concepts"].add(source_concept)
        rid_pattern = family_pattern(rid, period)
        ident["rid_patterns"].add(rid_pattern)
        ident["suspects"].update(suspect_segments(pattern))
        ident["suspects"].update(suspect_segments(rid_pattern))
        geo_name = (geography or {}).get("name")
        if geo_name is not None:
            ident["geo_names"].add(geo_name)
        if len(ident["geo_names"]) > 1:
            raise SystemExit(
                f"observation row {index}: geography name conflict within "
                f"identity {key}: {sorted(ident['geo_names'])} — one "
                "level/id/vintage cannot display as two places"
            )
        for field, identifier in zip(IDENTIFIER_FIELDS, (concept_raw, rid)):
            classified = classify_segments(identifier, period)
            shape = _strip_shape(classified)
            for segment, kind in classified:
                if kind in ("derived", "overlap"):
                    ident["stripped"].add(segment)
                    ident["strips"].setdefault(
                        (field, shape, segment), set()
                    ).add(kind)
        ident["units"][unit] += 1
        ident["period_types"][period.get("type")] += 1
        source = row.get("source") or {}
        if isinstance(source.get("source_name"), str):
            ident["sources"].add(source["source_name"])
        if period.get("value") is not None:
            ident["period_values"].append(str(period["value"]))
        ident["count"] += 1
    return identities


def _sole(counter: Counter, what: str, key: tuple) -> object:
    """The single value in ``counter`` — conflicts are a hard error."""
    values = [v for v in counter if v is not None]
    if len(values) > 1:
        raise SystemExit(
            f"{what} conflict within identity {key}: {sorted(map(str, values))} "
            "— resolve by curation (split or correct upstream); the catalog "
            "never picks a modal winner"
        )
    return values[0] if values else None


class ExistingCatalog:
    """Canonical-concept and curated-alias memory from the committed catalog."""

    def __init__(self, path: pathlib.Path) -> None:
        self.rows: list[dict] = []
        self.by_identity: dict[tuple[str, str, str], dict] = {}
        self.by_dim: dict[tuple[str, str], list[dict]] = {}
        self.docket_rows: list[dict] = []
        self.entity_folds_sha256: str | None = None
        if not path.exists():
            return
        catalog = json.loads(path.read_text(encoding="utf-8"))
        self.entity_folds_sha256 = catalog.get("entity_folds_sha256")
        for row in catalog.get("series", []):
            for alias in row.get("aliases", []):
                problem = _reserved_segment_problem(alias)
                if problem:
                    raise SystemExit(
                        f"catalog row {row.get('concept')!r} carries an "
                        f"invalid alias: {problem}"
                    )
            self.rows.append(row)
            key = (
                row["concept"],
                _geo_key(row.get("geography")),
                _entity_key(row.get("entity")),
            )
            self.by_identity[key] = row
            self.by_dim.setdefault((key[1], key[2]), []).append(row)
            if row.get("status") == "docket-only":
                self.docket_rows.append(row)
        self._index_names()

    def _index_names(self) -> None:
        alias_holders = Counter(
            alias for row in self.rows for alias in row.get("aliases", [])
        )
        canonical = {row["concept"] for row in self.rows}
        # A name that resolves to more than one row — several alias
        # holders, or an alias colliding with any canonical concept —
        # never drives name-based resolution in any tier.
        self.ambiguous_names = {
            alias
            for alias, count in alias_holders.items()
            if count > 1 or alias in canonical
        }

    def returning_concept(
        self,
        key: tuple[str, str, str],
        names: set[str],
        registry: "UuidRegistry",
        returns: dict[
            tuple[str, str], list[tuple[str, tuple[str, str, str], set[str]]]
        ],
    ) -> tuple[str, set[str], str] | None:
        """The identity an undone fold hands back to a row of its own entity.

        Used only when ``match`` found nothing in the row's own slice, and
        only for folds marked ``undone`` (``returns``). If one of the row's
        names is among the fold's declared ``absorbed_names`` and the
        registry holds the fold's absorbed identity retired, the row rejoins
        it (directly, or through a spelling it had absorbed by an earlier
        same-dimension merge). The UUID stays in the row's own slice. Returns
        (concept, the declared names, the survivor's uuid): the builder moves
        the declared names back from the survivor onto the revived identity.
        """
        _, geo_key, entity_key = key
        hits: dict[str, tuple[set[str], str]] = {}
        for concept, survivor_key, declared in returns.get((geo_key, entity_key), []):
            if not names & declared:
                continue
            survivor = self.by_identity.get(survivor_key)
            if survivor is None:
                continue
            candidate = (concept, geo_key, entity_key)
            if registry.latest.get(candidate) is not None and not registry.is_live(
                candidate
            ):
                hits[concept] = (set(declared), survivor["uuid"])
        if len(hits) != 1:
            return None
        ((concept, (declared, source_uuid)),) = hits.items()
        return concept, declared, source_uuid

    def absorb(self, absorbed_key: tuple[str, str, str], survivor: dict) -> None:
        """Fold a committed row into ``survivor``'s naming memory.

        The absorbed row's concept and curated aliases become survivor
        aliases, and the row leaves every index, so the two-UUID guard never
        sees both priors and the absorbed binding retires through the
        ordinary liveness check.
        """
        absorbed = self.by_identity.pop(absorbed_key)
        self.rows.remove(absorbed)
        self.by_dim[(absorbed_key[1], absorbed_key[2])].remove(absorbed)
        if absorbed in self.docket_rows:
            self.docket_rows.remove(absorbed)
        names = {absorbed["concept"], *absorbed.get("aliases", [])}
        survivor["aliases"] = sorted(
            (set(survivor.get("aliases", [])) | names) - {survivor["concept"]}
        )
        self._index_names()

    def _row_names(self, row: dict) -> set[str]:
        return {row["concept"], *row.get("aliases", [])} - self.ambiguous_names

    def match(
        self,
        key: tuple[str, str, str],
        names: set[str],
        geography: dict | None,
        entity: dict | None,
    ) -> dict | None:
        """The existing row for this identity.

        Exact identity key first; else a unique concept/curated-alias hit
        WITHIN the same (geography, entity) — names heal renames inside one
        dimension slice, never across dimensions; else a unique docket-only
        placeholder whose declared dimensions do not contradict the incoming
        row (the placeholder-enrichment exception).
        """
        row = self.by_identity.get(key)
        if row is not None:
            return row
        hits: dict[str, dict] = {}
        for candidate in self.by_dim.get((key[1], key[2]), []):
            if names & self._row_names(candidate):
                hits[candidate["uuid"]] = candidate
        if len(hits) > 1:
            raise SystemExit(
                f"identity {key} matches multiple existing UUIDs via "
                f"concept/alias names {sorted(names)}: {sorted(hits)} — "
                "curate the existing rows (merge or disambiguate aliases) "
                "before regenerating"
            )
        if hits:
            return next(iter(hits.values()))
        placeholder_hits: dict[str, dict] = {}
        for candidate in self.docket_rows:
            if not names & self._row_names(candidate):
                continue
            if candidate.get("entity") is not None:
                continue
            cand_geo = candidate.get("geography")
            if cand_geo is not None:
                incoming = geography or {}
                if (cand_geo.get("level"), cand_geo.get("id")) != (
                    incoming.get("level"),
                    incoming.get("id"),
                ):
                    continue
                # A placeholder that DECLARES a boundary vintage only
                # enriches observations of that vintage; an undeclared
                # vintage (the docket mapping never sets one) is open.
                cand_vintage = cand_geo.get("vintage")
                if cand_vintage is not None and cand_vintage != (
                    incoming.get("vintage")
                ):
                    continue
            placeholder_hits[candidate["uuid"]] = candidate
        if len(placeholder_hits) > 1:
            raise SystemExit(
                f"identity {key} matches multiple docket-only placeholders "
                f"via names {sorted(names)}: {sorted(placeholder_hits)} — "
                "curate the seed/catalog before regenerating"
            )
        if placeholder_hits:
            return next(iter(placeholder_hits.values()))
        return None


def _cosmetic_problem(value: str) -> str | None:
    """Unicode-cosmetic variants (NFC vs NFD spellings, zero-width or
    control characters) would fork one series into parallel UUIDs while
    rendering identically; identity strings must be NFC with no
    invisible/format/control characters."""
    if unicodedata.normalize("NFC", value) != value:
        return "is not NFC-normalized"
    for ch in value:
        if unicodedata.category(ch) in ("Cc", "Cf"):
            return f"contains an invisible character U+{ord(ch):04X}"
    return None


# ``{P}`` marks a stripped segment in a family pattern and ``{P:<template>}``
# one in a strip shape; a literal segment of either form would make those
# derived strings ambiguous.
_RESERVED_SEGMENT_RE = re.compile(r"\{P(?::.*)?\}")


def _reserved_segment_problem(identifier: object) -> str | None:
    """Why an identifier is unusable as a concept/series name, else None."""
    if not isinstance(identifier, str) or not identifier:
        return f"identifier {identifier!r} must be a nonempty string"
    if identifier != identifier.strip():
        return (
            f"identifier {identifier!r} carries surrounding whitespace — "
            "cosmetic variants would fork one series into parallel UUIDs"
        )
    cosmetic = _cosmetic_problem(identifier)
    if cosmetic:
        return f"identifier {identifier!r} {cosmetic}"
    reserved = [
        segment for segment in identifier.split(".")
        if _RESERVED_SEGMENT_RE.fullmatch(segment)
    ]
    if reserved:
        return (
            f"identifier {identifier!r} contains the reserved placeholder "
            f"segment {reserved[0]!r} — family patterns and strip shapes "
            "are derived, never supplied"
        )
    return None


def _dimension_problem(value: object, allowed: tuple[str, ...],
                       what: str,
                       required: tuple[str, ...] = ()) -> str | None:
    """Geography/entity objects: null, or known keys with nonempty/null
    string values (an empty string must never be a distinct identity from
    an absent field). ``required`` fields must be present and non-null:
    a country row with a null id would silently merge distinct places
    under one identity key."""
    if value is None:
        return None
    if not isinstance(value, dict):
        return f"{what} must be an object or null"
    if not value:
        return (
            f"{what} must be null when absent, never an empty object — "
            "the two must not spell the same identity two ways"
        )
    for field, field_value in value.items():
        if field not in allowed:
            return f"{what}.{field} is not an identity field"
        if field_value is not None and (
            not isinstance(field_value, str) or not field_value
        ):
            return f"{what}.{field} must be a nonempty string or null"
        if isinstance(field_value, str) and field_value != field_value.strip():
            return (
                f"{what}.{field} carries surrounding whitespace — cosmetic "
                "variants would fork one series into parallel UUIDs"
            )
        if isinstance(field_value, str):
            cosmetic = _cosmetic_problem(field_value)
            if cosmetic:
                return f"{what}.{field} {cosmetic}"
    for field in required:
        if value.get(field) is None:
            return f"{what}.{field} is required when {what} is present"
    return None


def _reject_json_constants(value: str):
    raise ValueError(f"JSON constant {value} is not allowed")


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    """JSON object hook that refuses duplicate member names.

    Ordinary ``json.loads`` keeps the last value, so a line with two
    ``uuid`` members means different things to different parsers.
    """
    obj: dict = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON member {key!r}")
        obj[key] = value
    return obj


def _usable_note(note: object) -> bool:
    """A note must say something: several words' worth of real content."""
    if not isinstance(note, str):
        return False
    return len(note.strip()) >= 8 and sum(c.isalnum() for c in note) >= 4


class UuidRegistry:
    """The append-only UUID minting ledger.

    One JSON object per line, binding one identity (concept, geography
    level/id/vintage, entity name/role) to a UUID. Six event kinds, chained
    per identity and never edited or removed (``--verify-registry-append-
    only`` and the git-HEAD prefix check enforce growth-only):

    * mint — the identity's first line; no markers. Its UUID must be new to
      the registry: ordinary mints can never reuse another binding's UUID.
    * succeeds-mint — a mint carrying ``succeeds`` (the predecessor's
      identity fields). The one sanctioned form of UUID reuse: the named
      predecessor must already be retired holding exactly that UUID (a
      docket placeholder enriched into its observed identity).
    * supersede — ``supersedes`` names the previous UUID; ``note`` required;
      the new UUID must differ and be new to the registry.
    * retire — ``retired: true`` with the unchanged UUID; ``note`` required.
      The identity left the catalog; its binding stays reserved but dormant.
    * revive — ``revived: true`` with the unchanged UUID; written
      automatically when an ordinary retired identity is observed again.
      A consumed key cannot revive its retired binding. It may receive
      another eligible placeholder's lineage through a succeeds event.
    * reclaim — ``reclaimed: true`` on a retired, handed-over key, with a
      UUID new to the registry; ``note`` required. The key starts a NEW
      lineage and is ordinary again (later drops retire, returns revive).

    Invariants ``--check`` builds on: live bindings and catalog rows are in
    BIJECTION (same identity, same UUID, both directions), and live
    bindings' UUIDs are unique by parsed value. Any state that re-keys,
    swaps, or shares UUIDs without the explicit events above fails
    validation or agreement.
    """

    def __init__(self, path: pathlib.Path, raw: bytes) -> None:
        self.path = path
        self.raw = raw
        self.entries: list[dict] = []
        self.latest: dict[tuple[str, str, str], dict] = {}
        live_by_uuid: dict[int, tuple[str, str, str]] = {}
        # First owner of each 128-bit value, for the no-reuse rule.
        self.uuid_owner: dict[int, tuple[str, str, str]] = {}
        # Retired predecessors already consumed by a succeeds event: a
        # lineage can be handed over exactly once, never forked.
        self.consumed: set[tuple[str, str, str]] = set()
        problems: list[str] = []
        if b"\r" in raw:
            problems.append("registry must be LF-only (CR byte found)")
        if raw and not raw.endswith(b"\n"):
            problems.append("registry must end with a newline")
        physical_lines = raw.decode("utf-8").split("\n")
        if physical_lines and physical_lines[-1] == "":
            physical_lines.pop()
        for lineno, line in enumerate(physical_lines, start=1):
            if not line.strip():
                problems.append(f"line {lineno}: blank line")
                continue
            try:
                entry = json.loads(
                    line,
                    object_pairs_hook=_reject_duplicate_keys,
                    parse_constant=_reject_json_constants,
                )
            except (json.JSONDecodeError, ValueError) as exc:
                problems.append(f"line {lineno}: not strict JSON ({exc})")
                continue
            if not isinstance(entry, dict):
                problems.append(f"line {lineno}: not an object")
                continue
            unknown_fields = set(entry) - {
                "concept", "geography", "entity", "uuid",
                "supersedes", "note", "retired", "revived", "succeeds",
                "reclaimed",
            }
            if unknown_fields:
                problems.append(
                    f"line {lineno}: undeclared event fields "
                    f"{sorted(unknown_fields)}"
                )
                continue
            null_fields = [
                field
                for field in ("supersedes", "note", "retired", "revived",
                              "succeeds", "reclaimed")
                if field in entry and entry[field] is None
            ]
            if null_fields:
                problems.append(
                    f"line {lineno}: null-valued marker fields "
                    f"{sorted(null_fields)} — omit absent markers entirely"
                )
                continue
            reserved = _reserved_segment_problem(entry.get("concept"))
            if reserved:
                problems.append(f"line {lineno}: {reserved}")
                continue
            for what, allowed, required in (
                ("geography", ("level", "id", "vintage"), ("level", "id")),
                ("entity", ("name", "role"), ("name", "role")),
            ):
                domain = _dimension_problem(
                    entry.get(what), allowed, what, required
                )
                if domain:
                    problems.append(f"line {lineno}: {domain}")
            succeeds_field = entry.get("succeeds")
            if isinstance(succeeds_field, dict):
                reserved = _reserved_segment_problem(
                    succeeds_field.get("concept")
                )
                if reserved:
                    problems.append(f"line {lineno}: succeeds {reserved}")
            problem = canonical_uuid_problem(entry.get("uuid"))
            if problem:
                problems.append(f"line {lineno}: {problem}")
                continue
            key = self.entry_key(entry)
            parsed = uuid_module.UUID(entry["uuid"]).int
            previous = self.latest.get(key)
            supersedes = entry.get("supersedes")
            retired = entry.get("retired")
            revived = entry.get("revived")
            succeeds = entry.get("succeeds")
            reclaimed = entry.get("reclaimed")
            markers = sum(
                1
                for marker in (supersedes, retired, revived, succeeds,
                               reclaimed)
                if marker is not None
            )
            if markers > 1:
                problems.append(
                    f"line {lineno}: {key} mixes "
                    "supersede/retire/revive/succeeds markers"
                )
            elif succeeds is not None and previous is not None:
                if not self._is_retired(previous):
                    problems.append(
                        f"line {lineno}: {key} has a live binding — only a "
                        "retired identity can return via succeeds"
                    )
                succeeds_problem = self._succeeds_problem(
                    lineno, key, entry, succeeds
                )
                if succeeds_problem:
                    problems.append(succeeds_problem)
            elif previous is None and supersedes is None and retired is None \
                    and revived is None and reclaimed is None:
                owner = self.uuid_owner.get(parsed)
                if succeeds is not None:
                    succeeds_problem = self._succeeds_problem(
                        lineno, key, entry, succeeds
                    )
                    if succeeds_problem:
                        problems.append(succeeds_problem)
                elif owner is not None:
                    problems.append(
                        f"line {lineno}: mint for {key} reuses uuid "
                        f"{entry['uuid']} already bound to {owner} — UUID "
                        "reuse needs an explicit succeeds event"
                    )
            elif previous is None:
                problems.append(
                    f"line {lineno}: {key} has no prior binding to "
                    "supersede/retire/revive/reclaim"
                )
            elif reclaimed is not None:
                if reclaimed is not True:
                    problems.append(f"line {lineno}: reclaimed must be true")
                if not (self._is_retired(previous) and key in self.consumed):
                    problems.append(
                        f"line {lineno}: {key} reclaims a lineage that was "
                        "not handed over — reclaim exists only for keys "
                        "whose predecessor was consumed by a succeeds event"
                    )
                else:
                    # A reclaimed identity is an ordinary lineage again:
                    # later drops retire and later returns REVIVE the same
                    # UUID. Leaving the key marked consumed would let every
                    # subsequent re-add mint fresh without ceremony.
                    self.consumed.discard(key)
                if parsed in self.uuid_owner:
                    problems.append(
                        f"line {lineno}: reclaim for {key} reuses uuid "
                        f"{entry['uuid']} (first bound to "
                        f"{self.uuid_owner[parsed]}) — a reclaimed identity "
                        "is a NEW series and mints fresh"
                    )
                if not _usable_note(entry.get("note")):
                    problems.append(
                        f"line {lineno}: reclaim for {key} requires a "
                        "substantive note"
                    )
            elif supersedes is not None:
                if self._is_retired(previous):
                    problems.append(
                        f"line {lineno}: {key} supersedes a retired binding "
                        "(revive it first)"
                    )
                if supersedes != previous["uuid"]:
                    problems.append(
                        f"line {lineno}: {key} supersedes {supersedes} but "
                        f"prior binding is {previous['uuid']}"
                    )
                if entry["uuid"] == supersedes:
                    problems.append(
                        f"line {lineno}: supersede for {key} is a no-op "
                        "(uuid equals supersedes)"
                    )
                elif parsed in self.uuid_owner:
                    # Never revisit a historical value, even for the same
                    # identity: U1 -> U2 -> U1 cycles would let the final
                    # map and the identity anchor "return to normal" while
                    # hiding the excursion.
                    problems.append(
                        f"line {lineno}: supersede for {key} recycles uuid "
                        f"{entry['uuid']} (first bound to "
                        f"{self.uuid_owner[parsed]}) — superseding UUIDs "
                        "must be new to the registry"
                    )
                if not _usable_note(entry.get("note")):
                    problems.append(
                        f"line {lineno}: supersede for {key} requires a "
                        "substantive note"
                    )
            elif retired is not None:
                if retired is not True:
                    problems.append(f"line {lineno}: retired must be true")
                if self._is_retired(previous):
                    problems.append(
                        f"line {lineno}: {key} is already retired"
                    )
                if entry["uuid"] != previous["uuid"]:
                    problems.append(
                        f"line {lineno}: retire for {key} must keep uuid "
                        f"{previous['uuid']}"
                    )
                if not _usable_note(entry.get("note")):
                    problems.append(
                        f"line {lineno}: retire for {key} requires a "
                        "substantive note"
                    )
            elif revived is not None:
                if revived is not True:
                    problems.append(f"line {lineno}: revived must be true")
                if not self._is_retired(previous):
                    problems.append(
                        f"line {lineno}: {key} revives a live binding"
                    )
                if key in self.consumed:
                    # A handed-over lineage is terminal: reviving it would
                    # re-open the predecessor and recreate a banned
                    # U1 -> U2 -> U1 excursion through an identity detour.
                    problems.append(
                        f"line {lineno}: {key} revives a consumed "
                        "lineage — handed-over predecessors are terminal"
                    )
                if entry["uuid"] != previous["uuid"]:
                    problems.append(
                        f"line {lineno}: revive for {key} must keep uuid "
                        f"{previous['uuid']}"
                    )
            else:
                problems.append(
                    f"line {lineno}: {key} re-binds without supersedes "
                    f"(prior uuid {previous['uuid']})"
                )
            if "note" in entry and not (
                supersedes is not None
                or retired is not None
                or reclaimed is not None
            ):
                problems.append(
                    f"line {lineno}: {key} carries a note on an event kind "
                    "that takes none (notes belong to "
                    "supersede/retire/reclaim)"
                )
            previous_entry = self.latest.get(key)
            if previous_entry is not None:
                prev_parsed = uuid_module.UUID(previous_entry["uuid"]).int
                if not self._is_retired(previous_entry) and (
                    live_by_uuid.get(prev_parsed) == key
                ):
                    del live_by_uuid[prev_parsed]
            self.entries.append(entry)
            self.latest[key] = entry
            self.uuid_owner.setdefault(parsed, key)
            if not self._is_retired(entry):
                other = live_by_uuid.get(parsed)
                if other is not None and other != key:
                    problems.append(
                        f"line {lineno}: live bindings {other} and {key} "
                        f"share uuid {entry['uuid']} — uniqueness holds "
                        "after every event, not just at the end"
                    )
                live_by_uuid[parsed] = key
        if problems:
            raise SystemExit(
                "uuid registry invalid:\n"
                + "\n".join(f"  {p}" for p in problems)
            )

    def _succeeds_problem(
        self, lineno: int, key: tuple, entry: dict, succeeds: object
    ) -> str | None:
        if not isinstance(succeeds, dict):
            return f"line {lineno}: succeeds must be an identity object"
        unknown = set(succeeds) - {"concept", "geography", "entity"}
        if unknown:
            return (
                f"line {lineno}: succeeds has non-identity fields "
                f"{sorted(unknown)}"
            )
        reserved = _reserved_segment_problem(succeeds.get("concept"))
        if reserved:
            return f"line {lineno}: succeeds {reserved}"
        # Dimension types must be valid BEFORE any key derivation: a
        # string geography would otherwise crash _geo_key instead of
        # producing a schema finding.
        for what, allowed in (
            ("geography", ("level", "id", "vintage")),
            ("entity", ("name", "role")),
        ):
            domain = _dimension_problem(
                succeeds.get(what), allowed, f"succeeds.{what}"
            )
            if domain:
                return f"line {lineno}: {domain}"
        if self.entry_key(succeeds) == key:
            return (
                f"line {lineno}: {key} succeeds ITSELF — self-handover "
                "would forge consumption and unlock a ceremony-free "
                "reclaim of a fresh UUID"
            )
        predecessor_key = self.entry_key(succeeds)
        predecessor = self.latest.get(predecessor_key)
        if predecessor is None:
            return (
                f"line {lineno}: {key} succeeds unknown identity "
                f"{predecessor_key}"
            )
        if not self._is_retired(predecessor):
            return (
                f"line {lineno}: {key} succeeds a LIVE binding "
                f"{predecessor_key} — retire it first"
            )
        if predecessor_key in self.consumed:
            return (
                f"line {lineno}: {key} succeeds {predecessor_key}, whose "
                "lineage was already handed over — a predecessor is "
                "consumed exactly once, never forked"
            )
        if predecessor["uuid"] != entry["uuid"]:
            return (
                f"line {lineno}: {key} succeeds {predecessor_key} but "
                f"carries uuid {entry['uuid']} != {predecessor['uuid']}"
            )
        # succeeds exists for exactly one documented move — a docket
        # placeholder enriched into its observed identity — so it must
        # look like one: same concept, predecessor entity unknown,
        # geography absent or matching on level/id (and vintage when
        # declared).
        if succeeds.get("concept") != entry["concept"]:
            return (
                f"line {lineno}: {key} succeeds a different concept "
                f"{succeeds.get('concept')!r} — lineage never crosses "
                "concepts"
            )
        if succeeds.get("entity") is not None:
            return (
                f"line {lineno}: {key} succeeds an identity with a known "
                "entity — only entity-less placeholders can be enriched"
            )
        pred_geo = succeeds.get("geography") or None
        if pred_geo is not None:
            entry_geo = entry.get("geography") or {}
            if (pred_geo.get("level"), pred_geo.get("id")) != (
                entry_geo.get("level"),
                entry_geo.get("id"),
            ):
                return (
                    f"line {lineno}: {key} succeeds an identity in a "
                    "different geography — lineage never crosses "
                    "level/id"
                )
            pred_vintage = pred_geo.get("vintage")
            if pred_vintage is not None and pred_vintage != entry_geo.get(
                "vintage"
            ):
                return (
                    f"line {lineno}: {key} succeeds an identity with a "
                    "conflicting geography vintage"
                )
        self.consumed.add(predecessor_key)
        return None

    @staticmethod
    def _is_retired(entry: dict) -> bool:
        return entry.get("retired") is True

    @staticmethod
    def entry_key(entry: dict) -> tuple[str, str, str]:
        return (
            entry["concept"],
            _geo_key(entry.get("geography")),
            _entity_key(entry.get("entity")),
        )

    @classmethod
    def load(cls, path: pathlib.Path) -> UuidRegistry:
        if not path.exists():
            raise SystemExit(
                f"uuid registry missing: {path} — the registry is the "
                "append-only UUID authority and must exist (create an empty "
                "file only when initializing a brand-new catalog)"
            )
        return cls(path, path.read_bytes())

    def binding(self, key: tuple[str, str, str]) -> str | None:
        entry = self.latest.get(key)
        return entry["uuid"] if entry else None

    def is_live(self, key: tuple[str, str, str]) -> bool:
        entry = self.latest.get(key)
        return entry is not None and not self._is_retired(entry)

    def live_bindings(self) -> list[tuple[tuple[str, str, str], dict]]:
        return [
            (key, entry)
            for key, entry in sorted(self.latest.items())
            if not self._is_retired(entry)
        ]

    @staticmethod
    def render_entry(entry: dict) -> str:
        markers = [
            marker
            for marker in ("supersedes", "retired", "revived", "succeeds",
                           "reclaimed")
            if entry.get(marker) is not None
        ]
        if len(markers) > 1:
            raise ValueError(f"event mixes markers {markers}")
        for flag in ("retired", "revived", "reclaimed"):
            if entry.get(flag) is not None and entry[flag] is not True:
                raise ValueError(f"{flag} must be literally true")
        ordered = {
            "concept": entry["concept"],
            "geography": entry.get("geography"),
            "entity": entry.get("entity"),
            "uuid": entry["uuid"],
        }
        if entry.get("supersedes") is not None:
            ordered["supersedes"] = entry["supersedes"]
            ordered["note"] = entry["note"]
        elif entry.get("retired") is not None:
            ordered["retired"] = True
            ordered["note"] = entry["note"]
        elif entry.get("revived") is not None:
            ordered["revived"] = True
        elif entry.get("succeeds") is not None:
            ordered["succeeds"] = entry["succeeds"]
        elif entry.get("reclaimed") is not None:
            ordered["reclaimed"] = True
            ordered["note"] = entry["note"]
        return json.dumps(ordered, ensure_ascii=False, allow_nan=False)

    def stage(self, new_entries: list[dict]) -> "UuidRegistry":
        """Return a new registry with entries appended and REVALIDATED.

        Revalidation reruns the entire event grammar over the staged bytes,
        so no writer path can ever put an invalid chain on disk while
        reporting success.
        """
        addition = "".join(
            self.render_entry(entry) + "\n" for entry in new_entries
        )
        staged_raw = self.raw + addition.encode("utf-8")
        return UuidRegistry(self.path, staged_raw)

    def write(self) -> None:
        self.path.write_bytes(self.raw)

    def sha256(self) -> str:
        return hashlib.sha256(self.raw).hexdigest()


def _registry_event(
    key_concept: str,
    geography: dict | None,
    entity: dict | None,
    row_uuid: str,
    supersedes: str | None = None,
) -> dict:
    return {
        "concept": key_concept,
        "geography": _identity_geography(geography),
        "entity": _identity_entity(entity),
        "uuid": row_uuid,
        "supersedes": supersedes,
    }


def _append_gate_helpers():
    """Import the append gate's supersede-aware view and content address."""
    try:
        from check_thesis_facts_append import (
            effective_current_rows,
            expected_assertion_version_id,
        )
    except ImportError as exc:  # pragma: no cover - environment guard
        raise SystemExit(
            "cannot import the append gate's content address and "
            "supersede-aware current view from "
            f"check_thesis_facts_append (receipt package required): {exc}"
        )
    return effective_current_rows, expected_assertion_version_id


def effective_assertion_version_id(row: dict, index: int) -> str:
    """Return the assertion version id the append gate assigns ``row``.

    Mirrors receipt's ``_effective_assertion_id``: a versioned row is
    addressed by its explicit ``assertionVersion.id``, and a row with no
    ``assertionVersion`` (every row of the immutable prefix predates
    versioning) by its recomputed av2 content address. A correction of a
    prefix row names that address in ``supersedes``. ``index`` only
    labels refusals.
    """
    version = row.get("assertionVersion")
    if version is None:
        _, content_address = _append_gate_helpers()
        try:
            return content_address(row)
        except (AttributeError, TypeError, ValueError) as exc:
            raise SystemExit(
                f"observation row {index}: cannot compute the content "
                f"address of a row without assertionVersion: {exc}"
            ) from None
    if not isinstance(version, dict) or not isinstance(
        version.get("id"), str
    ) or not version["id"]:
        raise SystemExit(
            f"observation row {index}: assertionVersion must carry a "
            "nonempty string id"
        )
    return version["id"]


def check_assertion_versions(rows: list[dict]) -> list[str]:
    """Enforce the append gate's supersede preconditions; return every id.

    The gate (receipt ``check_rows``) reserves the effective id of EVERY
    row, versioned or not, and a correction names the effective id of the
    version it replaces. This check reserves the same ids, so a
    gate-accepted correction of a prefix row is accepted here too. It
    refuses the part of the gate's rules the current view relies on: two
    rows with one effective id (identical unversioned rows, or a row
    restating an earlier row's exact addressed content), a link to no
    row's id, a self-link and a cycle. The gate refuses each of these as
    well. Its other rules (an explicit id equals the content address; a
    link names the active version of the same record, on an earlier line,
    so no version is superseded twice) are the gate's alone.
    """
    ids: list[str] = []
    owner: dict[str, int] = {}
    links: dict[str, str] = {}
    for index, row in enumerate(rows):
        vid = effective_assertion_version_id(row, index)
        if vid in owner:
            raise SystemExit(
                f"observation row {index}: assertion version {vid!r} "
                f"duplicates row {owner[vid]}"
            )
        owner[vid] = index
        ids.append(vid)
        version = row.get("assertionVersion")
        supersedes = version.get("supersedes") if version is not None else None
        if supersedes is not None:
            if not isinstance(supersedes, str) or not supersedes:
                raise SystemExit(
                    f"observation row {index}: assertionVersion.supersedes "
                    "must be a nonempty string"
                )
            if supersedes == vid:
                raise SystemExit(
                    f"observation row {index}: assertionVersion {vid!r} "
                    "supersedes itself"
                )
            links[vid] = supersedes
    for vid, target in links.items():
        if target not in owner:
            raise SystemExit(
                f"assertionVersion {vid!r} supersedes unknown version "
                f"{target!r}"
            )
    for start in links:
        seen_chain = {start}
        cursor = links.get(start)
        while cursor is not None:
            if cursor in seen_chain:
                raise SystemExit(
                    f"assertionVersion supersede cycle through {cursor!r}"
                )
            seen_chain.add(cursor)
            cursor = links.get(cursor)
    return ids


def build_catalog(
    observations_path: pathlib.Path,
    docket_path: pathlib.Path | None,
    existing: ExistingCatalog,
    registry: UuidRegistry,
    entity_folds_path: pathlib.Path | None = None,
) -> tuple[dict, dict]:
    """Build the catalog and the identity plan.

    The plan records every registry-affecting outcome: ``mints`` (new
    identity bindings to append), ``supersedes`` (identities whose UUID
    changes — these require ``--allow-remint``), and ``dropped`` (existing
    rows whose UUID would vanish from the catalog — also gated). It also
    carries ``strips``, the input ``stripped_segment_review_problems``
    audits: every strip behind the catalog's ``stripped_segments``, keyed
    canonical concept -> identifier field (``IDENTIFIER_FIELDS``) ->
    ``strip_shape`` -> spelling, giving the ``classify_segments`` kinds
    (``derived``, ``overlap``) under which the current observations
    stripped it. It never affects the catalog bytes.
    """
    raw = observations_path.read_bytes()
    observation_lines = raw.decode().split("\n")
    if observation_lines and observation_lines[-1] == "":
        observation_lines.pop()
    rows = [
        json.loads(
            line,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_json_constants,
        )
        for line in observation_lines
        if line.strip()
    ]
    # The journal is append-only: a correction appends a row whose
    # assertionVersion.supersedes names the version it replaces. Series
    # identity must follow the supersede-aware CURRENT view (the same one
    # the ledger's aggregate-fact validation uses), or superseded
    # assertions would keep stale identities alive forever. The imported
    # helper assumes append-gate-validated input; standalone runs get the
    # preconditions it relies on from check_assertion_versions.
    check_assertion_versions(rows)
    effective_current_rows, _ = _append_gate_helpers()
    current_rows = effective_current_rows(rows)
    folds, folds_raw = load_entity_folds(entity_folds_path)
    if folds_raw is None and existing.entity_folds_sha256 is not None:
        raise SystemExit(
            f"entity-fold seed missing: {entity_folds_path} — the committed "
            "catalog declares entity_folds_sha256, and regenerating without "
            "the seed would split the folded lineages again. To undo a fold, "
            "mark it undone: true in the seed; never delete the file."
        )
    fold_matcher, fold_returns = prepare_entity_folds(folds, existing, registry)
    identity_rows, folds_applied = apply_entity_folds(current_rows, fold_matcher)
    identities = build_identities(identity_rows)

    # Canonicalize each observed bucket through the existing catalog: an
    # exact identity hit, a same-dimension curated-alias hit, or a
    # docket-placeholder hit keeps BOTH the prior UUID lineage and the prior
    # canonical concept (curation owns naming; observed spellings become
    # aliases). Buckets landing on the same canonical identity merge.
    canonical: dict[tuple[str, str, str], dict] = {}
    # Names an undone fold moves back: onto the returning identity, and off
    # the row (by uuid) that held them while the fold stood.
    returned_names: dict[tuple[str, str, str], set[str]] = {}
    released_names: dict[str, set[str]] = {}
    for key in sorted(identities):
        ident = identities[key]
        concept, geo_key, entity_key = key
        names = ident["concepts"] | {concept}
        prior = existing.match(key, names, ident["geography"], ident["entity"])
        canon_concept = prior["concept"] if prior else concept
        returning = (
            existing.returning_concept(key, names, registry, fold_returns)
            if prior is None
            else None
        )
        if returning is not None:
            canon_concept, linking, source_uuid = returning
            returned_names.setdefault(
                (canon_concept, geo_key, entity_key), set()
            ).update(linking)
            released_names.setdefault(source_uuid, set()).update(linking)
        canon_key = (canon_concept, geo_key, entity_key)
        bucket = canonical.setdefault(
            canon_key,
            {
                "prior": prior,
                "patterns": set(),
                "concepts": set(),
                "source_concepts": set(),
                "rid_patterns": set(),
                "suspects": set(),
                "stripped": set(),
                "strips": {},
                "geo_names": set(),
                "units": Counter(),
                "period_types": Counter(),
                "geography": ident["geography"],
                "entity": ident["entity"],
                "sources": set(),
                "period_values": [],
                "count": 0,
            },
        )
        if bucket["prior"] is None:
            bucket["prior"] = prior
        elif prior is not None and prior["uuid"] != bucket["prior"]["uuid"]:
            raise SystemExit(
                f"identity {canon_key} inherits two different UUIDs "
                f"({bucket['prior']['uuid']}, {prior['uuid']}) — curate the "
                "existing catalog before regenerating"
            )
        bucket["patterns"] |= ident["patterns"]
        bucket["concepts"] |= ident["concepts"]
        bucket["source_concepts"] |= ident["source_concepts"]
        bucket["rid_patterns"] |= ident["rid_patterns"]
        bucket["suspects"] |= ident["suspects"]
        bucket["stripped"] |= ident["stripped"]
        for strip, kinds in ident["strips"].items():
            bucket["strips"].setdefault(strip, set()).update(kinds)
        bucket["geo_names"] |= ident["geo_names"]
        if len(bucket["geo_names"]) > 1:
            raise SystemExit(
                f"geography name conflict within identity {canon_key}: "
                f"{sorted(bucket['geo_names'])} — alias-merged observations "
                "disagree about what this place is called; correct upstream"
            )
        bucket["units"] += ident["units"]
        bucket["period_types"] += ident["period_types"]
        bucket["sources"] |= ident["sources"]
        bucket["period_values"] += ident["period_values"]
        bucket["count"] += ident["count"]

    series: list[dict] = []
    used_uuids: dict[int, tuple] = {}
    plan: dict[str, list] = {
        "enrich_retires": [],
        "mints": [],
        "revives": [],
        "supersedes": [],
        "retire_pending": [],
        "dropped": [],
    }

    def claim_uuid(row_uuid: str, key: tuple) -> str:
        problem = canonical_uuid_problem(row_uuid)
        if problem:
            raise SystemExit(f"identity {key}: {problem}")
        parsed = uuid_module.UUID(row_uuid).int
        if parsed in used_uuids:
            raise SystemExit(
                f"UUID collision: {row_uuid} claimed by both "
                f"{used_uuids[parsed]} and {key} — curate the existing "
                "catalog before regenerating"
            )
        used_uuids[parsed] = key
        return row_uuid

    def _plan_enrichment(
        prior: dict,
        canon_key: tuple[str, str, str],
        geography: dict | None,
        entity: dict | None,
        row_uuid: str,
    ) -> bool:
        """Plan a retire + succeeds pair when ``prior`` is a docket
        placeholder that holds ``row_uuid`` live and may hand it over to
        ``canon_key``; True if planned.

        A placeholder that holds ``row_uuid`` live but may not hand it over
        (``canon_key`` is another concept, or the placeholder already
        handed over once) raises a diagnostic naming that cause. Every
        caller would refuse such a row anyway, since the UUID is
        registered, but with a UUID-reuse or remint message that misstates
        why.
        """
        prior_own_key = UuidRegistry.entry_key(prior)
        prior_geo = prior.get("geography") or None
        geo = geography or {}
        placeholder_shaped = (
            prior.get("status") == "docket-only"
            and prior.get("entity") is None
            and (
                prior_geo is None
                or (
                    (prior_geo.get("level"), prior_geo.get("id"))
                    == (geo.get("level"), geo.get("id"))
                    and prior_geo.get("vintage")
                    in (None, geo.get("vintage"))
                )
            )
        )
        # The contract is the LIVE binding plus the grammar's hand-over
        # rules. The row's own key must be live and bound to row_uuid right
        # now: that refuses a stale row still carrying a UUID its key has
        # since superseded away from, and a key that was retired, handed
        # over or reclaimed. Staging replay would reject each of these
        # plans anyway; this fails at plan time instead. Historical
        # ownership (uuid_owner) is not part of the contract: it records
        # FIRST ownership and never moves, so a placeholder that was itself
        # the successor of an earlier enrichment never owns its UUID and
        # could never be enriched again.
        if not (
            placeholder_shaped
            and registry.is_live(prior_own_key)
            and registry.binding(prior_own_key) == row_uuid
        ):
            return False
        # Lineage never crosses concepts. Observed buckets always take the
        # prior's concept; a docket entry matched through a curated alias
        # can name another one, and the grammar refuses that succeeds.
        if prior.get("concept") != canon_key[0]:
            raise SystemExit(
                f"identity {canon_key} matches docket placeholder "
                f"{prior_own_key} (uuid {row_uuid}) only through the "
                f"curated alias {canon_key[0]!r}; lineage never crosses "
                "concepts, so the placeholder cannot be enriched into it — "
                f"name the docket entry {prior['concept']!r}, the "
                "placeholder's own concept"
            )
        # A key hands over at most once. One that handed over and later
        # returned as the successor of another hop is live again, but it
        # stays consumed and the grammar refuses it as a predecessor. How
        # to resolve that depends on the lineage (curated aliases, whether
        # the observed identity has a binding of its own), so the
        # diagnostic names the cause and prescribes no recipe.
        if prior_own_key in registry.consumed:
            raise SystemExit(
                f"identity {canon_key} would take uuid {row_uuid} from docket "
                f"placeholder {prior_own_key}, which already handed a lineage "
                "over once and remains consumed; a placeholder hands over at "
                "most once, so it cannot hand this one over — this lineage "
                "needs explicit curation"
            )
        # Docket-placeholder enrichment: the binding MOVES to the observed
        # identity via an explicit retire + succeeds pair. UUID continuity
        # is preserved, so no ceremony flag is needed — this holds for the
        # first enrichment, for a chain of them (a geography-free
        # placeholder enriched to a geography-only one, then to the
        # observed identity), and for a re-enrichment after a
        # withdraw/reclaim cycle (the grammar accepts succeeds on a retired
        # successor key).
        plan["enrich_retires"].append(
            dict(
                _registry_event(
                    prior["concept"],
                    prior.get("geography"),
                    prior.get("entity"),
                    row_uuid,
                ),
                retired=True,
                note=(
                    "docket placeholder enriched by first observed "
                    "identity"
                ),
            )
        )
        plan["mints"].append(
            dict(
                _registry_event(canon_key[0], geography, entity, row_uuid),
                succeeds={
                    "concept": prior["concept"],
                    "geography": _identity_geography(prior.get("geography")),
                    "entity": _identity_entity(prior.get("entity")),
                },
            )
        )
        return True

    def _plan_reclaim(
        canon_key: tuple[str, str, str],
        geography: dict | None,
        entity: dict | None,
        row_uuid: str,
    ) -> str:
        """Plan a reclaim of ``canon_key`` on ``row_uuid``, which must be
        new to the registry; return ``row_uuid``.

        Reclaim starts a new lineage at a retired, consumed key. Its old
        UUID stays with the lineage that was handed over. A valid
        enrichment into the key takes precedence over starting a new series.
        """
        plan["mints"].append(
            dict(
                _registry_event(canon_key[0], geography, entity, row_uuid),
                reclaimed=True,
                note=(
                    "identity re-established after its lineage was "
                    "handed over"
                ),
            )
        )
        return row_uuid

    def resolve_uuid(
        canon_key: tuple[str, str, str],
        prior: dict | None,
        geography: dict | None,
        entity: dict | None,
    ) -> str:
        binding = registry.binding(canon_key)
        prior_uuid = prior["uuid"] if prior else None
        if prior is not None:
            problem = canonical_uuid_problem(prior_uuid)
            if problem:
                raise SystemExit(f"identity {canon_key}: {problem}")
        # A retired, consumed binding cannot be revived. A key can also
        # be consumed and live if it later received another lineage.
        handed_over = (
            not registry.is_live(canon_key) and canon_key in registry.consumed
        )
        if prior_uuid and binding and prior_uuid != binding:
            # A RETIRED successor returning on the CURRENT placeholder
            # lineage is a re-enrichment, not a remint: plan the retire +
            # succeeds pair instead of dead-ending on UUID ownership.
            if (
                prior is not None
                and not registry.is_live(canon_key)
                and _plan_enrichment(
                    prior, canon_key, geography, entity, prior_uuid
                )
            ):
                return prior_uuid
            # The catalog row disagrees with the registry: the curator
            # edited the row's uuid on purpose. Either event that can carry
            # it (supersede, or reclaim for a handed-over key) needs a UUID
            # new to the registry outright.
            replacement_owner = registry.uuid_owner.get(
                uuid_module.UUID(prior_uuid).int
            )
            if replacement_owner is not None and handed_over:
                raise SystemExit(
                    f"identity {canon_key} handed its lineage over and "
                    "this row cannot hand over a lineage to it. The catalog row's "
                    f"uuid {prior_uuid} is already known to the registry "
                    f"(first bound to {replacement_owner}) — a reclaimed "
                    "identity is a NEW series and mints fresh: give the "
                    "row an unregistered uuid, or preserve any curated aliases "
                    "before deleting the row to reclaim with a fresh uuid"
                )
            if replacement_owner is not None:
                raise SystemExit(
                    f"identity {canon_key} would supersede to uuid "
                    f"{prior_uuid}, which the registry already knows "
                    f"(first bound to {replacement_owner}) — superseding "
                    "UUIDs must be new"
                )
            # The grammar refuses the revive a supersede would need on a
            # retired, consumed binding. The row's uuid starts the key's new
            # lineage through a reclaim instead, as the handed-over branch
            # below does with a fresh uuid. No live binding changes, so no
            # remint ceremony applies.
            if handed_over:
                return _plan_reclaim(canon_key, geography, entity, prior_uuid)
            # A retired binding is revived first so the event chain stays
            # valid (revives are staged before supersedes). The supersede
            # is the gated remint.
            if not registry.is_live(canon_key):
                plan["revives"].append(
                    dict(
                        _registry_event(
                            canon_key[0], geography, entity, binding
                        ),
                        revived=True,
                    )
                )
            plan["supersedes"].append(
                _registry_event(
                    canon_key[0], geography, entity, prior_uuid, binding
                )
            )
            return prior_uuid
        if binding and not handed_over:
            if not registry.is_live(canon_key):
                # A retired identity is being observed again: same UUID,
                # explicit revive event (no ceremony — resuming an identity
                # never changes a binding).
                plan["revives"].append(
                    dict(
                        _registry_event(
                            canon_key[0], geography, entity, binding
                        ),
                        revived=True,
                    )
                )
            return binding
        if binding:
            # The identity handed its lineage to a successor and the row
            # carries no UUID of its own (or carries exactly the one that
            # was handed over): reclaim on a fresh UUID.
            return _plan_reclaim(
                canon_key, geography, entity, str(uuid_module.uuid4())
            )
        row_uuid = prior_uuid if prior_uuid else str(uuid_module.uuid4())
        owner_key = registry.uuid_owner.get(uuid_module.UUID(row_uuid).int)
        if owner_key is not None:
            if prior is not None and _plan_enrichment(
                prior, canon_key, geography, entity, row_uuid
            ):
                return row_uuid
            raise SystemExit(
                f"identity {canon_key} would mint uuid {row_uuid}, which "
                f"the registry already knows (first bound to {owner_key}) "
                "— UUID reuse "
                "requires an explicit ceremony (merge via curated alias + "
                "--allow-remint, or placeholder enrichment)"
            )
        plan["mints"].append(
            _registry_event(canon_key[0], geography, entity, row_uuid)
        )
        return row_uuid

    all_suspects: set[str] = set()
    stripped_map: dict[str, set[str]] = {}
    # concept -> identifier field -> strip shape -> spelling -> kinds
    strips: dict[str, dict[str, dict[str, dict[str, set[str]]]]] = {}
    for canon_key in sorted(canonical):
        bucket = canonical[canon_key]
        concept, _, _ = canon_key
        prior = bucket["prior"]
        row_uuid = claim_uuid(
            resolve_uuid(canon_key, prior, bucket["geography"], bucket["entity"]),
            canon_key,
        )
        curated_aliases = (
            set(prior.get("aliases", [])) - released_names.get(prior["uuid"], set())
            if prior
            else set()
        )
        curated_aliases |= returned_names.get(canon_key, set())
        aliases = sorted((bucket["concepts"] | curated_aliases) - {concept})
        all_suspects.update(bucket["suspects"])
        for segment in bucket["stripped"]:
            stripped_map.setdefault(segment, set()).add(concept)
        for (field, shape, segment), kinds in bucket["strips"].items():
            strips.setdefault(concept, {}).setdefault(field, {}).setdefault(
                shape, {}
            ).setdefault(segment, set()).update(kinds)
        series.append({
            "uuid": row_uuid,
            "concept": concept,
            "family_patterns": sorted(bucket["patterns"]),
            "status": "observed",
            "unit": _sole(bucket["units"], "unit", canon_key),
            "cadence": _sole(bucket["period_types"], "cadence", canon_key),
            "geography": bucket["geography"],
            "entity": bucket["entity"],
            "sources": sorted(bucket["sources"]),
            "aliases": aliases,
            "source_concepts": sorted(bucket["source_concepts"]),
            "rid_patterns": sorted(bucket["rid_patterns"]),
            "first_observed_period": min(bucket["period_values"], default=None),
            "last_observed_period": max(bucket["period_values"], default=None),
            "observation_count": bucket["count"],
        })

    docket_raw = b""
    if docket_path is not None:
        docket_raw = docket_path.read_bytes()
        docket = json.loads(
            docket_raw.decode(),
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_json_constants,
        )
        docket_series = docket.get("series")
        if not isinstance(docket_series, list):
            raise SystemExit("docket.series must be a list")
        for entry in docket_series:
            if not isinstance(entry, dict) or not isinstance(
                entry.get("series"), str
            ) or not entry["series"]:
                raise SystemExit(
                    "every docket entry must be an object with a nonempty "
                    f"string 'series': {json.dumps(entry)[:120]}"
                )
        alias_tally = Counter(alias for row in series for alias in row["aliases"])
        built_canonicals = {row["concept"] for row in series}
        name_rows: dict[str, list[dict]] = {}
        for row in series:
            name_rows.setdefault(row["concept"], []).append(row)
            for alias in row["aliases"]:
                if alias_tally[alias] == 1 and alias not in built_canonicals:
                    name_rows.setdefault(alias, []).append(row)
        seen_docket_names: set[str] = set()
        for entry in docket_series:
            concept = entry["series"]
            reserved = _reserved_segment_problem(concept)
            if reserved:
                raise SystemExit(f"docket entry: {reserved}")
            if concept in seen_docket_names:
                raise SystemExit(
                    f"duplicate docket series id {concept!r} — docket names "
                    "must be unique or claiming becomes order-dependent"
                )
            seen_docket_names.add(concept)
            raw_extras = entry.get("extras")
            if raw_extras is not None and not isinstance(raw_extras, dict):
                raise SystemExit(
                    f"docket entry {concept}: extras must be an object"
                )
            target_unit = (raw_extras or {}).get("targetUnit")
            if target_unit is not None and (
                not isinstance(target_unit, str) or not target_unit
            ):
                raise SystemExit(
                    f"docket entry {concept}: extras.targetUnit must be a "
                    "nonempty string or null"
                )
            cadence_word = entry.get("cadence")
            if cadence_word not in CADENCE_TO_PERIOD_TYPE:
                raise SystemExit(
                    f"docket cadence {cadence_word!r} for {concept} has no "
                    "period-type mapping; extend CADENCE_TO_PERIOD_TYPE"
                )
            extras = entry.get("extras") or {}
            country = extras.get("country")
            geography = None
            if country is not None:
                geography = COUNTRY_GEOGRAPHY.get(country)
                if geography is None:
                    raise SystemExit(
                        f"docket entry {concept} has country {country!r} with "
                        "no geography mapping; extend COUNTRY_GEOGRAPHY"
                    )
            # A name claim only counts within the entry's declared
            # dimension: a GB observation must not swallow a US docket
            # entry of the same name.
            claimants = name_rows.get(concept, [])
            if geography is not None:
                claimants = [
                    row
                    for row in claimants
                    if (
                        (row.get("geography") or {}).get("level"),
                        (row.get("geography") or {}).get("id"),
                    ) == (geography["level"], geography["id"])
                ]
            if claimants:
                continue
            key = (concept, _geo_key(geography), _entity_key(None))
            prior = existing.match(key, {concept}, geography, None)
            row_uuid = claim_uuid(
                resolve_uuid(key, prior, geography, None), key
            )
            curated_aliases = set(prior.get("aliases", [])) if prior else set()
            if prior and prior["uuid"] == row_uuid and prior["concept"] != concept:
                curated_aliases.add(prior["concept"])
            docket_row = {
                "uuid": row_uuid,
                "concept": concept,
                "family_patterns": [family_pattern(concept)],
                "status": "docket-only",
                "unit": extras.get("targetUnit"),
                "cadence": CADENCE_TO_PERIOD_TYPE[cadence_word],
                "geography": geography,
                "entity": None,
                "sources": [],
                "aliases": sorted(curated_aliases - {concept}),
                "source_concepts": [],
                "rid_patterns": [],
                "first_observed_period": None,
                "last_observed_period": None,
                "observation_count": 0,
            }
            series.append(docket_row)
            name_rows.setdefault(concept, []).append(docket_row)

    series.sort(key=lambda row: (
        row["concept"],
        _geo_key(row.get("geography")),
        _entity_key(row.get("entity")),
    ))

    # Liveness is IDENTITY-AWARE: every live registry binding must have a
    # catalog row at exactly its identity carrying exactly its UUID. A
    # binding losing that (row deleted, identity re-keyed, observations
    # absorbed by a curated merge) needs an explicit retire — the gap that
    # let re-keyed identities swap or shed UUIDs while their old values
    # lingered elsewhere in the catalog is closed by matching on the pair,
    # never on bare UUID membership.
    row_uuid_by_key = {
        (r["concept"], _geo_key(r.get("geography")), _entity_key(r.get("entity"))):
            r["uuid"]
        for r in series
    }
    new_uuids = {r["uuid"] for r in series}
    planned_keys = {
        UuidRegistry.entry_key(event)
        for event in plan["supersedes"] + plan["enrich_retires"]
    }
    retire_keys: set[tuple[str, str, str]] = set()
    for key, entry in registry.live_bindings():
        if row_uuid_by_key.get(key) == entry["uuid"]:
            continue
        if key in planned_keys:
            continue
        plan["retire_pending"].append(
            dict(
                _registry_event(
                    entry["concept"],
                    entry.get("geography"),
                    entry.get("entity"),
                    entry["uuid"],
                ),
                retired=True,
            )
        )
        retire_keys.add(key)

    # Existing rows whose UUID would vanish without any registry binding to
    # retire (handcrafted states only; every written catalog registers).
    for prior_key, prior_row in sorted(existing.by_identity.items()):
        if prior_key in row_uuid_by_key:
            continue
        if prior_row["uuid"] in new_uuids:
            continue  # lineage survives on another identity (merge/enrich)
        if prior_key in retire_keys:
            continue
        plan["dropped"].append((prior_key, prior_row["uuid"]))

    for kind in (
        "enrich_retires", "mints", "revives", "supersedes", "retire_pending",
    ):
        plan[kind].sort(
            key=lambda e: (e["concept"], _geo_key(e["geography"]),
                           _entity_key(e["entity"]))
        )

    canonical_names: dict[str, list[dict]] = {}
    for row in series:
        canonical_names.setdefault(row["concept"], []).append(row)
    alias_counts = Counter(alias for row in series for alias in row["aliases"])
    for row in series:
        row_dim = (_geo_key(row.get("geography")),
                   _entity_key(row.get("entity")))
        for alias in row["aliases"]:
            for other in canonical_names.get(alias, []):
                other_dim = (_geo_key(other.get("geography")),
                             _entity_key(other.get("entity")))
                if other is not row and other_dim == row_dim:
                    raise SystemExit(
                        f"alias {alias!r} on {row['concept']!r} names the "
                        f"canonical concept of {other['uuid']} in the same "
                        "geography/entity — contradictory curation: finish "
                        "the merge (delete the absorbed row) or drop the "
                        "alias"
                    )
    # An alias is ambiguous when the NAME resolves to more than one row —
    # via multiple alias holders or by colliding with any canonical
    # concept. Ambiguous names never drive inheritance or docket claims.
    ambiguous_aliases = sorted(
        alias
        for alias, count in alias_counts.items()
        if count > 1 or alias in canonical_names
    )

    catalog = {
        "comment": (
            "Canonical series catalog. One row per (concept, geography "
            "level/id/vintage, entity) identity. UUID authority is the "
            "append-only ledger/series_uuid_registry.jsonl (digest below): "
            "a uuid is minted once, inherited from the registry on every "
            "regeneration, and changes only through explicit, chained "
            "supersede/retire/revive/succeeds events recorded there "
            "(live bindings and rows stay in bijection). Consumers "
            "reference series by uuid or concept only. Regenerate with "
            "scripts/build_series_catalog.py; verify with --check. Aliases "
            "are curated identity statements (plus observed spellings of "
            "the same identity) and inherit only within one (geography, "
            "entity) slice; aliases listed in ambiguous_aliases match "
            "multiple rows and never drive inheritance. source_concepts "
            "are publisher labels — provenance, never identity. Cross-"
            "spelling and cross-vintage merges are manual curation: delete "
            "the absorbed row, alias its concept on the survivor, "
            "regenerate with --allow-remint."
        ),
        "generator_version": GENERATOR_VERSION,
        "observations_sha256": hashlib.sha256(raw).hexdigest(),
        "observation_rows": len(rows),
        "current_assertion_rows": len(current_rows),
        "docket_seed_sha256": (
            hashlib.sha256(docket_raw).hexdigest() if docket_raw else None
        ),
        **(
            {"entity_folds_sha256": hashlib.sha256(folds_raw).hexdigest()}
            if folds_raw is not None
            else {}
        ),
        "uuid_registry_sha256": None,
        "suspect_segments": sorted(all_suspects),
        "stripped_segments": {
            segment: sorted(stripped_map[segment])
            for segment in sorted(stripped_map)
        },
        "ambiguous_aliases": ambiguous_aliases,
        "series": series,
    }
    plan["entity_folds_applied"] = {
        json.dumps(list(key)): count for key, count in sorted(folds_applied.items())
    }
    plan["strips"] = {
        concept: {
            field: {
                shape: {
                    segment: sorted(by_segment[segment])
                    for segment in sorted(by_segment)
                }
                for shape, by_segment in sorted(by_shape.items())
            }
            for field, by_shape in sorted(by_field.items())
        }
        for concept, by_field in sorted(strips.items())
    }
    return catalog, plan


def render(catalog: dict) -> str:
    return json.dumps(
        catalog, indent=2, ensure_ascii=False, allow_nan=False
    ) + "\n"


def validate_uuids(catalog: dict) -> list[str]:
    """Canonical-form, version, and parsed-value-uniqueness problems."""
    problems: list[str] = []
    seen: dict[int, str] = {}
    for row in catalog.get("series", []):
        value = row.get("uuid", "")
        concept = row.get("concept", "?")
        problem = canonical_uuid_problem(value)
        if problem:
            problems.append(f"{concept}: {problem}")
            if not isinstance(value, str):
                continue
            try:
                parsed = uuid_module.UUID(value).int
            except ValueError:
                continue
        else:
            parsed = uuid_module.UUID(value).int
        if parsed in seen:
            problems.append(
                f"uuid {value} duplicates {seen[parsed]} (same 128-bit "
                f"value) on {concept}"
            )
        else:
            seen[parsed] = concept
    return problems


def registry_agreement_problems(
    catalog: dict, registry: UuidRegistry
) -> list[str]:
    """Catalog/registry disagreements, in both directions.

    Catalog rows and live registry bindings must be in BIJECTION: each
    row's identity is bound to exactly its UUID, and each live binding has
    a catalog row at exactly its identity with exactly its UUID. Matching
    on the (identity, uuid) pair — never on bare UUID membership — is what
    makes re-keyed or swapped identities loud.
    """
    problems = []
    row_uuid_by_key: dict[tuple[str, str, str], str] = {}
    for row in catalog.get("series", []):
        key = (
            row["concept"],
            _geo_key(row.get("geography")),
            _entity_key(row.get("entity")),
        )
        row_uuid_by_key[key] = row.get("uuid")
        binding = registry.binding(key)
        if binding is None:
            problems.append(f"{key}: no registry binding for uuid {row['uuid']}")
        elif binding != row["uuid"]:
            problems.append(
                f"{key}: catalog uuid {row['uuid']} != registry binding "
                f"{binding}"
            )
        elif not registry.is_live(key):
            problems.append(
                f"{key}: catalog row uses a RETIRED binding "
                f"{row['uuid']} (regenerate to record the revive)"
            )
    for key, entry in registry.live_bindings():
        if row_uuid_by_key.get(key) != entry["uuid"]:
            problems.append(
                f"{key}: live binding {entry['uuid']} has no catalog row at "
                "its identity — retire or supersede it explicitly"
            )
    return problems


def _is_strippable_spelling(segment: str) -> bool:
    # A grammar token, or the bare year period_token_variants derives for
    # annual rows (bare years are deliberately outside the grammar).
    return is_period_segment(segment) or (
        segment.isascii() and segment.isdigit() and len(segment) == 4
        and _valid_year(int(segment))
    )


def strip_records(
    strips: dict[str, dict[str, dict[str, dict[str, list[str]]]]],
) -> dict[tuple[str, str, str, str], set[str]]:
    """Flatten a ``strips`` map (concept -> field -> shape -> spelling ->
    kinds) to ``{(concept, field, shape, spelling): kinds}``."""
    return {
        (concept, field, shape, spelling): set(kinds)
        for concept, by_field in strips.items()
        for field, by_shape in by_field.items()
        for shape, by_spelling in by_shape.items()
        for spelling, kinds in by_spelling.items()
    }


def stripped_segment_review_problems(
    stripped_segments: dict[str, list[str]],
    strips: dict[str, dict[str, dict[str, dict[str, list[str]]]]],
    reviewed: dict[str, dict[str, dict[str, dict[str, list[str]]]]],
) -> list[str]:
    """Period strips in a catalog that no curator has reviewed.

    ``stripped_segments`` is the catalog's audit map (spelling -> canonical
    concepts) and ``strips`` the build plan's account of the same strips:
    canonical concept -> identifier field -> ``strip_shape`` -> spelling ->
    ``classify_segments`` kinds. ``reviewed`` has the shape of ``strips``:
    the decisions a curator has made, with the kinds each strip had when
    reviewed.

    A decision covers one field of one concept in one shape. A strip
    outside ``reviewed`` needs no new review only when it continues one:
    the same concept already has a reviewed strip in the SAME field and
    the SAME shape (so the identifier differs from a reviewed one only in
    the digits and month words of its stripped segments: in practice the
    next week or month, written the same way, in the same place), and
    every current observation behind it spells its own declared period
    directly (kind ``derived`` only). Everything else is reported, one
    line per problem, sorted:

    * a reviewed strip that is gone (superseded observations, curation, or
      a builder change);
    * a reviewed strip that gained a kind it was not reviewed under;
    * a strip in a shape its concept has no reviewed strip of, in that
      field — a new series, a new identifier shape (a period spelled in a
      new field or position, a new spelling template, a new kept segment),
      or a statute, cohort, or edition label that happens to spell the
      row's own period, which only a curator can tell apart;
    * an unreviewed ``overlap`` strip, where identifier and declared period
      disagree in granularity (the case ``classify_segments`` flags as
      mechanically ambiguous);
    * a stripped spelling that is not a period token or does not fill a
      slot of its shape, or a strip the plan and the catalog disagree
      about.

    >>> shape = "us.dol.initial_claims.sa.{P:week_9999-99-99}"
    >>> reviewed = {"us.dol.initial_claims.sa": {"source_record_id": {
    ...     shape: {"week_2026-08-22": ["derived"]}}}}
    >>> segments = {
    ...     "week_2026-08-22": ["us.dol.initial_claims.sa"],
    ...     "week_2026-08-29": ["us.dol.initial_claims.sa"],
    ... }
    >>> strips = {"us.dol.initial_claims.sa": {"source_record_id": {shape: {
    ...     "week_2026-08-22": ["derived"], "week_2026-08-29": ["derived"]}}}}
    >>> stripped_segment_review_problems(segments, strips, reviewed)
    []
    >>> by_spelling = strips["us.dol.initial_claims.sa"]["source_record_id"]
    >>> by_spelling[shape]["week_2026-08-29"] = ["overlap"]
    >>> stripped_segment_review_problems(segments, strips, reviewed)
    ... # doctest: +ELLIPSIS
    ["'week_2026-08-29' on 'us.dol.initial_claims.sa': unreviewed overlap..."]
    """
    problems: list[str] = []
    catalog_pairs = {
        (spelling, concept)
        for spelling, concepts in stripped_segments.items()
        for concept in concepts
    }
    live = strip_records(strips)
    decided = strip_records(reviewed)
    reviewed_shapes = {key[:3] for key in decided}
    plan_pairs = {(spelling, concept) for concept, _, _, spelling in live}

    def report(spelling: str, concept: str, message: str) -> None:
        problems.append(f"{spelling!r} on {concept!r}: {message}")

    for spelling, concept in catalog_pairs ^ plan_pairs:
        where = "catalog" if (spelling, concept) in catalog_pairs else (
            "build plan"
        )
        report(spelling, concept, f"strip appears only in the {where}")
    for concept, field, shape, spelling in decided.keys() - live.keys():
        report(
            spelling, concept,
            f"reviewed strip in {field} shape {shape!r} is gone from the "
            "catalog — a superseded observation, curation, or a builder "
            "change; re-review and update the reviewed map",
        )
    for key, kinds in live.items():
        concept, field, shape, spelling = key
        if (spelling, concept) not in catalog_pairs:
            continue
        where = f"{field} shape {shape!r}"
        if not _is_strippable_spelling(spelling):
            report(spelling, concept, "stripped spelling is not a period token")
        if period_spelling_template(spelling) not in shape_slot_templates(
            shape
        ):
            report(
                spelling, concept,
                f"stripped spelling fills no slot of its {where}",
            )
        if key in decided:
            gained = kinds - decided[key]
            if gained:
                report(
                    spelling, concept,
                    f"reviewed strip in {where} gained kinds "
                    f"{sorted(gained)} — an observation now spells this "
                    "period through a different declared period; review it",
                )
            continue
        if kinds - {"derived"}:
            report(
                spelling, concept,
                f"unreviewed overlap strip (kinds {sorted(kinds)}) in "
                f"{where} — the identifier names a window that only "
                "overlaps its row's declared period; review it",
            )
        if key[:3] not in reviewed_shapes:
            report(
                spelling, concept,
                f"first strip in {where} for this concept — confirm it is "
                "a period label, not a statute, cohort, or edition label, "
                "and add it to the reviewed map",
            )
    return sorted(set(problems))


# Who may record a machine move of the identity anchor. A move is accepted
# only when identity_anchor_problems re-derives it, so the name is
# provenance, not authority.
IDENTITY_ANCHOR_MOVERS = ("thesis-resolver",)
IDENTITY_ANCHOR_KEYS = {"comment", "sha256", "move"}
IDENTITY_ANCHOR_MOVE_KEYS = {"by", "from_sha256", "run_url", "events"}
IDENTITY_ANCHOR_EVENT_KEYS = {
    "mint": {"event", "uuid", "concept", "geography", "entity"},
    "enrich": {
        "event", "uuid", "concept", "geography", "entity",
        "placeholder_geography",
    },
}
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")


def identity_anchor_line(
    uuid: str, concept: str, geography: dict | None, entity: dict | None,
) -> str:
    """One catalog row's identity tuple as the anchor digests it."""
    return json.dumps([uuid, concept, _geo_key(geography), _entity_key(entity)])


def identity_anchor_lines(series: list[dict]) -> list[str]:
    """The sorted identity tuples of a catalog's rows."""
    return sorted(
        identity_anchor_line(
            row["uuid"], row["concept"], row.get("geography"),
            row.get("entity"),
        )
        for row in series
    )


def identity_anchor_digest(lines: list[str]) -> str:
    """The anchor digest of sorted identity tuples."""
    return hashlib.sha256("\n".join(sorted(lines)).encode()).hexdigest()


def _geography_admits(placeholder: dict | None, observed: dict) -> bool:
    # The enrichment rule of _plan_enrichment: the placeholder has no
    # geography yet, or the observed level and id with no vintage or the
    # same vintage.
    if placeholder is None:
        return True
    return (placeholder.get("level"), placeholder.get("id")) == (
        observed.get("level"), observed.get("id"),
    ) and placeholder.get("vintage") in (None, observed.get("vintage"))


def _full_identity_part(value: object, keys: tuple[str, ...]) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == set(keys)
        and all(isinstance(value[key], str) and value[key] for key in keys[:2])
    )


def identity_anchor_problems(series: list[dict], anchor: dict) -> list[str]:
    """Why ``series`` does not match the reviewed identity anchor.

    ``anchor`` is tests/fixtures/series_catalog/identity_anchor.json.
    ``sha256`` is the identity_anchor_digest of the catalog's rows, so
    changing any live binding, or adding or retiring one, moves it and must
    be pinned in the same diff. ``move`` says who moved it last:

    * ``null``: a curator, who reviewed the diff. The reasons are in the
      comment history of test_identity_uuid_map_matches_reviewed_anchor.
    * a machine move: ``by`` (one of IDENTITY_ANCHOR_MOVERS), ``run_url``,
      ``from_sha256`` and ``events``. It stands only when undoing its events
      on the current tuples gives exactly ``from_sha256``, and every event is
      one a first observation may cause: a ``mint`` of a full identity (a
      geography and an entity) under a UUID the prior tuples do not hold, or
      an ``enrich`` of a docket placeholder (no entity) whose
      ``placeholder_geography`` admits the new geography, re-keyed under the
      same UUID and concept. Relative to ``from_sha256``, a remint, a
      supersede, a retire, an entity change on a full identity or any
      unrecorded change is reported.

    This function sees only the current catalog, so it cannot tell whether
    ``from_sha256`` is where the branch really was: a record that names a
    false origin is consistent with itself. identity_anchor_continuity_
    problems closes that, and CI runs it against the comparison base.

    >>> geo = {"level": "country", "id": "US", "vintage": "current"}
    >>> ent = {"name": "economy", "role": "aggregate"}
    >>> before = [{"uuid": "u1", "concept": "a", "geography": None,
    ...            "entity": None}]
    >>> after = [{"uuid": "u1", "concept": "a", "geography": geo,
    ...           "entity": ent}]
    >>> move = {"by": "thesis-resolver", "run_url": None,
    ...         "from_sha256": identity_anchor_digest(
    ...             identity_anchor_lines(before)),
    ...         "events": [{"event": "enrich", "uuid": "u1", "concept": "a",
    ...                     "geography": geo, "entity": ent,
    ...                     "placeholder_geography": None}]}
    >>> anchor = {"comment": "c", "sha256": identity_anchor_digest(
    ...     identity_anchor_lines(after)), "move": move}
    >>> identity_anchor_problems(after, anchor)
    []
    >>> move["events"][0]["concept"] = "b"
    >>> identity_anchor_problems(after, anchor)[0]
    'identity anchor move: enrich of u1 (b) is not a current catalog row'
    """
    if not isinstance(anchor, dict) or set(anchor) != IDENTITY_ANCHOR_KEYS:
        keys = sorted(IDENTITY_ANCHOR_KEYS)
        return [f"identity anchor fixture must hold exactly {keys}"]
    pinned = anchor["sha256"]
    if not isinstance(pinned, str) or not _SHA256_HEX.fullmatch(pinned):
        return ["identity anchor sha256 is not a lowercase hex SHA-256"]
    current = identity_anchor_lines(series)
    problems: list[str] = []
    digest = identity_anchor_digest(current)
    if digest != pinned:
        problems.append(
            f"identity anchor moved: the catalog digests to {digest}, the "
            f"fixture pins {pinned}. Review the binding changes and pin the "
            "new digest with move null, explaining it in the test's history"
        )
    move = anchor["move"]
    if move is None:
        return problems
    if not isinstance(move, dict) or set(move) != IDENTITY_ANCHOR_MOVE_KEYS:
        keys = sorted(IDENTITY_ANCHOR_MOVE_KEYS)
        return problems + [f"identity anchor move must hold exactly {keys}"]
    if move["by"] not in IDENTITY_ANCHOR_MOVERS:
        problems.append(f"identity anchor move by unknown mover {move['by']!r}")
    run_url = move["run_url"]
    if run_url is not None and not (
        isinstance(run_url, str) and run_url.startswith("https://github.com/")
    ):
        problems.append("identity anchor move run_url is not a GitHub URL")
    origin = move["from_sha256"]
    if not isinstance(origin, str) or not _SHA256_HEX.fullmatch(origin):
        return problems + ["identity anchor move from_sha256 is not a SHA-256"]
    events = move["events"]
    if not isinstance(events, list) or not events:
        return problems + ["identity anchor move records no events"]
    # The digest covers the list, duplicates included, while the undo below
    # works on sets, so a repeated row or a UUID on two rows would let a
    # move hide a change. A machine move needs every row to be distinct.
    current_uuids = [json.loads(line)[0] for line in current]
    current_identities = [json.dumps(json.loads(line)[1:]) for line in current]
    if (
        len(set(current)) != len(current)
        or len(set(current_uuids)) != len(current_uuids)
        or len(set(current_identities)) != len(current_identities)
    ):
        repeated = (
            "identity anchor move over a catalog that repeats a row, a UUID "
            "or an identity"
        )
        return problems + [repeated]
    current_set = set(current)
    prior = set(current)
    seen: set[str] = set()
    order: list[tuple[str, str]] = []
    mints: list[str] = []
    for event in events:
        kind = event.get("event") if isinstance(event, dict) else None
        if (
            not isinstance(kind, str)
            or kind not in IDENTITY_ANCHOR_EVENT_KEYS
            or set(event) != IDENTITY_ANCHOR_EVENT_KEYS[kind]
        ):
            problems.append(
                f"identity anchor move: malformed event {event!r}"
            )
            continue
        uuid, concept = event["uuid"], event["concept"]
        if not (isinstance(uuid, str) and isinstance(concept, str)):
            problems.append(f"identity anchor move: malformed event {event!r}")
            continue
        order.append((concept, uuid))
        label = f"{kind} of {uuid} ({concept})"
        if uuid in seen:
            problems.append(f"identity anchor move: {label} repeats a UUID")
            continue
        seen.add(uuid)
        geography, entity = event["geography"], event["entity"]
        if not (
            _full_identity_part(geography, ("level", "id", "vintage"))
            and _full_identity_part(entity, ("name", "role"))
        ):
            problems.append(
                f"identity anchor move: {label} does not land on a full "
                "identity (a geography and an entity)"
            )
            continue
        after = identity_anchor_line(uuid, concept, geography, entity)
        if after not in current_set:
            problems.append(
                f"identity anchor move: {label} is not a current catalog row"
            )
            continue
        prior.discard(after)
        if kind == "mint":
            mints.append(uuid)
            continue
        placeholder = event["placeholder_geography"]
        if placeholder is not None and not _full_identity_part(
            placeholder, ("level", "id", "vintage")
        ):
            problems.append(
                f"identity anchor move: {label} has a malformed "
                "placeholder_geography"
            )
            continue
        if not _geography_admits(placeholder, geography):
            problems.append(
                f"identity anchor move: {label} lands on a geography its "
                "placeholder does not admit"
            )
            continue
        prior.add(identity_anchor_line(uuid, concept, placeholder, None))
    if order != sorted(order):
        problems.append(
            "identity anchor move events are not sorted by (concept, uuid)"
        )
    # Defensive: with rows, UUIDs and identities unique in the current
    # catalog (checked above), a mint cannot reuse a prior UUID or identity;
    # these checks keep that true if the uniqueness rule is ever relaxed.
    prior_uuids = [json.loads(line)[0] for line in prior]
    prior_identities = {json.dumps(json.loads(line)[1:]) for line in prior}
    for uuid in mints:
        if uuid in prior_uuids:
            problems.append(
                f"identity anchor move: mint of {uuid} reuses a UUID the "
                "prior catalog holds"
            )
    for event in events:
        if isinstance(event, dict) and event.get("event") == "mint":
            identity = json.dumps([
                event.get("concept"),
                _geo_key(event.get("geography")),
                _entity_key(event.get("entity")),
            ])
            if identity in prior_identities:
                problems.append(
                    f"identity anchor move: mint of {event.get('uuid')} repeats "
                    "an identity the prior catalog already binds"
                )
    if len(prior_uuids) != len(set(prior_uuids)):
        problems.append(
            "identity anchor move: undoing its events leaves a UUID on two "
            "identities"
        )
    if identity_anchor_digest(sorted(prior)) != origin:
        problems.append(
            "identity anchor move: undoing its events does not give "
            f"from_sha256 {origin}"
        )
    return problems


def identity_anchor_continuity_problems(
    base_anchor: dict | None,
    anchor: dict,
    base_registry_uuids: set[str] | None = None,
) -> list[str]:
    """Why a machine move does not continue from the comparison base.

    ``base_anchor`` is the base commit's identity_anchor.json (None when it
    has none) and ``base_registry_uuids`` every UUID in the base's registry.
    A move that changes the pin must start from the base's pin, and none of
    its mints may take a UUID the base registry already holds (a retired
    UUID brought back is a revive, a curator's call). A pin the change
    leaves alone carries the base's record over and needs nothing here.

    >>> base = {"sha256": "a" * 64, "move": None}
    >>> moved = {"sha256": "b" * 64, "move": {"from_sha256": "c" * 64,
    ...                                       "events": []}}
    >>> identity_anchor_continuity_problems(base, moved)  # doctest: +ELLIPSIS
    ['identity anchor move starts from ccc... but the base pins aaa...']
    """
    move = anchor.get("move") if isinstance(anchor, dict) else None
    if not isinstance(move, dict):
        return []
    base_pin = base_anchor.get("sha256") if isinstance(base_anchor, dict) else None
    if base_pin is not None and anchor.get("sha256") == base_pin:
        return []
    problems: list[str] = []
    origin = move.get("from_sha256")
    if base_pin is None:
        problems.append(
            "identity anchor move with no base pin to continue: the base "
            "has no identity anchor fixture"
        )
    elif origin != base_pin:
        problems.append(
            f"identity anchor move starts from {origin} but the base pins "
            f"{base_pin}"
        )
    for event in move.get("events") or []:
        if (
            isinstance(event, dict)
            and event.get("event") == "mint"
            and base_registry_uuids is not None
            and event.get("uuid") in base_registry_uuids
        ):
            problems.append(
                f"identity anchor move: mint of {event.get('uuid')} reuses a "
                "UUID the base registry already holds"
            )
    return problems


def git_head_bytes(path: pathlib.Path) -> bytes | None:
    """The file's committed HEAD content, or None when unavailable."""
    try:
        toplevel = subprocess.run(
            ["git", "-C", str(path.resolve().parent), "rev-parse",
             "--show-toplevel"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        rel = path.resolve().relative_to(pathlib.Path(toplevel)).as_posix()
        shown = subprocess.run(
            ["git", "-C", toplevel, "show", f"HEAD:{rel}"],
            capture_output=True, check=True,
        )
        return shown.stdout
    except (subprocess.CalledProcessError, FileNotFoundError, ValueError):
        return None


def append_only_problem(base: bytes, current: bytes) -> str | None:
    """Why ``current`` is not an append-only extension of ``base``."""
    if current.startswith(base):
        return None
    return (
        "registry is not an append-only extension of its prior committed "
        "content: existing lines were edited or removed"
    )


def _check_entity_folds_vs_head(path: pathlib.Path) -> None:
    """Refuse a seed that drops a fold its committed HEAD version holds.

    Undo a fold by marking it ``undone: true``; deleting the entry would drop
    the record the builder needs to hand absorbed spellings back.
    """
    head = git_head_bytes(path)
    if head is None:
        return
    try:
        head_folds = json.loads(head.decode("utf-8")).get("folds") or []
        head_keys = {entity_fold_key(f) for f in head_folds}
    except (UnicodeDecodeError, ValueError, AttributeError, KeyError, TypeError):
        return  # the committed seed is malformed; the loader reports that
    current_keys: set[tuple[str, str, str]] = set()
    if path.exists():
        current = json.loads(path.read_text(encoding="utf-8"))
        current_keys = {entity_fold_key(f) for f in current.get("folds") or []}
    dropped = sorted(head_keys - current_keys)
    if dropped:
        raise SystemExit(
            f"entity folds {path}: {dropped} are folds at HEAD but missing "
            "now — undo a fold by marking it undone: true, never by deleting it"
        )


def _check_registry_vs_head(registry: UuidRegistry) -> None:
    head = git_head_bytes(registry.path)
    if head is None:
        print(
            "note: no committed HEAD version of the registry to compare "
            "against (new file or not a git checkout)",
            file=sys.stderr,
        )
        return
    problem = append_only_problem(head, registry.raw)
    if problem:
        raise SystemExit(f"uuid registry vs HEAD: {problem}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", type=pathlib.Path, default=OBSERVATIONS)
    parser.add_argument("--catalog", type=pathlib.Path, default=CATALOG)
    parser.add_argument("--registry", type=pathlib.Path, default=UUID_REGISTRY)
    parser.add_argument(
        "--docket",
        type=pathlib.Path,
        default=DOCKET_SEED,
        help=(
            "Thesis docket seed for docket-only rows "
            "(default: the committed seed; pass a path to update it)"
        ),
    )
    parser.add_argument(
        "--entity-folds",
        type=pathlib.Path,
        default=None,
        help=(
            "curated entity-fold seed (default: seeds/entity_folds.json "
            "beside the catalog, i.e. ledger/seeds/entity_folds.json for "
            "the committed catalog)"
        ),
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if the committed catalog is not current for these inputs",
    )
    parser.add_argument(
        "--allow-remint",
        action="store_true",
        help=(
            "permit identities to change or lose their UUID; every change "
            "is recorded as a supersede event in the registry"
        ),
    )
    parser.add_argument(
        "--remint-note",
        default=None,
        help="required with --allow-remint: why the identity change is right",
    )
    parser.add_argument(
        "--verify-registry-append-only",
        type=pathlib.Path,
        default=None,
        metavar="BASE_FILE",
        help=(
            "verify the registry extends BASE_FILE byte-for-byte (CI runs "
            "this against the PR base's registry), then exit"
        ),
    )
    parser.add_argument(
        "--verify-anchor-move-from",
        type=pathlib.Path,
        default=None,
        metavar="BASE_ANCHOR",
        help=(
            "verify a machine move in --anchor starts from BASE_ANCHOR's pin "
            "(an empty file: the base has none) and mints no UUID in "
            "--anchor-base-registry (CI runs this against the comparison "
            "base), then exit"
        ),
    )
    parser.add_argument("--anchor", type=pathlib.Path, default=IDENTITY_ANCHOR)
    parser.add_argument(
        "--anchor-base-registry", type=pathlib.Path, default=None,
        metavar="BASE_REGISTRY",
    )
    args = parser.parse_args(argv)

    if args.verify_anchor_move_from is not None:
        if not args.anchor.exists():
            print("identity anchor vs base: ok (no identity anchor fixture)")
            return 0
        anchor = json.loads(args.anchor.read_text(encoding="utf-8"))
        base_raw = (
            args.verify_anchor_move_from.read_text(encoding="utf-8")
            if args.verify_anchor_move_from.exists()
            else ""
        )
        base_anchor = json.loads(base_raw) if base_raw.strip() else None
        base_uuids = None
        if args.anchor_base_registry is not None:
            base_uuids = set()
            if args.anchor_base_registry.exists():
                for line in args.anchor_base_registry.read_text(
                    encoding="utf-8"
                ).splitlines():
                    if line.strip():
                        entry = json.loads(line)
                        if isinstance(entry, dict) and isinstance(
                            entry.get("uuid"), str
                        ):
                            base_uuids.add(entry["uuid"])
        problems = identity_anchor_continuity_problems(
            base_anchor, anchor, base_uuids
        )
        for problem in problems:
            sys.stderr.write(problem + "\n")
        if problems:
            return 1
        print("identity anchor vs base: ok")
        return 0

    if args.verify_registry_append_only is not None:
        registry = UuidRegistry.load(args.registry)
        base = (
            args.verify_registry_append_only.read_bytes()
            if args.verify_registry_append_only.exists()
            else b""
        )
        problem = append_only_problem(base, registry.raw)
        if problem:
            sys.stderr.write(problem + "\n")
            return 1
        print(
            f"registry append-only vs base: ok "
            f"({len(registry.entries)} entries)"
        )
        return 0

    if not args.observations.exists():
        raise SystemExit(f"observations missing: {args.observations}")
    if args.docket is None or not args.docket.exists():
        raise SystemExit(
            f"docket seed missing: {args.docket} — the seed is a pinned "
            "input; a catalog regenerated without it silently drops every "
            "docket-only series, so this is always a hard error"
        )
    registry = UuidRegistry.load(args.registry)
    _check_registry_vs_head(registry)

    existing = ExistingCatalog(args.catalog)
    entity_folds = args.entity_folds or (
        args.catalog.parent / "seeds" / "entity_folds.json"
    )
    _check_entity_folds_vs_head(entity_folds)
    catalog, plan = build_catalog(
        args.observations, args.docket, existing, registry, entity_folds
    )

    identity_changes = [
        f"remint {UuidRegistry.entry_key(e)}: {e['supersedes']} -> {e['uuid']}"
        for e in plan["supersedes"]
    ] + [
        f"retire {UuidRegistry.entry_key(e)}: live binding {e['uuid']} "
        "would leave the catalog"
        for e in plan["retire_pending"]
    ] + [
        f"dropped {key}: uuid {row_uuid} would vanish from the catalog"
        for key, row_uuid in plan["dropped"]
    ]
    if existing.entity_folds_sha256 != catalog.get("entity_folds_sha256"):
        identity_changes.append(
            "entity-fold seed changed: "
            f"{existing.entity_folds_sha256 or 'none'} -> "
            f"{catalog.get('entity_folds_sha256') or 'none'} (folds move "
            "observations between lineages)"
        )
    if not existing.rows and registry.latest:
        # Without the prior catalog, curated naming and aliases are gone: a
        # renamed identity re-keys away from its registry binding and would
        # fresh-mint while the old binding goes dormant — a silent remint
        # that survives every append-only check. Rebuilding from a bare
        # registry is therefore itself a gated identity event.
        identity_changes.append(
            f"prior catalog missing while the registry holds "
            f"{len(registry.latest)} bindings — restore "
            f"{args.catalog} from git history (rebuilding without curated "
            "naming/alias memory can silently re-key renamed identities)"
        )

    if args.check:
        failures: list[str] = []
        if plan["mints"]:
            failures.append(
                f"{len(plan['mints'])} identities missing from the registry "
                "(regenerate to mint them)"
            )
        if plan["revives"]:
            failures.append(
                f"{len(plan['revives'])} retired identities observed again "
                "(regenerate to record the revive events)"
            )
        if plan["enrich_retires"]:
            failures.append(
                f"{len(plan['enrich_retires'])} docket placeholders enriched "
                "by observations (regenerate to record the retire/succeeds "
                "events)"
            )
        failures.extend(identity_changes)
        catalog["uuid_registry_sha256"] = registry.sha256()
        body = render(catalog)
        current_bytes = (
            args.catalog.read_bytes() if args.catalog.exists() else b""
        )
        current = current_bytes.decode("utf-8", errors="replace")
        if current_bytes != body.encode("utf-8"):
            failures.append(
                "series_catalog.json is stale for these inputs; regenerate "
                "with scripts/build_series_catalog.py"
            )
        if current:
            committed = json.loads(current)
            for problem in validate_uuids(committed):
                failures.append(f"uuid validation: {problem}")
            for problem in registry_agreement_problems(committed, registry):
                failures.append(f"registry agreement: {problem}")
            if committed.get("docket_seed_sha256") is None:
                failures.append("committed catalog has no docket seed digest")
        if failures:
            for failure in failures:
                sys.stderr.write(failure + "\n")
            return 1
        print(f"catalog current: {len(catalog['series'])} series")
        return 0

    if identity_changes and not args.allow_remint:
        for change in identity_changes:
            sys.stderr.write(f"identity change requires --allow-remint: "
                             f"{change}\n")
        sys.stderr.write(
            "refusing to write: existing identities would change or lose "
            "their UUID; rerun with --allow-remint --remint-note '...' if "
            "this is deliberate curation\n"
        )
        return 1
    if args.allow_remint:
        if not (args.remint_note and args.remint_note.strip()):
            raise SystemExit("--allow-remint requires --remint-note")
        for event in plan["supersedes"] + plan["retire_pending"]:
            event["note"] = args.remint_note.strip()

    problems = validate_uuids(catalog)
    if problems:
        for problem in problems:
            sys.stderr.write(f"uuid validation: {problem}\n")
        return 1

    registry = registry.stage(
        plan["enrich_retires"]
        + plan["mints"]
        + plan["revives"]
        + plan["supersedes"]
        + plan["retire_pending"]
    )
    catalog["uuid_registry_sha256"] = registry.sha256()
    body = render(catalog)

    agreement = registry_agreement_problems(catalog, registry)
    if agreement:
        for problem in agreement:
            sys.stderr.write(f"registry agreement: {problem}\n")
        return 1

    registry.write()
    args.catalog.write_text(body, encoding="utf-8")
    observed = sum(1 for r in catalog["series"] if r["status"] == "observed")
    docket_only = sum(1 for r in catalog["series"] if r["status"] == "docket-only")
    print(
        f"wrote {args.catalog}: {len(catalog['series'])} series "
        f"({observed} observed, {docket_only} docket-only); "
        f"suspects={len(catalog['suspect_segments'])}, "
        f"ambiguous_aliases={len(catalog['ambiguous_aliases'])}, "
        f"minted={len(plan['mints'])}, superseded={len(plan['supersedes'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
