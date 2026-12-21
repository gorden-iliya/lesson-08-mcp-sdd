"""The behavior rules the system prompt must carry (PRD: Behavior decisions 2 and 4)."""
import pytest

from agent import SYSTEM_PROMPT


@pytest.mark.parametrize(
    "rule",
    [
        "only from the tool results",
        "unable to find information related to the question",
        "without calling any tool",
        "ask the user which one",
        "only when the user explicitly asks",
        "pending approval",
        "list_policies first",
        "search the knowledge base first",
    ],
)
def test_system_prompt_states_the_rule(rule):
    assert rule in SYSTEM_PROMPT
