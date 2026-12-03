"""Structured project-level acceptance criteria stored in ``SEA_TRIALS.md``."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from drydock.errors import SpecificationError

TRIAL_TYPES = frozenset({"technical", "behavioral", "qualitative", "outcome", "guardrail"})
VERIFICATION_TYPES = frozenset({"proof", "measurement", "evidence", "llm"})
DETERMINISTIC_VERIFICATION = frozenset({"proof", "measurement"})

#: What kind of thing the criterion is, epistemically: can it be settled by a machine, only by
#: a judge, or by neither. "renders in my branding" is deterministic; "reads professionally" is
#: judgeable; "I want to become a billionaire" is neither, and is still worth writing down.
TESTABILITY_VALUES = frozenset({"deterministic", "judgeable", "neither"})

#: What a verdict on the criterion *costs*. Deliberately a separate column from testability:
#: collapsing them is the defect behind the guardrail-hardening loop, where declaring a
#: prohibition unprovable and declaring it harmless became the same statement. A criterion can
#: be perfectly deterministic and still only score, and it can be unjudgeable and still block.
CONSEQUENCE_VALUES = frozenset({"blocks", "scores", "attests"})

#: What the gate does with a criterion in a given state.
#:
#: ``fail``   — the release gate does not complete.
#: ``attest`` — the gate completes and names the criterion as a check a human owes.
#: ``score``  — the criterion costs marks and nothing else.
#: ``report`` — the criterion is recorded and costs nothing.
POLICY_EFFECTS = frozenset({"fail", "attest", "score", "report"})

#: Types whose Criterion is an assertion and therefore normally carries an EARS Pattern. EARS is
#: preferred writing discipline for these types, not a requirement: ``Pattern`` is optional
#: everywhere and a criterion that reads better as plain English is notated ``other``.
ASSERTION_TYPES = frozenset({"technical", "behavioral", "guardrail"})

#: EARS templates. A criterion conforms when it matches the template its declared Pattern names.
#: The system noun takes an optional article, so a proper-noun system ("Marina shall") conforms
#: exactly as a common-noun system ("the parser shall") does.
EARS_PATTERNS: dict[str, re.Pattern[str]] = {
    "ubiquitous": re.compile(r"^(?:The\s+)?.+ shall .+", re.I),
    "event": re.compile(r"^When .+, (?:the\s+)?.+ shall .+", re.I),
    "state": re.compile(r"^While .+, (?:the\s+)?.+ shall .+", re.I),
    "option": re.compile(r"^Where .+, (?:the\s+)?.+ shall .+", re.I),
    "unwanted": re.compile(r"^If .+, then (?:the\s+)?.+ shall .+", re.I),
}
EARS_SHAPES: dict[str, str] = {
    "ubiquitous": "The <system> shall <response>",
    "event": "When <trigger>, the <system> shall <response>",
    "state": "While <state>, the <system> shall <response>",
    "option": "Where <feature>, the <system> shall <response>",
    "unwanted": "If <trigger>, then the <system> shall <mitigation>",
}

#: The notation a criterion is written in. Drydock derives this on every read and overwrites it on
#: every write; it is descriptive, never a gate.
NOTATIONS = frozenset({"ears", "other"})

_UNIVERSAL_SUITE_RE = re.compile(
    r"\b(?:all|every|complete|full|zero\s+(?:failures?|errors?))\b|100\s*%",
    re.I,
)
_SUITE_RE = re.compile(r"\b(?:test|conformance|suite|cases?|examples?)\b", re.I)


def derive_notation(pattern: str, criterion: str) -> str:
    """Return the notation a criterion is written in: ``ears`` or ``other``.

    A criterion is ``ears`` only when it declares one of the five EARS patterns *and* its prose
    matches that pattern's shape exactly. Anything else — no Pattern, an unrecognized Pattern name,
    or prose that does not follow the declared shape — is ``other``: plain English, equally binding,
    and judged on its stated intent. Nothing in Drydock computes on the notation; it is recorded so
    a human reader and the judge model know which discipline the sentence follows.
    """
    name = pattern.strip().lower()
    if name not in EARS_PATTERNS:
        return "other"
    return "ears" if EARS_PATTERNS[name].match(criterion.strip()) else "other"


def _is_universal_suite_criterion(criterion: str, command: tuple[str, ...]) -> bool:
    """Whether a Sea Trial describes complete supplied-suite conformance.

    Such a requirement is a proof that the unfiltered suite succeeds. It is not a scalar
    measurement: converting it to a remembered test count makes the generated contract depend on
    model knowledge rather than the supplied corpus.
    """
    return bool(command and _UNIVERSAL_SUITE_RE.search(criterion) and _SUITE_RE.search(criterion))


def _validate_universal_suite_contract(
    *,
    criterion_id: str,
    criterion: str,
    verification: str,
    command: tuple[str, ...],
    extract: str,
    evidence: str,
    baseline: float | None,
    operator: str,
    target: float | None,
    unit: str,
) -> None:
    """Reject a numeric representation of an all-cases/full-suite requirement."""
    if not _is_universal_suite_criterion(criterion, command):
        return
    if verification != "proof":
        raise SpecificationError(
            f"SEA_TRIALS.md {criterion_id} is a complete-suite requirement and must use "
            "Verification: proof, not measurement"
        )
    forbidden = (
        extract,
        evidence,
        "" if baseline is None else str(baseline),
        operator,
        "" if target is None else str(target),
        unit,
    )
    if any(forbidden):
        raise SpecificationError(
            f"SEA_TRIALS.md {criterion_id} is a complete-suite proof and must not declare "
            "Extract, Evidence, Baseline, Operator, Target, or Unit"
        )


_HEADING_RE = re.compile(r"^##\s+(?P<id>st-[a-z0-9-]+):\s*(?P<title>.+?)\s*$", re.I)
_FIELD_RE = re.compile(r"^(?P<key>[A-Za-z][A-Za-z ]+):\s*(?P<value>.*)$")
_PLACEHOLDER_RE = re.compile(r"<[^<>]+>")
#: Stack/Rigging selection is owned solely by ``TECHNOLOGY_STACK.md``. A Sea Trials
#: QUESTIONS entry that asks the Commander to pick Rigging stack components is a misplaced
#: duplicate and is dropped so stack is never asked in a second questionnaire.
_STACK_QUESTION_ID_RE = re.compile(r"(?:^|-)stack(?:-|$)", re.I)
_STACK_QUESTION_TEXT_RE = re.compile(
    r"\brigging\b|\bstack(?:\s+(?:component|selection|guidance))", re.I
)
_FIELD_NAMES = (
    "Type",
    "Required",
    "Criterion",
    "Testability",
    "Consequence",
    "Verification",
    "Pattern",
    "Notation",
    "Command",
    "Extract",
    "Evidence",
    "Baseline",
    "Operator",
    "Target",
    "Unit",
)
_INLINE_FIELD_RE = re.compile(r"(?:^|\s)(?P<key>" + "|".join(_FIELD_NAMES) + r"):", re.I)


def derive_testability(verification: str) -> str:
    """Return the testability a criterion carries when its author did not declare one.

    Legacy rows say only how they are verified, which is a statement about method rather than
    about the criterion. The mapping is the honest reading of that method: a proof or a
    measurement claims a machine can settle it; evidence or model judgement claims a judge is
    needed. An author who means ``neither`` has to say so, because nothing in the old vocabulary
    could express it.
    """
    return "deterministic" if verification in DETERMINISTIC_VERIFICATION else "judgeable"


def derive_consequence(trial_type: str, required: bool) -> str:
    """Return the consequence a criterion carries when its author did not declare one.

    A guardrail is a permanent *never*: a demonstrated breach stops a release regardless of
    every score, so it blocks. A required criterion is part of the definition of done and blocks
    likewise. Anything else costs marks. What none of them do is block on an *unsettled*
    verdict — see :data:`DEFAULT_POLICY`.
    """
    return "blocks" if trial_type == "guardrail" or required else "scores"


@dataclass(frozen=True)
class GatePolicy:
    """How a criterion's consequence turns into a gate effect. The scoring function itself.

    Rows in ``SEA_TRIALS.md`` are data — they declare what each criterion *is*. This declares
    what those properties *mean*. Keeping the two apart is what makes a gate's severity editable
    in the artifact instead of in Python.
    """

    on_fail: dict[str, str]
    on_inconclusive: dict[str, str]

    def effect(self, consequence: str, verdict: str) -> str:
        table = self.on_fail if verdict == "FAIL" else self.on_inconclusive
        return table.get(consequence, "report")

    def to_dict(self) -> dict[str, dict[str, str]]:
        return {"on_fail": dict(self.on_fail), "on_inconclusive": dict(self.on_inconclusive)}


#: The policy in force when ``SEA_TRIALS.md`` declares none.
#:
#: A FAIL is a demonstrated shortfall and behaves as it always has. An INCONCLUSIVE is not: it
#: means nothing settled the criterion either way, and treating that as a failure is how a
#: definition of done hardens into a gate no correct build can pass. So an unsettled blocking
#: criterion is handed to a human as an attestation rather than refusing the release — the same
#: judgement already made for unproven guardrails, applied consistently.
DEFAULT_POLICY = GatePolicy(
    on_fail={"blocks": "fail", "scores": "score", "attests": "report"},
    on_inconclusive={"blocks": "attest", "scores": "score", "attests": "report"},
)


@dataclass(frozen=True)
class SeaTrial:
    criterion_id: str
    title: str
    trial_type: str
    required: bool
    criterion: str
    verification: str
    #: Can this be settled by a machine, only by a judge, or by neither.
    testability: str = "judgeable"
    #: What a verdict on it costs. Never collapsed into testability.
    consequence: str = "scores"
    pattern: str = ""
    notation: str = "other"
    command: tuple[str, ...] = ()
    extract: str = ""
    evidence: str = ""
    baseline: float | None = None
    operator: str = ""
    target: float | None = None
    unit: str = ""


def is_stack_selection_question(question_id: str, text: str) -> bool:
    """Return True when a Sea Trials question is really a stack/Rigging selection.

    Stack selection belongs only to ``TECHNOLOGY_STACK.md``; such a question is never a Sea Trials
    measurement fact and must not be projected into a second questionnaire.
    """
    if _STACK_QUESTION_ID_RE.search(question_id):
        return True
    return bool(_STACK_QUESTION_TEXT_RE.search(text))


@dataclass(frozen=True)
class SeaTrialQuestion:
    question_id: str
    text: str
    status: str = "open"
    answer: str = ""


@dataclass(frozen=True)
class SeaTrialsDocument:
    project: str
    trials: tuple[SeaTrial, ...]
    questions: tuple[SeaTrialQuestion, ...]
    #: The scoring function over the rows. Declared in the file when present, otherwise
    #: :data:`DEFAULT_POLICY`. Where the two disagree, the file wins: changing a gate's severity
    #: must mean editing the artifact, not editing and re-releasing Drydock.
    policy: GatePolicy = DEFAULT_POLICY
    #: Whether the policy came from the file rather than the compiled default.
    policy_declared: bool = False


_POLICY_HEADING_RE = re.compile(r"^##\s+Policy\s*$", re.I | re.MULTILINE)


def parse_policy_block(text: str) -> GatePolicy | None:
    """Parse the ``## Policy`` table, or return ``None`` when the file declares none.

    The contract is a table with one row per consequence and one column per verdict state, read
    by exact keyword in fixed positions. Nothing here is matched by substring: a policy resolved
    by ``value in text`` is a defect generator, because every criterion's prose is also in the
    file and any word can appear in it by accident.

        | Consequence | On FAIL | On INCONCLUSIVE |
        |---|---|---|
        | blocks  | fail   | attest |
        | scores  | score  | score  |
        | attests | report | report |

    An unparseable or incomplete table raises rather than silently falling back to the default:
    a policy the author wrote and Drydock ignored is worse than no policy at all.
    """
    heading = _POLICY_HEADING_RE.search(text)
    if heading is None:
        return None
    following = re.search(r"^##\s+", text[heading.end() :], re.MULTILINE)
    body = text[heading.end() :][: following.start() if following else None]

    on_fail: dict[str, str] = {}
    on_inconclusive: dict[str, str] = {}
    for line in body.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [cell.strip().lower() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 3 or cells[0] not in CONSEQUENCE_VALUES:
            continue
        consequence, fail_effect, inconclusive_effect = cells
        for effect in (fail_effect, inconclusive_effect):
            if effect not in POLICY_EFFECTS:
                raise SpecificationError(
                    f"SEA_TRIALS.md Policy row {consequence!r} has invalid effect {effect!r}; "
                    f"expected one of {', '.join(sorted(POLICY_EFFECTS))}"
                )
        on_fail[consequence] = fail_effect
        on_inconclusive[consequence] = inconclusive_effect

    missing = sorted(CONSEQUENCE_VALUES - set(on_fail))
    if missing:
        raise SpecificationError(
            "SEA_TRIALS.md Policy must declare an effect for every consequence; missing: "
            + ", ".join(missing)
        )
    return GatePolicy(on_fail=on_fail, on_inconclusive=on_inconclusive)


#: Canonical reader documentation embedded in ``SEA_TRIALS.md``. Drydock owns this text and
#: reinserts it on every write, so the artifact explains itself wherever it is read. Authored
#: as h3 blocks; the QuarterDeck renders them as standout notes.
SEA_TRIALS_DOC = """\
### About Sea Trials

