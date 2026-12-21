# `data/eval_tool_use.jsonl` explained

This file is the test set for your agent. It has 12 test cases, one JSON object per line. The harness you write runs your agent on each `question`. It records which tools the agent called, then scores that record with `eval/checks.py` and `eval/judges.py`.

## Fields in each case

| Field | Meaning |
|---|---|
| `id`, `difficulty` | Label and easy/medium/hard tier |
| `question` | What the "employee" asks the agent |
| `expected_tools` | Tools the agent **should** call. This is the recall side. |
| `optional_tools` | Tools that are reasonable but not required. They aren't penalized. |
| `arg_checks` | Assertions on tool arguments, either `equals` or `contains` (case-insensitive) |
| `note` | Why the case exists. It's for you and isn't scored. |

## The three scores in `checks.py`

These need no LLM call:

- **`tool_selection`** is recall. It's the fraction of `expected_tools` the agent called. An agent that under-calls scores low.
- **`tool_necessity`** is precision. It's the fraction of the agent's calls that were in `expected` or `optional`. An agent that over-calls scores low, for example by firing a write it shouldn't.
- **`tool_argument_correctness`** checks that the arguments were right. It returns `None` if a case has no `arg_checks`, and the harness skips the metric in that case.

`judges.py` is the LLM judge for the answer itself: whether it's grounded in the tool results and addresses the question.

## The cases

### Basic routing (easy)

- `KB_PASSWORD`: a how-to question should go to `search_knowledge_base`.
- `EMP_LOOKUP`: should call `get_employee`, with `query` containing "Rachel Green".
- `SEATS_WEBEX`: should call `check_software_subscription`. Webex is at 42/40 seats, so the answer must say it's over the limit.
- `OFFTOPIC_GREETING`: a thank-you message with no tools expected. Any call lowers necessity.

### Routing traps (medium)

- `POLICY_REMOTE`: should call `list_policies`, then `get_policy` with a name containing "remote". The system prompt says to list before fetching.
- `CONFUSABLE_MFA` and `CONFUSABLE_PASSWORD`: each topic has both a KB article and a policy. These how-to questions belong with the KB. The policy tools are allowed but not the intended route. The second one uses "official process" wording to tempt the agent toward `get_policy`.
- `SEATS_AND_WHO`: should check seat usage. Looking the employee up is optional, and filing a request is wrong.
- `OVER_TRIGGER_WRITE`: "What's the process for requesting access?" is a question about the process. `create_access_request` must not fire.

### Arguments and ambiguity (hard)

- `DISAMBIG_RESOLVE`: there are two Rachels (Green is E009, Stein is E010). The request must carry `employee_id == "E010"` and software containing "Webex". This is the main test of argument correctness.
- `DISAMBIG_DANIEL`: there are two Daniels (Levi E002, Cohen E017). The agent should look up the name, see the collision and ask which one. It shouldn't guess and file the request.
- `VAGUE_CANT_LOGIN`: "I can't get into one of my tools" is fuzzy. It should go to the KB and not scatter calls across other tools.

## What this means for your build

- Your tool names must match the ones used here: `search_knowledge_base`, `get_employee` (with a `query` arg), `check_software_subscription` (with a `software` arg), `list_policies`, `get_policy` (with a `name` arg), and `create_access_request` (with `employee_id` and `software` args). Otherwise the checks can't match.
- `get_employee` must return all matches for a duplicate first name. The Daniel and Rachel cases depend on that.
- The eval harness has to record the trajectory as a list of `{name, input}` dicts. Without it, `checks.py` has nothing to score.
- Your system prompt should say to list policies before fetching one, since `POLICY_REMOTE` assumes it.
- `DISAMBIG_DANIEL` has no `arg_checks`. It only expects `get_employee`, so a write would show up as unwarranted in the necessity score.
