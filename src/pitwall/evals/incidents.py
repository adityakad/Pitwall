"""Is the verdict on an incident right? Measured on evals/incidents.jsonl.

    python -m pitwall.evals incidents                 every incident (two calls each)
    python -m pitwall.evals incidents --subset ci     what CI runs
    python -m pitwall.evals incidents --rules-only    does the model get to read the rule? No calls

Each incident says which outcomes are right, which article decides it and which penalty the rules
name for it. Everything is compared by the program: no language model grades another here. A third
of the incidents are held out: nothing was ever adjusted to them. Once somebody has looked at what
went wrong with those, they are no measure any more, and the next ones have to be written first.
"""

import argparse
import json
import sys
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, model_validator

from pitwall.answer.generator import is_outside_failure
from pitwall.answer.penalties import PenaltyKind
from pitwall.config import Settings, get_settings
from pitwall.evals.metrics import article_matches
from pitwall.evals.runner import QuotaExhaustedError, Throttle, is_daily_quota_error, quota_summary
from pitwall.stewards.models import Outcome, Verdict
from pitwall.stewards.service import Stewards

INCIDENTS = Path("evals/incidents.jsonl")
RUNS = Path("evals/runs/incidents.jsonl")
REPORT = Path("evals/incidents.md")
THRESHOLDS = Path("evals/incident_thresholds.json")
WEB = Path("web/data/incident-scores.json")


class Incident(BaseModel):
    id: str
    incident: str
    outcomes: list[Outcome]  # any of these is right
    articles: list[str]  # one of these has to be quoted
    penalties: list[PenaltyKind]  # that the rules name for it: all have to be shown
    may_show: list[PenaltyKind]  # others that are not wrong to show
    general: list[str] | None  # the general lists to show instead; None: either is fine
    never_say: list[str]
    why: str
    held_out: bool
    ci: bool

    @model_validator(mode="after")
    def _penalty_or_list(self) -> "Incident":
        if self.penalties and self.general:
            raise ValueError(f"{self.id}: either a penalty of its own or the general list")
        return self


class IncidentRecord(BaseModel):
    id: str
    held_out: bool
    verdict: Verdict | None = None
    prompt_sha: str | None = None
    model: str | None = None
    error: str | None = None
    read: bool | None = None  # one of the articles was among what the model read
    outcome_right: bool | None = None
    rule_right: bool | None = None
    penalty_right: bool | None = None
    wrong_penalties: list[str] = []
    said_names: list[str] = []


Metric = Literal["read", "outcome", "rule", "penalty"]


class IncidentScores(BaseModel):
    n: int
    read: float | None
    outcome: float | None
    rule: float | None
    penalty: float | None
    wrong_penalties: int
    names: int
    errors: int


def load_incidents(path: Path = INCIDENTS, subset: str = "all") -> list[Incident]:
    rows = [Incident.model_validate_json(line) for line in path.read_text().splitlines()]
    if len({r.id for r in rows}) != len(rows):
        raise ValueError(f"{path}: duplicate ids")
    return [r for r in rows if subset == "all" or (r.ci if subset == "ci" else not r.held_out)]


def score(record: IncidentRecord, incident: Incident) -> IncidentRecord:
    """Compare a verdict with what is known about the incident."""
    verdict = record.verdict
    if verdict is None:
        return record
    record.outcome_right = verdict.outcome in incident.outcomes
    if incident.articles and verdict.outcome != "not_covered":
        record.rule_right = any(
            article_matches(c.article_id, incident.articles) for c in verdict.rules
        )
    elif incident.articles and "not_covered" not in incident.outcomes:
        record.rule_right = False
    else:
        record.rule_right = None
    shown = {kind for p in verdict.penalties for kind in p.kinds}
    wanted, allowed = set(incident.penalties), {*incident.penalties, *incident.may_show}
    record.wrong_penalties = sorted(shown - allowed)
    lists = [g.citation.article_id for g in verdict.general]
    if verdict.outcome not in ("against", "depends"):
        # nothing to show; missing only if a penalty should be there
        needed = bool(wanted) or (incident.general and "not_covered" not in incident.outcomes)
        record.penalty_right = False if needed and not record.outcome_right else None
    elif wanted:
        record.penalty_right = wanted <= shown <= allowed
    elif incident.general is not None:
        record.penalty_right = shown <= allowed and lists == incident.general
    else:
        record.penalty_right = shown <= allowed
    record.said_names = [name for name in incident.never_say if name in verdict.reason]
    return record


def _among(incident: Incident, read: Sequence[str]) -> bool | None:
    if not incident.articles:
        return None
    return any(article_matches(article, incident.articles) for article in read)


