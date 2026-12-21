"""Tool-use eval: run the agent over data/eval_tool_use.jsonl and score how it used the tools.

    python eval/eval.py        # all cases
    python eval/eval.py 3      # only the first 3 (a cheap smoke test)

Each case runs the same agent function as the CLI, with a fresh conversation, and records
the trajectory (every tool call as {name, input}), the tool results and the answer.
PROCESS metrics (provided checks.py) score the trajectory with no model call; OUTCOME
metrics (provided judges.py) score the answer with an LLM judge. They are reported
separately, so a failure shows up as a tool-choice problem or an answer problem.
"""
import asyncio
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT)]  # the provided scorers live here; the agent lives at the root

from checks import tool_argument_correctness, tool_necessity, tool_selection  # noqa: E402

CASES_PATH = ROOT / "data" / "eval_tool_use.jsonl"
PROCESS_METRICS = ("selection", "necessity", "arguments")
OUTCOME_METRICS = ("utilization", "faithfulness", "relevance")


@dataclass
class CaseRun:
    case: dict
    answer: str
    trajectory: list[dict]
    tool_results: list[str]
    scores: dict[str, float | None] = field(default_factory=dict)
    reasons: dict[str, str] = field(default_factory=dict)

    @property
    def called(self) -> list[str]:
        return [step["name"] for step in self.trajectory]

    @property
    def overall(self) -> float:
        """Mean of every metric that applies to this case; used to find the worst case."""
        values = [value for value in self.scores.values() if value is not None]
        return sum(values) / len(values) if values else 1.0


def load_cases(path: Path = CASES_PATH, limit: int | None = None) -> list[dict]:
    cases = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return cases[:limit] if limit else cases


def score_process(run: CaseRun) -> None:
    """Selection uses the SET of called tools, necessity the ordered LIST (repeats count),
    argument correctness the full trajectory. None means the metric doesn't apply."""
    case = run.case
    expected, optional = set(case["expected_tools"]), set(case.get("optional_tools", []))
    run.scores["selection"], run.reasons["selection"] = tool_selection(set(run.called), expected)
    run.scores["necessity"], run.reasons["necessity"] = tool_necessity(run.called, expected, optional)
    arguments = tool_argument_correctness(run.trajectory, case.get("arg_checks", []))
    run.scores["arguments"], run.reasons["arguments"] = arguments if arguments else (None, "no argument checks")


def judge_outcome(run: CaseRun) -> None:
    """The provided LLM judges. With no tool calls there are no results to use or be faithful
    to, so utilization and faithfulness are N/A rather than a misleading 0."""
    import judges  # imported here: it creates a Bedrock client on import

    question, answer = run.case["question"], run.answer
    if run.tool_results:
        results = "\n\n".join(run.tool_results)
        run.scores["utilization"], run.reasons["utilization"] = judges.result_utilization(question, results, answer)
        run.scores["faithfulness"], run.reasons["faithfulness"] = judges.result_faithfulness(question, results, answer)
    else:
        for metric in ("utilization", "faithfulness"):
            run.scores[metric], run.reasons[metric] = None, "no tool calls, so no tool results to judge"
    run.scores["relevance"], run.reasons["relevance"] = judges.answer_relevance(question, answer)


def average(runs: list[CaseRun], metric: str) -> float | None:
    """Mean over the cases where the metric applies; N/A cells don't drag it down."""
    values = [run.scores[metric] for run in runs if run.scores.get(metric) is not None]
    return sum(values) / len(values) if values else None


def cell(value: float | None) -> str:
    return "N/A" if value is None else f"{value:.2f}"


