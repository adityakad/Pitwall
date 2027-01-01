"""CLI: `python -m pitwall.evals run [--subset ci] [--setups ...] [--retrieval-only] [--check]`,
and `publish`, which puts a finished run on the web app's evals page."""

import argparse
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from pitwall.config import get_settings
from pitwall.evals import agreement, incidents, planted, publish, ratings, rephrased, search
from pitwall.evals.dataset import load_questions
from pitwall.evals.metrics import compute_metrics
from pitwall.evals.records import EvalRecord
from pitwall.evals.report import render
from pitwall.evals.runner import QuotaExhaustedError, Throttle, run_setup
from pitwall.evals.thresholds import check, load_thresholds
from pitwall.retrieval import SETUPS, RetrievalComponents
from pitwall.tracing import make_tracer

EVALS = Path("evals")
# One overloaded call used to fail the whole gate: give such questions two more chances.
RETRY_AFTER = (60.0, 180.0)


def _commit() -> str | None:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _publish(args: argparse.Namespace) -> None:
    written = datetime.fromtimestamp(args.records.stat().st_mtime, UTC)
    lines = args.records.read_text().splitlines()
    records = [EvalRecord.model_validate_json(line) for line in lines]
    questions = load_questions(EVALS / "questions.jsonl", "all")
    runs, page = publish.publish(
        publish.in_full(records, questions),
        publish.load_history(publish.HISTORY_PATH),
        date=args.date or f"{written:%Y-%m-%d}",
        commit=args.commit or _commit() or "unknown",
        name=args.name,
        changed=args.changed,
        unreviewed=sum(not q.reviewed for q in questions),
    )
    publish.write(runs, page, publish.HISTORY_PATH, publish.PAGE_PATH)
    print(f"{publish.PAGE_PATH}: {len(page['questions'])} questions, {len(runs)} runs")