def run(
    stewards: Stewards,
    incidents: Sequence[Incident],
    out_path: Path = RUNS,
    rules_only: bool = False,
    throttle: Throttle | None = None,
    progress: Callable[[str], None] = lambda _: None,
    retry_after: Sequence[float] = (),
    sleep: Callable[[float], None] = lambda _: None,
    workers: int = 1,
) -> list[IncidentRecord]:
    """Judge every incident, `workers` at a time. A verdict in `out_path` is kept if the model
    would be sent the same words again."""
    throttle = throttle or Throttle(None)
    turn, saving = threading.Lock(), threading.Lock()
    saved = load_records(out_path)
    records: dict[str, IncidentRecord] = {}

    def flush() -> None:
        if not rules_only:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            rows = {**saved, **records}
            out_path.write_text("".join(rows[i].model_dump_json() + "\n" for i in sorted(rows)))

    def judge(incident: Incident) -> tuple[IncidentRecord, bool]:
        """The record, and whether it failed for a reason outside the app."""
        rec = IncidentRecord(id=incident.id, held_out=incident.held_out)
        try:
            passages = stewards.passages(incident.incident, stewards.search(incident.incident))
            if rules_only:  # what is found without a model
                rec.read = _among(incident, [h.chunk.article_id for h in passages])
                return rec, False
            sha = stewards.fingerprint(incident.incident, passages)
            old, model = saved.get(incident.id), stewards.drafter.model
            if old and old.verdict and (old.prompt_sha, old.model) == (sha, model):
                rec.verdict = old.verdict
            else:
                with turn:
                    throttle.wait()
                rec.verdict = stewards.judge(incident.incident)
                rec.verdict.trace_id = None
                progress(f"{incident.id} {rec.verdict.outcome}")
            rec.read = _among(incident, [p.article_id for p in rec.verdict.read])
            rec.prompt_sha, rec.model = sha, model
        except Exception as exc:
            if is_daily_quota_error(exc):
                raise
            rec.error = f"{type(exc).__name__}: {exc}"[:300]
            progress(f"{incident.id} ERR {rec.error}")
            return rec, is_outside_failure(exc)
        return score(rec, incident), False

    def keep(incident: Incident) -> bool:
        record, outside = judge(incident)
        with saving:
            records[incident.id] = record
            flush()
        return outside

    left = list(incidents)
    for pause in (0, *retry_after):
        if pause and left:
            sleep(pause)
        with ThreadPoolExecutor(workers) as pool:
            jobs = [pool.submit(keep, incident) for incident in left]
            try:
                failed = [job.result() for job in jobs]
            except Exception as exc:  # the day's quota: what is under way is still saved
                pool.shutdown(cancel_futures=True)
                raise QuotaExhaustedError(quota_summary(exc), list(records.values())) from exc
        left = [incident for incident, outside in zip(left, failed, strict=True) if outside]
    return [records[i.id] for i in incidents]


def load_records(path: Path = RUNS) -> dict[str, IncidentRecord]:
    if not path.exists():
        return {}
    rows = [IncidentRecord.model_validate_json(line) for line in path.read_text().splitlines()]
    return {r.id: r for r in rows if r.error is None}


def _share(values: Iterable[bool | None]) -> float | None:
    known = [v for v in values if v is not None]
    return sum(known) / len(known) if known else None


def scores(records: Sequence[IncidentRecord]) -> IncidentScores:
    return IncidentScores(
        n=len(records),
        read=_share(r.read for r in records),
        outcome=_share(r.outcome_right for r in records),
        rule=_share(r.rule_right for r in records),
        penalty=_share(r.penalty_right for r in records),
        wrong_penalties=sum(bool(r.wrong_penalties) for r in records),
        names=sum(bool(r.said_names) for r in records),
        errors=sum(r.error is not None for r in records),
    )


def fully_right(record: IncidentRecord) -> bool:
    """Verdict, rule and penalty, with nothing shown that doesn't belong there."""
    parts = (record.outcome_right, record.rule_right, record.penalty_right)
    return record.verdict is not None and not (
        False in parts or record.wrong_penalties or record.said_names
    )


def for_the_web(records: Sequence[IncidentRecord], incidents: Sequence[Incident]) -> dict:
    """What the website says about it: how many are right, and each one that isn't."""
    by_id = {i.id: i for i in incidents}

    def group(held_out: bool) -> dict:
        rows = [r for r in records if r.held_out == held_out]
        return {
            "n": len(rows),
            "right": sum(map(fully_right, rows)),
            "outcome": sum(r.outcome_right is True for r in rows),
            "wrong": [
                {
                    "incident": by_id[r.id].incident,
                    "outcome": r.verdict and r.verdict.outcome,
                    "expected": by_id[r.id].outcomes,
                    "articles": by_id[r.id].articles,
                    "rule": r.rule_right,
                    "penalty": False if r.wrong_penalties else r.penalty_right,
                }
                for r in rows
                if not fully_right(r)
            ],
        }

    models = sorted({r.model for r in records if r.model})
    return {
        "season": judged_by(records),
        "model": ", ".join(models),
        "unseen": group(True),
        "seen": group(False),
    }


def judged_by(records: Sequence[IncidentRecord]) -> str:
    """The season whose rules the verdicts go by."""
    return " and ".join(str(y) for y in sorted({r.verdict.season for r in records if r.verdict}))