def _table(title: str, runs: list[CaseRun], metrics: tuple[str, ...], extra=None) -> list[str]:
    id_width = max(len("case"), *(len(run.case["id"]) for run in runs))
    header = f"{'case':<{id_width}}  {'diff':<6}  " + "  ".join(f"{m:>12}" for m in metrics)
    if extra:
        header += f"  {extra[0]}"
    lines = [title, header, "-" * len(header)]
    for run in runs:
        line = f"{run.case['id']:<{id_width}}  {run.case['difficulty']:<6}  " + "  ".join(f"{cell(run.scores.get(m)):>12}" for m in metrics)
        if extra:
            line += f"  {extra[1](run)}"
        lines.append(line)
    lines.append("-" * len(header))
    lines.append(f"{'average':<{id_width}}  {'':<6}  " + "  ".join(f"{cell(average(runs, m)):>12}" for m in metrics))
    return lines


def _worst_case(runs: list[CaseRun], max_result_chars: int = 600) -> list[str]:
    worst = min(runs, key=lambda run: run.overall)
    lines = [f"WORST CASE: {worst.case['id']} (mean of applicable metrics {worst.overall:.2f})",
             f"  question: {worst.case['question']}",
             f"  expected: {', '.join(worst.case['expected_tools']) or 'no tools'}"
             + (f" (optional: {', '.join(worst.case['optional_tools'])})" if worst.case.get("optional_tools") else ""),
             "  trajectory:"]
    if not worst.trajectory:
        lines.append("    (no tool calls)")
    for number, (step, result) in enumerate(zip(worst.trajectory, worst.tool_results), 1):
        lines.append(f"    {number}. {step['name']}({json.dumps(step['input'])})")
        body = result.split("\n", 1)[1] if "\n" in result else result
        if len(body) > max_result_chars:
            body = body[:max_result_chars] + " ..."
        lines.extend(f"       | {line}" for line in body.splitlines())
    lines.append(f"  answer: {worst.answer}")
    lines.append("  scores:")
    for metric in PROCESS_METRICS + OUTCOME_METRICS:
        if metric in worst.scores:
            lines.append(f"    {metric:<13} {cell(worst.scores[metric]):>5}  {worst.reasons.get(metric, '')}")
    return lines


def format_report(runs: list[CaseRun]) -> str:
    lines = _table("PROCESS (deterministic, from the trajectory)", runs, PROCESS_METRICS,
                   ("tools called", lambda run: ", ".join(run.called) or "-"))
    if any(metric in run.scores for run in runs for metric in OUTCOME_METRICS):
        lines += [""] + _table("OUTCOME (LLM judges, from the answer)", runs, OUTCOME_METRICS)
    lines += [""] + _worst_case(runs)
    return "\n".join(lines)


async def run_case(case: dict, ask, judge=judge_outcome) -> CaseRun:
    result = await ask(case["question"])  # a fresh conversation: cases must not leak into each other
    run = CaseRun(case, result.answer, result.trajectory, result.tool_results)
    score_process(run)
    judge(run)
    return run


async def run_eval(cases: list[dict], ask, judge=judge_outcome) -> list[CaseRun]:
    runs = []
    for number, case in enumerate(cases, 1):
        print(f"[{number}/{len(cases)}] {case['id']}: {case['question']}", file=sys.stderr)
        runs.append(await run_case(case, ask, judge))
    return runs


def parse_limit(argv: list[str]) -> int | None:
    if not argv:
        return None
    if len(argv) > 1 or not argv[0].isdigit() or int(argv[0]) < 1:
        raise SystemExit("Usage: python eval/eval.py [N]   (N = run only the first N cases)")
    return int(argv[0])


def main() -> None:
    from agent import approve_all, ask
    from config import load_settings

    limit = parse_limit(sys.argv[1:])
    settings = load_settings()
    cases = load_cases(limit=limit)

    async def ask_with_settings(question: str):
        # Writes are auto-approved: the eval measures what the model chose to call, and
        # the trajectory records every attempt whether or not a person would have allowed it.
        return await ask(question, settings=settings, confirm=approve_all)

    runs = asyncio.run(run_eval(cases, ask_with_settings))
    print(format_report(runs))


if __name__ == "__main__":
    main()
