from pathlib import Path

import pytest

from backends.policies import get_policy, list_policies

POLICY_DIR = Path(__file__).resolve().parent.parent / "data" / "policies"


def test_lists_all_twelve_policies():
    names = list_policies(POLICY_DIR)
    assert len(names) == 12
    assert "remote_work_policy" in names


@pytest.mark.parametrize("name", ["remote_work_policy", "remote_work_policy.md", "Remote_Work_Policy.MD", " remote_work_policy "])
def test_get_policy_matches_name_tolerantly(name):
    policy = get_policy(POLICY_DIR, name)
    assert policy["name"] == "remote_work_policy"
    assert policy["text"].startswith("# Remote Work Policy")


def test_unknown_policy_is_an_error_that_says_what_to_do():
    with pytest.raises(LookupError, match="list_policies"):
        get_policy(POLICY_DIR, "vacation_policy")