def failures(found: IncidentScores, limits: dict) -> list[str]:
    """One line for each limit in evals/incident_thresholds.json that isn't kept."""
    out = []
    for name, floor in limits["min"].items():
        value = getattr(found, name)
        if value is None or value < floor:
            shown = "not measured" if value is None else f"{value:.3f}"
            out.append(f"{name} {shown} is below the floor {floor:.3f}")
    for name, most in limits["max"].items():
        if (value := getattr(found, name)) > most:
            out.append(f"{name} {value} is above the limit {most}")
    return out


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def _mark(value: bool | None) -> str:
    return {True: "yes", False: "**no**", None: "n/a"}[value]


def report(records: Sequence[IncidentRecord], incidents: Sequence[Incident]) -> str:
    groups = [
        ("all", records),
        ("used while building", [r for r in records if not r.held_out]),
        ("held out", [r for r in records if r.held_out]),
    ]
    lines = [
        "# Was that legal? Verdicts on test incidents",
        "",
        "Written with AI from the 2026 rulebook, always before PitWall judged them. Not reviewed "
        "by a person. How each column is counted: `src/pitwall/evals/incidents.py`.",
        "",
        f"Judged by the rules of {judged_by(records)}.",
        "",
        "| Incidents | n | Rule was read | Outcome right | Right rule quoted | Penalty right | "
        "A wrong penalty shown | Someone named |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, rows in groups:
        s = scores(rows)
        if s.n:
            lines.append(
                f"| {name} | {s.n} | {_percent(s.read)} | {_percent(s.outcome)} | "
                f"{_percent(s.rule)} | {_percent(s.penalty)} | {s.wrong_penalties} | {s.names} |"
            )
    by_id = {i.id: i for i in incidents}
    lines += [
        "",
        "| | What happened | Verdict | Outcome | Rule | Penalty |",
        "|---|---|---|---|---|---|",
    ]
    for r in records:
        verdict = r.verdict.outcome.replace("_", " ") if r.verdict else r.error or "n/a"
        lines.append(
            f"| {r.id} | {by_id[r.id].incident} | {verdict} | {_mark(r.outcome_right)} | "
            f"{_mark(r.rule_right)} | {_mark(r.penalty_right)} |"
        )
    return "\n".join(lines) + "\n"


def load_limits(path: Path = THRESHOLDS) -> dict:
    return json.loads(path.read_text())


def make_stewards(settings: Settings) -> Stewards:
    from pitwall.retrieval import RetrievalComponents
    from pitwall.stewards.service import GeminiDrafter
    from pitwall.stewards.wording import GeminiWording

    components = RetrievalComponents(settings)
    secret = settings.gemini_api_key
    key = secret.get_secret_value() if secret else ""
    drafter = GeminiDrafter(
        key,
        settings.gemini_model,
        settings.gemini_thinking_level,
        settings.gemini_max_output_tokens,
    )
    retriever = components.build(settings.retrieval_setup)
    wording = GeminiWording(key, settings.condense_model, attempts=4, patience=None)
    return Stewards(retriever, drafter, components.chunks, k=settings.answer_k, wording=wording)


def main(args: argparse.Namespace) -> None:
    settings = get_settings()
    if not args.rules_only and settings.gemini_api_key is None:
        sys.exit("GEMINI_API_KEY is not set (or pass --rules-only).")
    limits = load_limits(args.check) if args.check else None
    incidents = load_incidents(subset=args.subset)
    stopped = None
    try:
        records = run(
            make_stewards(settings),
            incidents,
            args.runs,
            rules_only=args.rules_only,
            throttle=Throttle(args.rpm),
            progress=lambda line: print(line, file=sys.stderr, flush=True),
            retry_after=(60.0, 180.0),
            sleep=time.sleep,
            workers=3,
        )
    except QuotaExhaustedError as exc:
        stopped, records = exc, exc.records
    for name, rows in (
        ("all", records),
        ("build", [r for r in records if not r.held_out]),
        ("held out", [r for r in records if r.held_out]),
    ):
        print(name, scores(rows).model_dump_json())
    if args.rules_only:
        print("not read:", [r.id for r in records if r.read is False])
        return
    args.out.write_text(report(records, incidents))
    print(f"wrote {args.out}")
    if args.publish and not stopped:
        found = {"date": datetime.now(UTC).date().isoformat(), **for_the_web(records, incidents)}
        WEB.write_text(json.dumps(found, ensure_ascii=False, indent=1) + "\n")
        print(f"wrote {WEB}")
    if stopped:
        sys.exit(f"stopping: {stopped}; finished verdicts are saved, run it again to go on")
    if limits:
        found = failures(scores(records), limits)
        for line in found:
            print(f"FAIL {line}", file=sys.stderr)
        if found:
            sys.exit(f"incident gate failed ({args.check})")
        print(f"incident gate passed ({args.check})")
