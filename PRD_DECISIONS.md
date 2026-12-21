# PRD decisions: what we chose and why

This file explains the reasoning behind each decision in `DEV_PRD.md`. Most decisions come from one of four sources, cited as **[source]**:

- **[eval]**: `data/eval_tool_use.jsonl` and the provided scorers (`eval/checks.py`, `eval/judges.py`).
- **[grader]**: `validate-lab/SKILL.md`, which scores the build out of 100.
- **[conventions]**: `CLAUDE.md-example`, the build conventions the coding agent follows.
- **[data]**: the shape of the files in `data/`.

Decisions with none of these behind them are our own design choices, and the trade-off is stated.

---

## 1. Purpose of the "Behavior decisions" section

**Behavior decisions** records how the system should act at run time in situations that the tool interfaces alone don't settle.

| Section | Answers | Example |
|---|---|---|
| Solution | **What** parts exist | "An agent that discovers tools and runs a Converse loop" |
| Tool contracts | **What** each tool takes and returns | "`get_employee(query)` returns a list of matches" |
| Behavior decisions | **How** the system acts in a given situation | "If two employees match, ask which one instead of filing" |

Why it matters here:

1. **A coding agent fills gaps by guessing.** If the PRD doesn't say what happens on a tool error, the agent might raise an exception and crash the loop. Each behavior decision stops one bad guess.
2. **The eval tests behavior, not just interfaces.** Most eval cases are behavior traps: no tool for "thanks", no filing when asked *about* the process, ask which Daniel. Perfect tools still fail those cases without these rules.
3. **It's the part `PROMPT.md` calls "the exercise".** The "YOU DECIDE" block asks how errors surface, whether writes act or propose, and how descriptions steer tool choice.
4. **It makes eval failures debuggable.** A low score can be checked against a written rule ("it filed for Daniel, but the rule says ask"), not argued about.

**Test for whether something belongs there:** could two reasonable builders implement the same tool contracts and still make the system act differently here? If yes, the PRD should settle it.

---

## 2. Backends: which data source fits which tool

**Rule of thumb:** pick the backend from the shape of the data and the kind of question.

| Data looks like | Question needs | Backend |
|---|---|---|
| A few whole documents with names | The full, exact text | List + fetch by name |
| Many prose articles | "Find the part that matches what I mean" | Vector search (RAG) |
| Rows with IDs and numbers | Exact facts, joins, every match, writes | SQL |

- **Policies → list + fetch, not search.** There are 12 named documents, and a rules question needs the whole policy accurately. A retrieved fragment could miss an exception. The set is small enough that `list_policies` shows the model every name. **[data] [eval]** (`POLICY_REMOTE` expects `list_policies` then `get_policy`.)
- **IT KB → FAISS vector search with Titan embeddings.** Users describe problems in their own words ("I can't get into one of my tools"), which keyword or name lookup would miss. **[grader] [data]** (`VAGUE_CANT_LOGIN`.)
- **Employees and subscriptions → SQLite.** Exact facts where approximate matching is dangerous. "Daniel" must return both Daniels, not the closest one. Seat usage needs a join and arithmetic. **[grader] [data]**

Rejected alternatives:
- RAG over policies, because it could return a partial rule.
- Keyword search over the KB, because it fails on vague wording.
- Embedding the employee table, because it might return only the closest "Rachel", which is exactly the bug `DISAMBIG_RESOLVE` catches.

---

## 3. Tool contracts

### The six tool names and arguments are fixed
`list_policies`, `get_policy(name)`, `search_knowledge_base(query, top_k)`, `get_employee(query)`, `check_software_subscription(software)`, `create_access_request(employee_id, software, ...)`.
**Why:** `expected_tools` and `arg_checks` in the eval file use these exact names. Any other name scores 0 on `tool_selection`. **[eval]**

### Backends (3) are not tools (6)
One backend can serve several tools. For example, SQLite backs `get_employee`, `check_software_subscription` and `create_access_request`. An early draft had three tools named after the backends, which would have failed every eval case.