Sea Trials are project-level acceptance: what this project must achieve to be declared
delivered. `drydock analyze` derives them from the COMPASS and the sources before the work is
decomposed. `drydock score release` grades every criterion at the end by observing the finished
build — running the commands they name, reading the files they point at, probing the code for
behavior nothing else settles — and reports the verdicts in `SCORECARD.md`.

Sea Trials are fixed up front and are not approved. Advancing to the next stage accepts the risk
these criteria describe. Read them now; they are the terms the finished project is measured
against.

Stories carry an `accepts:` field naming the criteria that motivated them. It is human-readable
traceability and nothing reads it back: a criterion is graded against the finished project, not
against which story claimed it.

### Verdicts

Every criterion is graded `MET`, `NOT MET`, or `MANUAL`, and the run is `PASSED`, `FAILED`, or
`ERROR`. `MET` may be reached by inference over what was observed. `NOT MET` requires the grader
to have looked and to cite what it saw — including seeing nothing where something was required, so
an unbuilt criterion is `NOT MET` rather than an open question. `MANUAL` means no machine can
settle the criterion however finished the product is; it attests, names a human check, and never
blocks. A large `MANUAL` set is a defect in the criteria, not in the product.

### Notation

Every criterion carries a `Notation` of `ears` or `other`. Drydock derives it and rewrites it on
every write. `ears` means the criterion declares an EARS `Pattern` and its sentence matches that
pattern exactly. `other` means plain English. Both are equally binding and are judged on what they
state; the notation records the writing discipline and changes no verdict.

