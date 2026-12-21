"""Tool-use eval: run the agent over data/eval_tool_use.jsonl and score how it used the tools.

    python eval/eval.py        # all cases
    python eval/eval.py 3      # only the first 3 (a cheap smoke test)

Each case runs the same agent function as the CLI, with a fresh conversation, and records
the trajectory (every tool call as {name, input}), the tool results and the answer.
The PROCESS metrics come from the provided checks.py, which needs only the trajectory.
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


def average(runs: list[CaseRun], metric: str) -> float | None:
    """Mean over the cases where the metric applies; N/A cells don't drag it down."""
    values = [run.scores[metric] for run in runs if run.scores.get(metric) is not None]
    return sum(values) / len(values) if values else None


def cell(value: float | None) -> str:
    return "N/A" if value is None else f"{value:.2f}"


def format_report(runs: list[CaseRun]) -> str:
    id_width = max(len("case"), *(len(run.case["id"]) for run in runs))
    header = f"{'case':<{id_width}}  {'diff':<6}  " + "  ".join(f"{m:>9}" for m in PROCESS_METRICS) + "  tools called"
    lines = ["PROCESS (deterministic, from the trajectory)", header, "-" * len(header)]
    for run in runs:
        scores = "  ".join(f"{cell(run.scores.get(m)):>9}" for m in PROCESS_METRICS)
        lines.append(f"{run.case['id']:<{id_width}}  {run.case['difficulty']:<6}  {scores}  {', '.join(run.called) or '-'}")
    lines.append("-" * len(header))
    averages = "  ".join(f"{cell(average(runs, m)):>9}" for m in PROCESS_METRICS)
    lines.append(f"{'average':<{id_width}}  {'':<6}  {averages}")
    return "\n".join(lines)


async def run_case(case: dict, ask) -> CaseRun:
    result = await ask(case["question"])  # a fresh conversation: cases must not leak into each other
    run = CaseRun(case, result.answer, result.trajectory, result.tool_results)
    score_process(run)
    return run


async def run_eval(cases: list[dict], ask) -> list[CaseRun]:
    runs = []
    for number, case in enumerate(cases, 1):
        print(f"[{number}/{len(cases)}] {case['id']}: {case['question']}", file=sys.stderr)
        runs.append(await run_case(case, ask))
    return runs


def parse_limit(argv: list[str]) -> int | None:
    if not argv:
        return None
    if len(argv) > 1 or not argv[0].isdigit() or int(argv[0]) < 1:
        raise SystemExit("Usage: python eval/eval.py [N]   (N = run only the first N cases)")
    return int(argv[0])


def main() -> None:
    from agent import ask
    from config import load_settings

    limit = parse_limit(sys.argv[1:])
    settings = load_settings()
    cases = load_cases(limit=limit)

    async def ask_with_settings(question: str):
        return await ask(question, settings=settings)

    runs = asyncio.run(run_eval(cases, ask_with_settings))
    print(format_report(runs))


if __name__ == "__main__":
    main()