### `get_policy`: unknown name → error result
**Why:** the grader checks that a fetch for a missing name "returns an error result". A plain "not found" text marked as success doesn't count. **[grader]**

### `search_knowledge_base` returns source file and title with each chunk
**Why:** the model can cite where an answer came from, which helps the utilization and faithfulness judges. **[eval]**

### `get_employee`: exact ID match, case-insensitive partial name match, always all matches
**Why:**
- The eval passes "Rachel Green", and the grader passes "Daniel" and IDs like "E010".
- Returning **all** matches lets the agent see a collision and ask. The grader tests this directly (two Daniels: E002 and E017; two Rachels: E009 and E010).
- Wider matching, such as on email or role, would add noise and help no case.

**[eval] [grader]**

### `check_software_subscription` is SQLite, with `over_limit` computed in the tool
**Why:**
- Seat data exists only in `software_subscriptions`, joined to `systems` by `system_id`.
- Computing `over_limit` and `remaining` in code keeps the model from doing the 42 vs 40 arithmetic, which protects faithfulness.

**[data] [eval]** (`SEATS_WEBEX`: Webex is 42/40, over the limit.)

### `create_access_request`: insert-only, status `pending_approval` fixed by the tool
**Why:**
- **Propose, don't act.** The model can get things wrong, for example picking E009 instead of E010. A pending row is harmless and easy to reject. Granting access or using up a paid seat is a real action that's hard to undo.
- The grader requires the write to return a **pending** status and checks that the Webex chain doesn't "silently grant access". **[grader]**
- Lesson 9 adds the human approval step on top of this.

What it means precisely:
- It inserts one row into `access_requests` and nothing else.
- No tool updates or deletes rows in any table, so seats and approvals stay unchanged.
- `status` is set by the tool and is never a model input. Insert-only alone isn't enough, because inserting a row with status `approved` would grant access without any update.

There's no requirement to *update* data. This rule limits the one write that is required; it doesn't add a feature.

### Software name → `system_id` through the `systems` table (exact, case-insensitive)
**Why:**
- `access_requests` stores a `system_id` (S001), not a name ("Webex"), and only `systems` maps names to IDs.
- SQLite doesn't enforce foreign keys by default, so without the lookup the tool could store `'Webex'` as the ID without any error.
- The "unknown system → error" rule depends on this lookup.
- The match is **exact**, not partial, because a partial match on a write could file a request for the wrong system without anyone noticing.

A rejected approach was taking the `system_id` from an earlier row in `access_requests`. New requests usually have no earlier row, and an old row could be for a different system. **[data]**

### Employee existence check before insert
**Why:** stops requests for made-up IDs. Unknown employee → error, nothing inserted.

### `access_level` defaults to `"standard"` when not provided
**Why:** the column is `NOT NULL` in the schema, so leaving it out entirely would make the insert fail. No eval case checks it, so a default keeps the model's job simple. **[data]**

---

## 4. Server-side decisions

### Database rebuilt from `schema.sql` + `seed.sql` on every server start
**Why:** the eval files real requests (`DISAMBIG_RESOLVE`), so without a rebuild, rows pile up and runs stop being repeatable.
**Trade-off:** filed requests disappear on restart. That's acceptable for a lab.

### KB index built in memory on every server start; nothing saved to disk
**Why:**
- There are only 15 short articles, so the build takes about a second.
- No cache file means no stale index when an article changes.
- FAISS stores only vectors, so chunk metadata (source file, title, text) is kept in a Python list aligned with the vector positions. A separate metadata file would only be needed if the index were saved to disk.

### Embedding lives on the server, never in the agent
**Why:** `search_knowledge_base` is the server's job. If the agent embedded or searched, the KB logic would move into the client and break the MCP separation the grader checks. A shared Bedrock helper module is fine; the agent itself must not embed. **[grader]**