### Testability and Consequence

Two separate columns, and they may not be collapsed.

`Testability` says what kind of thing the criterion *is*: `deterministic` (a machine can settle
it), `judgeable` (only a reader can), or `neither` (an aspiration worth recording that no
evidence will ever settle). Grading follows this claim and nothing else — a criterion declared
`deterministic` and backed only by model opinion loses coverage score; one declared `judgeable`
does not, because judgement is its only honest method.

`Consequence` says what a verdict on it *costs*: `blocks` (a demonstrated failure stops the
release), `scores` (it costs marks), or `attests` (it is recorded and costs nothing). A criterion
can be perfectly deterministic and still only score. A criterion nothing can test can still block.

Both are derived when absent, so an older file keeps its meaning: `proof` and `measurement` read
as `deterministic`, everything else as `judgeable`; guardrails and required criteria read as
`blocks`, everything else as `scores`.

### Policy

The `## Policy` table is the scoring function over the rows above: it maps each `Consequence` to
what the gate does with a FAIL and with an INCONCLUSIVE. Effects are `fail` (the gate does not
complete), `attest` (the gate completes and names a check a human owes), `score` (costs marks),
and `report` (costs nothing).

Where the policy disagrees with Drydock's compiled default, **the file wins**. Changing a gate's
severity is an edit to this table, not an edit to Drydock.