def _ratings(args: argparse.Namespace) -> None:
    client = make_tracer(get_settings()).client
    if client is None:
        sys.exit("Set LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY to read the ratings.")
    found = ratings.wrong_answers(client)
    lines = ratings.drafts(found, load_questions(EVALS / "questions.jsonl", "all"))
    for line in lines:
        visitors = line["visitors"]
        why = ", ".join(visitors["why"] + visitors["notes"]) or "no reason given"
        print(f"{line['id']}  {visitors['said_wrong']}x  {line['question']}  ({why})")
    if lines:
        ratings.write(args.out, lines)
    tested = len(found) - len(lines)
    print(f"{len(lines)} drafts in {args.out}" if lines else "nothing new", end="")
    print(f"; {tested} are test questions already" if tested else "")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m pitwall.evals")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run the eval suite and write evals/results.md")
    run.add_argument("--subset", choices=["all", "ci"], default="all")
    run.add_argument("--setups", default="all", help=f"comma list of {', '.join(SETUPS)}")
    run.add_argument("--retrieval-only", action="store_true", help="no LLM calls")
    run.add_argument("--no-judge", action="store_true", help="skip the judge's two checks")
    run.add_argument("--rpm", type=float, default=15, help="max requests per minute, per model")
    run.add_argument("--questions", type=Path, default=EVALS / "questions.jsonl")
    run.add_argument("--runs-dir", type=Path, default=EVALS / "runs")
    run.add_argument("--out", type=Path, default=None, help="default: evals/results[-ci].md")
    run.add_argument(
        "--check",
        type=Path,
        default=None,
        metavar="THRESHOLDS",
        help="exit non-zero if metrics fall below the floors in this file (e.g. thresholds.json)",
    )
    pub = sub.add_parser("publish", help="add the last full run to the web app's evals page")
    pub.add_argument("--name", required=True, help="a short title for this run")
    pub.add_argument("--changed", required=True, help="what was different from the run before")
    pub.add_argument("--commit", default=None, help="default: the current one")
    pub.add_argument("--date", default=None, help="default: when the run's records were written")
    pub.add_argument("--records", type=Path, default=EVALS / "runs" / "hybrid.jsonl")
    rated = sub.add_parser("ratings", help="draft questions from answers visitors called wrong")
    rated.add_argument("--out", type=Path, default=ratings.CANDIDATES_PATH)
    sub.add_parser("rephrased", help="is a question told from one that only looks like it?")
    first = sub.add_parser("search", help="does the first search find the right rule?")
    first.add_argument("--check", type=Path, help="fail below the shares in this file")
    legal = sub.add_parser("incidents", help="are the verdicts on test incidents right?")
    legal.add_argument("--subset", choices=["all", "build", "ci"], default="all")
    legal.add_argument("--rules-only", action="store_true", help="no LLM calls")
    legal.add_argument("--rpm", type=float, default=14, help="max requests per minute")
    legal.add_argument("--runs", type=Path, default=incidents.RUNS)
    legal.add_argument("--out", type=Path, default=incidents.REPORT)
    legal.add_argument("--check", type=Path, default=None, metavar="THRESHOLDS")
    legal.add_argument("--publish", action="store_true", help="update the web app's numbers")
    judged = sub.add_parser("judge-check", help="does the judge see mistakes planted on purpose?")
    judged.add_argument("--records", type=Path, default=EVALS / "runs" / "hybrid.jsonl")
    judged.add_argument("--each", type=int, default=15, help="answers for each kind of mistake")
    judged.add_argument("--rpm", type=float, default=14, help="max requests per minute")
    for name, what in (
        ("sample", "answers for a person to mark, without the judge's verdicts"),
        ("agreement", "how often the judge agrees with evals/marks.jsonl"),
    ):
        person = sub.add_parser(name, help=what)
        person.add_argument("--records", type=Path, default=EVALS / "runs" / "hybrid.jsonl")
    args = parser.parse_args()
    if args.command == "sample":
        return agreement.print_sample(args.records)
    if args.command == "agreement":
        return agreement.main(args.records)
    if args.command == "judge-check":
        return planted.main(args.records, args.each, args.rpm)
    if args.command == "incidents":
        return incidents.main(args)
    if args.command == "rephrased":
        return rephrased.main()
    if args.command == "search":
        return search.main(args.check)
    if args.command == "publish":
        return _publish(args)
    if args.command == "ratings":
        return _ratings(args)
    thresholds = load_thresholds(args.check) if args.check else None  # fail fast on a bad file

    settings = get_settings()
    setups = list(SETUPS) if args.setups == "all" else args.setups.split(",")
    questions = load_questions(args.questions, args.subset)
    components = RetrievalComponents(settings)

    answerer_for = judge = examiner = None
    if not args.retrieval_only:
        if settings.gemini_api_key is None:
            sys.exit("GEMINI_API_KEY is not set (or pass --retrieval-only).")
        from pitwall.answer.context import Context
        from pitwall.answer.generator import GeminiGenerator
        from pitwall.answer.service import make_answerer
        from pitwall.answer.wording import QUESTIONS, GeminiWording
        from pitwall.evals.completeness import GeminiExaminer
        from pitwall.evals.judge import GeminiJudge

        key = settings.gemini_api_key.get_secret_value()
        generator = GeminiGenerator(
            key,
            settings.gemini_model,
            settings.gemini_thinking_level,
            settings.gemini_max_output_tokens,
        )

        context = Context(components.chunks)
        wording = GeminiWording(key, settings.condense_model, QUESTIONS, attempts=4, patience=None)

        def answerer_for(retriever):
            return make_answerer(retriever, generator, settings, context=context, wording=wording)

        if not args.no_judge:
            judge = GeminiJudge(key, settings.judge_model)
            examiner = GeminiExaminer(key, settings.judge_model)

    throttle, judge_throttle = Throttle(args.rpm), Throttle(args.rpm)
    all_metrics, all_records = [], {}
    stopped = None
    for setup in setups:
        retriever = components.build(setup)
        try:
            records = run_setup(
                retriever,
                questions,
                args.runs_dir / f"{setup}.jsonl",
                # after a quota stop: only search is measured, saved answers are kept
                answerer=answerer_for(retriever) if answerer_for and not stopped else None,
                judge=judge,
                examiner=None if stopped else examiner,
                throttle=throttle,
                judge_throttle=judge_throttle,
                k=settings.answer_k,
                retry_after=RETRY_AFTER,
                progress=lambda msg: print(msg, file=sys.stderr, flush=True),
            )
        except QuotaExhaustedError as exc:
            stopped = exc
            print(f"stopping: {exc}", file=sys.stderr)
            records = exc.records
        all_metrics.append(compute_metrics(setup, records))
        all_records[setup] = records

    out = args.out or EVALS / ("results-ci.md" if args.subset == "ci" else "results.md")
    dataset = f"`{args.questions}` ({args.subset}: {len(questions)} questions)"
    out.write_text(
        render(
            all_metrics,
            all_records,
            dataset=dataset,
            model=None if args.retrieval_only else settings.gemini_model,
            judge_model=judge.model if judge else None,
            commit=_commit(),
        )
    )
    for m in all_metrics:
        print(m.model_dump_json(exclude_none=True))
    print(f"wrote {out}")
    if stopped:
        sys.exit("daily LLM quota reached; finished records are saved, re-run later to resume")
    if thresholds:
        failures = check(thresholds, all_metrics)
        for line in failures:
            print(f"FAIL {line}", file=sys.stderr)
        if failures:
            sys.exit(f"eval gate failed ({args.check})")
        print(f"eval gate passed ({args.check})")


if __name__ == "__main__":
    main()