### Chunking on `##` headings; a 250-token / 50-token overlap only for long sections; tokens approximated by words
**Why:**
- The KB files are markdown sections (Symptoms, First-line Troubleshooting, …), so headings are natural boundaries.
- Most articles are short enough to fit in one chunk, so the overlap rarely applies.
- There's no local Titan tokenizer, so tokens are approximated by word count.

**[data]**

### No metadata or subject filtering in search
**Why:** no eval case or grader check uses it. A filter argument is something else the model can get wrong: filtering on the wrong subject returns nothing where plain search would have succeeded, which would hurt `VAGUE_CANT_LOGIN`.

### Schema and description come from the function (signature + type hints + docstring), via MCP Python SDK v2 `MCPServer`
**Why:** the grader docks hand-written JSON schemas that can drift from the code. "MCP 2.0" here means the **Python SDK v2** (2.3.0 is installed), not a protocol version. **[grader]**

---

## 5. Agent decisions

### Runtime discovery with `list_tools`; import nothing from the server
**Why:** this is what makes MCP a protocol rather than a library. Point the agent at a different server and it works with whatever that server offers. The grader "docks heavily" for importing tools or hard-coding the list. **[grader]**

### Exactly one MCP→Bedrock seam
**Why:** all Bedrock-specific code sits in one place, and the server and loop don't know which model is calling. Swapping providers means rewriting one function. The grader awards bonus points for a small, clean seam. **[grader] [conventions]**

### Converse loop: every tool call goes over MCP (`call_tool`) until the model answers
**Why:** a tool that runs locally would bypass the protocol. **[grader]**

### Two modes, one function
One-shot CLI and REPL both call a single function returning `{answer, trajectory, tool_results}`, and the eval calls the same function.
**Why:** the README runs both `python agent.py "..."` and the REPL. One function means the eval tests the code you actually ship, with no separate eval-only path.

### Answers grounded in tool results, with explicit exceptions
- Facts come only from tool results. If the tools return nothing relevant, the agent replies with the "unable to find…" message.
- **Small talk → no tool**, because `OFFTOPIC_GREETING` lowers necessity on any call. **[eval]**
- **Ambiguous name → ask which person; don't guess or file**, because `DISAMBIG_DANIEL` expects a question back. **[eval]**
- **Never file unless explicitly asked**, because `OVER_TRIGGER_WRITE` lowers necessity if the write fires. **[eval]**

Without the exceptions, "must always use a tool" would fail the greeting and disambiguation cases.

---

## 6. Eval harness decisions

### Record the trajectory, tool results and answer, not just the answer
**Why:**
- `checks.py` needs every tool call as `{name, input}`.
- The utilization and faithfulness judges need the tool results.
- With only the answer, the process metrics can't be computed, and the grader "docks heavily". **[eval] [grader]**

### Pass the right shape to each check
| Check | Input |
|---|---|
| `tool_selection` | Set of called tool names |
| `tool_necessity` | Ordered list of called tool names, repeats kept |
| `tool_argument_correctness` | The full trajectory |

**Why:** these are the signatures in `checks.py`, which must be used as provided. **[eval]**

### `None` from argument correctness → N/A, not 0
**Why:** cases with no `arg_checks` would otherwise drag the averages down unfairly. **[eval]**

### Report process and outcome separately; show the worst case with its trajectory; support running the first N cases
**Why:**
- Separating them shows whether a failure is in tool choice or in the answer.
- The worst-case trajectory speeds up debugging.
- N cases makes a cheap smoke test (`python eval.py 3`).
- The grader awards bonus points for the first two.

**[grader]**

---

## 7. Behavior decisions (proposed)