Drydock's default blocks on a demonstrated FAIL and attests on an INCONCLUSIVE. Nothing blocks on
an unsettled verdict: an INCONCLUSIVE means no evidence settled the criterion either way, and
failing a release on that is how a definition of done hardens into a gate no correct build can
pass.

### Guardrails

A guardrail is a permanent *never* — a thing the project may not do regardless of how well it
scores. `Type: guardrail` is reporting metadata and nothing more: a guardrail is graded by the
same three verdicts and the same rules as every other criterion.

It acquired special machinery because a prohibition seemed unprovable, so the system demanded
positive proof and failed the release without it. The asymmetric evidence rule already covers that
case: a prohibition with no observed counter-example grades `MET`, and one nothing can ever settle
grades `MANUAL` and attests. No story builds a prohibition, and none is expected to.

"""


def _number(value: str, *, field: str, criterion_id: str) -> float | None:
    if not value.strip():
        return None
    try:
        return float(value)
    except ValueError as exc:
        raise SpecificationError(
            f"SEA_TRIALS.md {criterion_id} has invalid {field}: {value!r}"
        ) from exc


def _command(value: str, criterion_id: str) -> tuple[str, ...]:
    if not value.strip():
        return ()
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise SpecificationError(
            f"SEA_TRIALS.md {criterion_id} Command must be a JSON argv array"
        ) from exc
    if (
        not isinstance(parsed, list)
        or not parsed
        or not all(isinstance(v, str) and v for v in parsed)
    ):
        raise SpecificationError(
            f"SEA_TRIALS.md {criterion_id} Command must be a non-empty JSON string array"
        )
    for element in parsed:
        if _PLACEHOLDER_RE.search(element):
            raise SpecificationError(
                f"SEA_TRIALS.md {criterion_id} Command must be a literal argv; "
                f"Drydock does not resolve the placeholder {element!r}"
            )
    return tuple(parsed)


def _extract(value: str, criterion_id: str) -> str:
    """Validate the optional measurement Extract pattern.

    ``Extract`` lets Drydock read the measured value out of a harness's own stdout, so no
    project-authored code stands between the harness and the score it is judged by. The pattern
    must capture the number in its first group.
    """
    pattern = value.strip()
    if not pattern:
        return ""
    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        raise SpecificationError(
            f"SEA_TRIALS.md {criterion_id} Extract is not a valid regular expression: {exc}"
        ) from exc
    if compiled.groups < 1:
        raise SpecificationError(
            f"SEA_TRIALS.md {criterion_id} Extract must capture the measured value in a group"
        )
    return pattern


def _pattern(value: str) -> str:
    """Normalize the declared EARS Pattern name, or return ``""``.

    ``Pattern`` is optional and decorative on every trial type: it names the shape the author aimed
    for. An absent or unrecognized name is not an error — it simply leaves the criterion notated
    ``other`` by :func:`derive_notation`.
    """
    pattern = value.strip().lower()
    return pattern if pattern in EARS_PATTERNS else ""


def parse_sea_trials_text(text: str) -> SeaTrialsDocument:
    """Parse the structured Sea Trials contract, accepting the legacy table as qualitative AC."""
    first = text.splitlines()[0] if text.splitlines() else ""
    project = first.partition(":")[2].strip() if first.startswith("# Sea Trials:") else ""
    lines = text.splitlines()
    trials: list[SeaTrial] = []
    questions: list[SeaTrialQuestion] = []
    seen: set[str] = set()
    index = 0
    while index < len(lines):
        heading = _HEADING_RE.match(lines[index])
        if heading:
            criterion_id = heading.group("id").lower()
            if criterion_id in seen:
                raise SpecificationError(f"SEA_TRIALS.md duplicate criterion ID: {criterion_id}")
            seen.add(criterion_id)
            fields: dict[str, str] = {}
            index += 1
            # Any heading ends the field scan. Documentation blocks are h3, so a "## " test
            # would let their prose reach _FIELD_RE and overwrite this criterion's fields.
            while index < len(lines) and not lines[index].lstrip().startswith("#"):
                match = _FIELD_RE.match(lines[index].strip())
                if match:
                    fields[match.group("key").lower().replace(" ", "_")] = match.group(
                        "value"
                    ).strip()
                index += 1
            trial_type = fields.get("type", "qualitative").lower()
            verification = fields.get("verification", "llm").lower()
            required_raw = fields.get("required", "yes").lower()
            if trial_type not in TRIAL_TYPES:
                raise SpecificationError(
                    f"SEA_TRIALS.md {criterion_id} has invalid Type: {trial_type}"
                )
            if verification not in VERIFICATION_TYPES:
                raise SpecificationError(
                    f"SEA_TRIALS.md {criterion_id} has invalid Verification: {verification}"
                )
            if required_raw not in {"yes", "no"}:
                raise SpecificationError(f"SEA_TRIALS.md {criterion_id} Required must be yes or no")
            criterion = fields.get("criterion", "").strip()
            if not criterion:
                raise SpecificationError(f"SEA_TRIALS.md {criterion_id} is missing Criterion")
            command = _command(fields.get("command", ""), criterion_id)
            extract = _extract(fields.get("extract", ""), criterion_id)
            evidence = fields.get("evidence", "")
            baseline = _number(
                fields.get("baseline", ""), field="Baseline", criterion_id=criterion_id
            )
            operator = fields.get("operator", "")
            target = _number(fields.get("target", ""), field="Target", criterion_id=criterion_id)
            unit = fields.get("unit", "")
            _validate_universal_suite_contract(
                criterion_id=criterion_id,
                criterion=criterion,
                verification=verification,
                command=command,
                extract=extract,
                evidence=evidence,
                baseline=baseline,
                operator=operator,
                target=target,
                unit=unit,
            )
            pattern = _pattern(fields.get("pattern", ""))
            required = required_raw == "yes"
            testability = fields.get("testability", "").strip().lower() or derive_testability(
                verification
            )
            if testability not in TESTABILITY_VALUES:
                raise SpecificationError(
                    f"SEA_TRIALS.md {criterion_id} has invalid Testability: {testability}"
                )
            consequence = fields.get("consequence", "").strip().lower() or derive_consequence(
                trial_type, required
            )
            if consequence not in CONSEQUENCE_VALUES:
                raise SpecificationError(
                    f"SEA_TRIALS.md {criterion_id} has invalid Consequence: {consequence}"
                )
            trials.append(
                SeaTrial(
                    criterion_id=criterion_id,
                    title=heading.group("title").strip(),
                    trial_type=trial_type,
                    required=required,
                    criterion=criterion,
                    verification=verification,
                    testability=testability,
                    consequence=consequence,
                    pattern=pattern,
                    notation=derive_notation(pattern, criterion),
                    command=command,
                    extract=extract,
                    evidence=evidence,
                    baseline=baseline,
                    operator=operator,
                    target=target,
                    unit=unit,
                )
            )
            continue
        index += 1

    if not trials:
        # Backward-compatible import of the old four-column table.
        for line in lines:
            if not line.startswith("|"):
                continue
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if len(cells) != 4 or not re.fullmatch(r"st-[a-z0-9-]+", cells[0], re.I):
                continue
            criterion_id = cells[0].lower()
            if criterion_id in seen:
                raise SpecificationError(f"SEA_TRIALS.md duplicate criterion ID: {criterion_id}")
            seen.add(criterion_id)
            trials.append(
                SeaTrial(
                    criterion_id,
                    cells[1],
                    "qualitative",
                    True,
                    cells[1],
                    "llm",
                    testability=derive_testability("llm"),
                    consequence=derive_consequence("qualitative", True),
                    evidence=cells[3],
                )
            )
    if not trials:
        raise SpecificationError("SEA_TRIALS.md contains no project acceptance criteria")
    declared_policy = parse_policy_block(text)
    return SeaTrialsDocument(
        project,
        tuple(trials),
        tuple(questions),
        policy=declared_policy or DEFAULT_POLICY,
        policy_declared=declared_policy is not None,
    )


def _strip_documentation(text: str) -> str:
    """Drop h3 documentation blocks after the canonical Questions section is removed."""
    lines = text.splitlines()
    kept: list[str] = []
    index = 0
    while index < len(lines):
        if lines[index].lstrip().startswith("### "):
            index += 1
            while index < len(lines) and not lines[index].lstrip().startswith("#"):
                index += 1
            continue
        kept.append(lines[index])
        index += 1
    return "\n".join(kept)


def _format_trial_fields(text: str) -> str:
    """Put populated criterion fields on aligned, individual lines.

    ``Notation`` is Drydock's, not the author's: it is derived from the criterion's own Pattern and
    prose and overwrites whatever the source carried. Deriving it here rather than from a parsed
    document keeps :func:`normalize_sea_trials_text` unable to raise, so raw model output is still
    normalized before it is validated.
    """
    lines = text.splitlines()
    formatted: list[str] = []
    index = 0
    while index < len(lines):
        if not _HEADING_RE.match(lines[index]):
            formatted.append(lines[index])
            index += 1
            continue

        formatted.append(lines[index])
        index += 1
        field_lines: list[str] = []
        while index < len(lines) and not lines[index].lstrip().startswith("#"):
            field_lines.append(lines[index].strip())
            index += 1

        field_text = " ".join(field_lines)
        matches = list(_INLINE_FIELD_RE.finditer(field_text))
        fields: dict[str, str] = {}
        for position, match in enumerate(matches):
            value_end = matches[position + 1].start() if position + 1 < len(matches) else None
            fields[match.group("key").lower()] = field_text[match.end() : value_end].strip()
        if fields:
            fields["notation"] = derive_notation(
                fields.get("pattern", ""), fields.get("criterion", "")
            )
            for name in _FIELD_NAMES:
                value = fields.get(name.lower(), "")
                if value:
                    label = name + ":"
                    formatted.append(
                        f"{label:<11}{value}" if len(label) < 11 else f"{label} {value}"
                    )
        else:
            formatted.extend(field_lines)
    return "\n".join(formatted)


def normalize_sea_trials_text(text: str) -> str:
    """Return canonical Sea Trials content without the retired Questions section."""
    without_questions = re.sub(
        r"^## Questions\s*$\n.*?(?=^##\s+|\Z)",
        "",
        text,
        flags=re.MULTILINE | re.DOTALL,
    )
    without_questions = re.sub(
        r"^## Reader Guide\s*$.*\Z",
        "",
        without_questions,
        flags=re.MULTILINE | re.DOTALL,
    )
    lines = _strip_documentation(without_questions).splitlines()
    title = ""
    if lines and lines[0].startswith("# Sea Trials:"):
        title, lines = lines[0], lines[1:]
    body = _format_trial_fields("\n".join(lines)).strip()
    if body and not re.search(r"^##\s+", body, re.MULTILINE):
        body = "## Trials\n\n" + body
    reader_guide = "## Reader Guide\n\n" + SEA_TRIALS_DOC
    sections = [section for section in (title, body, reader_guide) if section]
    return "\n\n".join(sections) + "\n"


def load_sea_trials(path: Path) -> SeaTrialsDocument:
    if not path.is_file():
        raise SpecificationError(f"SEA_TRIALS.md not found: {path}")
    return parse_sea_trials_text(path.read_text(encoding="utf-8"))


def load_release_trials(target_dir: Path) -> SeaTrialsDocument:
    """Return the exam ``score release`` grades: ``SEA_TRIALS.md``, else the Spec Kit binding's
    obligations. A Target with neither is refused as before."""
    path = target_dir / FILENAME
    if not path.is_file():
        from drydock.speckit import release_trials

        bound = release_trials(target_dir)
        if bound is not None:
            return bound
    return load_sea_trials(path)


def project_questions(document: SeaTrialsDocument, path: Path) -> Path | None:
    """Sea Trials has no question projection; decisions are persisted in DECISIONS.json."""
    del document, path
    return None


#: The Commander-authored Sea Trials artifact, sitting beside ``TECHNOLOGY_STACK.md`` in the
#: Target root. Its presence is the whole contract.
FILENAME = "SEA_TRIALS.md"


def commander_sea_trials(target_dir: Path) -> Path | None:
    """Return the Commander's ``SEA_TRIALS.md`` when one is present, else ``None``.

    Authorship is exclusive per run: the Commander's file, or the model's, never a merge. A
    merge would need two writers, per-criterion precedence, and a conflict rule, and would buy
    nothing — ``TECHNOLOGY_STACK.md`` works precisely because it is pure Commander input.

    This also removes a structural defect. Without it the model writes the exam it is then
    graded on, so every run draws a fresh set of acceptance criteria and no two runs measure the
    same thing. A Commander file makes the exam fixed without freezing any other artifact, which
    is what makes a regression detectable at all.
    """
    path = target_dir / FILENAME
    return path if path.is_file() else None
