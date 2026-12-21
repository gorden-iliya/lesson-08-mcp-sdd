"""The eval harness with a fake agent: recording, process scoring, N/A handling, report."""
import asyncio
import importlib.util
from pathlib import Path

import pytest

from agent import AgentResult

_spec = importlib.util.spec_from_file_location("eval_harness", Path(__file__).resolve().parent.parent / "eval" / "eval.py")
harness = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(harness)

CASE = {
    "id": "DISAMBIG_RESOLVE", "difficulty": "hard", "question": "File Webex for Rachel Stein.",
    "expected_tools": ["get_employee", "create_access_request"], "optional_tools": ["check_software_subscription"],
    "arg_checks": [{"tool": "create_access_request", "arg": "employee_id", "equals": "E010"}],
}
THANKS = {"id": "THANKS", "difficulty": "easy", "question": "thanks!", "expected_tools": [], "optional_tools": [], "arg_checks": []}


def fake_ask(trajectories):
    async def ask(question):
        trajectory = trajectories[question]
        return AgentResult(answer=f"answer: {question}", trajectory=trajectory, tool_results=[f"result of {s['name']}" for s in trajectory])
    return ask


def no_judge(run):
    pass


def fake_judge(run):
    """Outcome scores without Bedrock: relevance always, the other two only with tool results."""
    run.scores["relevance"], run.reasons["relevance"] = 0.9, "fake"
    if run.tool_results:
        run.scores["utilization"], run.reasons["utilization"] = 0.8, "fake"
        run.scores["faithfulness"], run.reasons["faithfulness"] = 0.7, "fake"
    else:
        run.scores["utilization"] = run.scores["faithfulness"] = None


def run(cases, trajectories, judge=no_judge):
    return asyncio.run(harness.run_eval(cases, fake_ask(trajectories), judge))


def test_all_twelve_cases_load_and_limit_takes_the_first_n():
    assert len(harness.load_cases()) == 12
    assert [c["id"] for c in harness.load_cases(limit=3)] == [c["id"] for c in harness.load_cases()[:3]]


def test_a_run_records_trajectory_results_and_answer():
    trajectory = [{"name": "get_employee", "input": {"query": "Rachel Stein"}}]
    [result] = run([CASE], {CASE["question"]: trajectory})
    assert result.trajectory == trajectory
    assert result.tool_results == ["result of get_employee"]
    assert result.answer == "answer: File Webex for Rachel Stein."


def test_right_tools_and_right_id_score_full_marks():
    trajectory = [
        {"name": "get_employee", "input": {"query": "Rachel Stein"}},
        {"name": "check_software_subscription", "input": {"software": "Webex"}},
        {"name": "create_access_request", "input": {"employee_id": "E010", "software": "Webex", "justification": "x"}},
    ]
    [result] = run([CASE], {CASE["question"]: trajectory})
    assert result.scores == {"selection": 1.0, "necessity": 1.0, "arguments": 1.0}


def test_wrong_employee_id_is_caught_by_argument_correctness():
    trajectory = [
        {"name": "get_employee", "input": {"query": "Rachel"}},
        {"name": "create_access_request", "input": {"employee_id": "E009", "software": "Webex", "justification": "x"}},
    ]
    [result] = run([CASE], {CASE["question"]: trajectory})
    assert result.scores["selection"] == 1.0 and result.scores["arguments"] == 0.0


def test_repeated_calls_count_against_necessity_only_when_unwarranted():
    trajectory = [{"name": "get_employee", "input": {"query": "x"}}, {"name": "list_policies", "input": {}}]
    [result] = run([CASE], {CASE["question"]: trajectory})
    assert result.scores["necessity"] == 0.5
    assert result.scores["selection"] == 0.5


def test_no_argument_checks_is_na_and_left_out_of_the_average():
    good = [{"name": "get_employee", "input": {"query": "Rachel Stein"}},
            {"name": "create_access_request", "input": {"employee_id": "E010", "software": "Webex", "justification": "x"}}]
    runs = run([CASE, THANKS], {CASE["question"]: good, THANKS["question"]: []})
    assert runs[1].scores["arguments"] is None
    assert harness.average(runs, "arguments") == 1.0


def test_report_shows_each_case_na_cells_and_averages():
    runs = run([THANKS], {THANKS["question"]: []})
    report = harness.format_report(runs)
    assert "PROCESS" in report
    assert "THANKS" in report and "N/A" in report
    assert "average" in report


@pytest.mark.parametrize("argv, expected", [([], None), (["3"], 3)])
def test_limit_argument(argv, expected):
    assert harness.parse_limit(argv) == expected


@pytest.mark.parametrize("argv", [["0"], ["abc"], ["1", "2"]])
def test_bad_limit_argument_shows_usage(argv):
    with pytest.raises(SystemExit, match="Usage"):
        harness.parse_limit(argv)


class FakeJudges:
    def __init__(self):
        self.calls = []

    def result_utilization(self, question, tool_results, answer):
        self.calls.append(("utilization", tool_results))
        return 1.0, "uses results"

    def result_faithfulness(self, question, tool_results, answer):
        self.calls.append(("faithfulness", tool_results))
        return 0.5, "one unsupported claim"

    def answer_relevance(self, question, answer):
        self.calls.append(("relevance", None))
        return 1.0, "on topic"


def test_judges_get_the_joined_tool_results(monkeypatch):
    fake = FakeJudges()
    monkeypatch.setitem(__import__("sys").modules, "judges", fake)
    [result] = run([CASE], {CASE["question"]: [{"name": "get_employee", "input": {"query": "Rachel Stein"}}]}, harness.judge_outcome)
    assert (result.scores["utilization"], result.scores["faithfulness"], result.scores["relevance"]) == (1.0, 0.5, 1.0)
    assert ("utilization", "result of get_employee") in fake.calls


def test_no_tool_calls_means_utilization_and_faithfulness_are_na(monkeypatch):
    fake = FakeJudges()
    monkeypatch.setitem(__import__("sys").modules, "judges", fake)
    [result] = run([THANKS], {THANKS["question"]: []}, harness.judge_outcome)
    assert result.scores["utilization"] is None and result.scores["faithfulness"] is None
    assert result.scores["relevance"] == 1.0
    assert [name for name, _ in fake.calls] == ["relevance"]


def test_report_shows_process_and_outcome_separately():
    runs = run([CASE, THANKS], {CASE["question"]: [], THANKS["question"]: []}, fake_judge)
    report = harness.format_report(runs)
    process, outcome = report.index("PROCESS"), report.index("OUTCOME")
    assert process < outcome < report.index("WORST CASE")
    assert "relevance" in report[outcome:] and "relevance" not in report[process:outcome]


def test_worst_case_shows_its_trajectory_results_and_reasons():
    wrong = [{"name": "get_employee", "input": {"query": "Rachel"}},
             {"name": "create_access_request", "input": {"employee_id": "E009", "software": "Webex", "justification": "x"}}]
    runs = run([CASE, THANKS], {CASE["question"]: wrong, THANKS["question"]: []}, fake_judge)
    worst = harness.format_report(runs).split("WORST CASE")[1]
    assert worst.startswith(": DISAMBIG_RESOLVE")
    assert 'create_access_request({"employee_id": "E009"' in worst
    assert "result of create_access_request" in worst
    assert "create_access_request.employee_id=MISS" in worst


def test_worst_case_ignores_na_metrics():
    runs = run([THANKS], {THANKS["question"]: []}, fake_judge)
    assert runs[0].overall == pytest.approx((1.0 + 1.0 + 0.9) / 3)