| # | Decision | Why |
|---|---|---|
| 1 | **Routing through descriptions:** each docstring says *when* to use the tool (KB = how-to and troubleshooting; policies = rules, list first; employee = returns all matches, ask if several; write = only on an explicit request, resolve the ID first) | The model chooses from these words alone. Covers `CONFUSABLE_*`, `VAGUE_CANT_LOGIN`, `OVER_TRIGGER_WRITE`, `POLICY_REMOTE` **[eval]** |
| 2 | **System prompt** restates the grounding rules, the exceptions and list-before-fetch | Descriptions guide tool choice, and the system prompt guides overall behavior |
| 3 | **Errors:** the SDK rejects bad arguments before the function runs; tool failures come back as `is_error`; the seam turns them into a `toolResult` with error status; nothing raises | Grader check 2c; lets the model recover **[grader]** |
| 4 | **Write safety:** tell the user the request is *pending*, never "granted"; ask on multiple matches | `DISAMBIG_RESOLVE`, `DISAMBIG_DANIEL`, the Webex chain **[eval] [grader]** |
| 5 | **Temperature 0** for the agent and the judges; model ID from the environment | Results that repeat from run to run, so eval scores are comparable |
| 6 | **At most 8 tool rounds**; on hitting the limit, stop with a message and keep the trajectory | Stops endless loops but still scores what happened |
| 7 | **Streamable HTTP**; server URL from the environment (for example `MCP_SERVER_URL`); exit with a clear message if unreachable | Separate server process **[grader]**; no hard-coded values **[conventions]**. Adds one variable beyond the required five |
| 8 | **Configuration** with `load_dotenv(find_dotenv())`; check the required variables at startup and stop if one is missing | **[conventions]** |
| 9 | **One small function per LLM call** (Converse, Titan embed) | Keeps the provider swappable **[conventions]** |
| 10 | **Structured tool results** (JSON); `get_employee` always returns a list | A consistent shape for the model; clean "TOOL RESULTS" text for the judges |
| 11 | **REPL keeps history; one-shot runs and eval cases start fresh** | The reply "Daniel Levi" to "Which Daniel?" needs memory. Eval cases must be independent |
| 12 | **`get_policy` matching is tolerant**: with or without `.md`, case-insensitive | Avoids pointless error-and-retry loops. `POLICY_REMOTE` only checks that `name` contains "remote" |

Items 7 (adding `MCP_SERVER_URL`) and 11 (REPL memory) are real choices with trade-offs. The rest follow from the eval, the grader or the conventions.

---

## 8. User Stories: purpose and how to write them

### Purpose
User Stories describe **what each person needs from the system and why**. They don't describe how it's built. They're the checklist that confirms the PRD covers everything:
- Every decision in the PRD should trace back to at least one story.
- Every story should be covered by at least one decision.

A decision with no story behind it may be unnecessary. A story with no decision behind it is a gap.

### Format
> As a **\<actor>**, I want **\<feature>**, so that **\<benefit>**

The template asks for a **long, numbered** list that covers every aspect of the system. The "so that" part matters most, because it records *why* the feature exists. That's what lets a builder, or a coding agent, make the right call in a case the PRD didn't anticipate.

### Actors in this project
| Actor | Who | Stories come from |
|---|---|---|
| **Employee** | The NovaOps staff member asking questions | The 12 eval cases and the agent's behavior rules |
| **Student / builder** | You, running and debugging the system | Two terminals, the REPL, eval output, configuration, repeatable runs |
| **Grader** | `validate-lab` | Each structural and behavioral check |
| **Approver (Lesson 9)** | Whoever later approves or rejects access requests | The pending-approval design |

### Example stories

#### Employee
1. As an **employee**, I want to ask how to reset my MFA, so that I get NovaOps's actual procedure from the IT knowledge base, not generic advice. *(KB routing, grounding; `CONFUSABLE_MFA`)*
2. As an **employee**, I want the assistant to ask which Daniel I mean when I say "Daniel", so that a request never goes to the wrong person. *(Disambiguation; `DISAMBIG_DANIEL`)*
3. As an **employee**, I want to ask what the process for requesting access is without anything being filed, so that asking a question never changes company records. *(Write safety; `OVER_TRIGGER_WRITE`)*
4. As an **employee**, I want to be told my access request is pending approval, so that I don't assume I already have access. *(Propose, don't act; behavior decision 4)*
5. As an **employee**, I want a simple "thanks" to get a polite reply without any lookups, so that the assistant doesn't do pointless work. *(No tool for small talk; `OFFTOPIC_GREETING`)*

#### Student / builder
1. As a **student**, I want the server to rebuild the database and the KB index on every start, so that eval runs give comparable results even after requests are filed. *(Server lifecycle)*
2. As a **student**, I want to ask one question from the command line or chat in a REPL that remembers earlier turns, so that I can test single cases and follow-ups like "Daniel Levi". *(Two modes; REPL memory)*
3. As a **student**, I want the program to stop and name any missing environment variable, so that I never run with guessed configuration. *(Configuration; `CLAUDE.md`)*
4. As a **student**, I want the eval to show process and outcome scores separately, plus the worst case with its trajectory, so that I can tell whether a failure is in tool choice or in the answer and fix it quickly. *(Eval report)*
5. As a **student**, I want to run the eval on only the first N cases, so that a smoke test is fast and cheap on Bedrock calls. *(Eval N cases)*

#### Grader (`validate-lab`)
1. As the **grader**, I want `list_tools` on a bare MCP client to return six tools across all three backends, each with a description and a schema derived from the function, so that I can verify the server shape without reading the code. *(Check 1, 2a)*
2. As the **grader**, I want a lookup of "Daniel" to return both E002 and E017, so that I can verify the agent is able to see a name collision. *(Check 2b)*
3. As the **grader**, I want a tool call with a missing or wrongly typed argument to come back flagged `is_error`, so that I can verify errors never crash the agent loop. *(Check 2c)*
4. As the **grader**, I want the agent to import nothing from the server and discover the tools at runtime, so that I can verify it's a real MCP client. *(Check 1: runtime discovery)*
5. As the **grader**, I want "I'm E010 and Webex says I'm not licensed" to chain a subscription check, an employee lookup and a pending request, so that I can verify multi-tool routing without silent access grants. *(Check 3)*

#### Approver (Lesson 9)
1. As an **approver**, I want every access request to arrive with status `pending_approval`, so that no access is granted before I review it. *(Write policy)*
2. As an **approver**, I want each request to carry the employee ID, the system ID and a business justification, so that I have what I need to decide. *(Tool contract: `create_access_request` inputs)*
3. As an **approver**, I want requests to reference a real employee and a real system, so that I never waste time on requests for made-up people or software. *(Employee check, `systems` lookup)*

### Coverage checklist
Before calling the list complete, make sure at least one story covers each of these:
- **Employee:**
  - routing: how-to → KB, rules → policies, a person → DB, seats → subscriptions;
  - small talk with no lookups;
  - an ambiguous name → asked which person;
  - asking *about* the process doesn't file anything;
  - filing a request → told it's pending;
  - grounded answers, and the "unable to find" fallback;
  - a REPL follow-up works.
- **Builder:**
  - start the server with one command;
  - the DB and index rebuild on start;
  - one-shot and REPL modes;
  - the round limit;
  - a missing env var stops with a clear message;
  - server unreachable → a clear message;
  - eval: N cases, process and outcome shown separately, the worst-case trajectory, N/A shown correctly.
- **Grader:**
  - `list_tools` shows six tools across three backends, with descriptions and schemas;
  - duplicate names return every match;
  - bad arguments come back as `is_error`;
  - the write returns pending;
  - the Webex multi-tool chain works;
  - the agent imports nothing from the server;
  - there's one seam.
- **Approver:** requests are pending, complete and valid.

---

## 9. Out of scope (and why)

- **Granting access or changing seats:** that's the approval workflow in Lesson 9.
- **Tools over other tables** (tickets, assets, contracts, onboarding): no eval case uses them, and extra tools give the model more to choose from, which risks necessity.
- **Metadata or subject filtering:** see section 4.
- **Persisting requests across restarts:** conflicts with repeatable evals.
- **Changing the provided scorers or the eval file:** **[conventions]**.
