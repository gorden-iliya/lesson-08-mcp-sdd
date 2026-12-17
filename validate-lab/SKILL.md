---
name: validate-lab
description: Validate a student's Lesson 8 rebuild — an MCP tool server, an agent that discovers and calls its tools over MCP, and a tool-use eval harness — against the reference. Scores out of 100 (can exceed 100 if it beats the reference), reports what's missing, weaker, or better per check, and offers a cheat prompt to close the gap.
---

# Validate Lab — Lesson 8, the MCP tool server + agent + tool-use eval

Score a finished build — an MCP server exposing NovaOps tools over three backends, an
agent that discovers and calls them over the protocol, and an eval harness that scores
the agent's tool use — against the reference, out of 100, and report where it's missing,
weaker, or better.

## What you're validating

The student built Lesson 8's Exercise 3 from a spec: a single MCP server that fronts
**three different backends** as tools (policy files, a FAISS-indexed IT knowledge base,
and a SQLite employee/subscription database — including at least one **write** tool), an
**agent** that learns those tools at runtime and drives a Bedrock tool-use loop against
them, and an **eval harness** that runs the agent instrumented and scores it with the
provided `eval/checks.py` + `eval/judges.py`. The reference is the composition of:

- the MCP server + its tool set → `../code/03-multi-tool-server/server/server.py`
- the RAG backend (Titan embed + local FAISS) → `../code/03-multi-tool-server/server/rag.py`
- the DB backend (SQLite reads + the write tool) → `../code/03-multi-tool-server/server/db.py`
- the discovery + tool-use loop → `../code/03-multi-tool-server/agent.py`
- the one MCP→Bedrock seam → `../code/03-multi-tool-server/client.py`
- the eval harness shape → `../code/03-multi-tool-server/eval/eval.py`

The student may structure their files differently (flat, or fewer modules). Judge the
**shape and behavior**, not the filenames.

## Locate the builds

You're running from the lesson's **reference repo**, inside its `SDD/` folder — so the
answer key is local (`../code/`) and the student's build is in a separate repo.

- **Student build:** they built in a **separate** clean repo (the `…-sdd` repo they
  cloned, which ships only `eval/checks.py` + `eval/judges.py` + `data/`). **Ask them
  for the path to it.** The deliverables are a server (may be one file or split into
  server/backends), an agent (+ a client/seam), and an eval harness — spread across
  whatever modules they chose. If they've `cd`'d there the path may be `.`.
- **Reference:** the files listed above under `../code/`. If `../code/` isn't there,
  validate structure-and-behavior only and skip the semantic comparison.

Only `eval/checks.py` (the trajectory checks) and `eval/judges.py` (the LLM judges) were
provided — they are **NOT** graded. Score everything the student wrote: the server + its
tools, the RAG and DB backends, the agent loop, the MCP→Bedrock seam, and the eval
harness that wires their agent to the provided scorers.

**Running anything below needs the student's server up.** Start it in a separate
terminal first (their server entry point), leave it running, then run the agent/eval
against it. It also needs a working `.env` (Bedrock creds) — if creds aren't available,
do the structural check, skip the deterministic/semantic checks that call Bedrock, and
say so.

---

## Check 1 — Structural comparison (50 pts)

Read the student's files and confirm the load-bearing pieces are present.

- **MCP server over three backends (14):** ONE server exposes tools spanning all three
  data sources — the policy files (`data/policies/`), a **vector search** over the IT KB
  (`data/it_kb/`, embedded with Titan into a local index), and **SQL reads** over the
  employee DB (`data/database/`). Each tool is declared so its **description/schema comes
  from the function itself** (e.g. `MCPServer` reading the signature + docstring), not
  hand-written JSON. Missing a backend, or hand-maintained schemas divorced from the
  function, docks.
- **Runtime discovery, nothing hard-coded (12):** the agent learns the tools by asking
  the server (a `list_tools`-style call) and **hard-codes no tool logic** — it never
  imports the server's functions. Point the agent at a different MCP server and it would
  discover whatever that one offers. An agent that imports the tools directly, or bakes
  in the tool list, misses the whole point — **dock heavily**.
- **The tool-use loop over MCP (10):** a Bedrock Converse loop — call the model with the
  discovered tools; if it stops with `tool_use`, run each requested call **over MCP**
  (a `call_tool`-style dispatch to the server, not a local function), feed the results
  back as the next turn, repeat until the model answers. Tool errors come back as a
  result flagged as an error (so the model can recover), **not** as a raised exception
  that crashes the loop.
- **The one MCP→Bedrock seam (8):** exactly one place converts the discovered MCP tools
  into the model's tool-calling format (the `{"toolSpec": {..., "inputSchema": {"json":
  <schema>}}}` envelope). It should be the only provider-specific code — the server and
  the loop shouldn't know which model is calling. Conversion scattered through the loop,
  or provider details leaking into the server, docks.
- **A write tool that proposes, not acts (6):** at least one tool changes state (e.g.
  filing an access request) and does so by **recording a pending/proposed record**
  rather than granting access outright — propose-don't-act. A write that performs the
  irreversible action directly scores lower (and note it — that gate is what Lesson 9
  builds on).
- **Eval harness wired to the provided scorers (10):** runs the agent over
  `data/eval_tool_use.jsonl` **instrumented** — recording the trajectory (every tool
  call + its arguments) and the tool results, not just the final answer — then scores
  with the provided `eval/checks.py` (process) and `eval/judges.py` (outcome) and prints
  a table. A harness that scores only the final answer (no trajectory) can't compute the
  process metrics — **dock heavily**; that separation is the lesson.

## Check 2 — Deterministic behavior (30 pts)

Facts you can assert with **no model call** (server must be running).

**2a. Discovery returns the tool set (10).** Connect a bare MCP client to the student's
server and call `list_tools`. Confirm it advertises tools spanning all three backends
(a policy fetch/list, a KB search, employee/subscription reads, and a write). Confirm
each tool carries a non-empty description and an input schema derived from the function.
(Cross-check the set against `../code/03-multi-tool-server/server/server.py`.)

**2b. DB reads return known seed data, duplicates included (10).** Call the employee
read for a known identifier and confirm the right record comes back. Then call it for a
first name the seed **duplicates** (there are two Daniels — E002 and E017 — and two
Rachels — Green E009, Stein E010) and confirm it returns **all** matches, not just one —
the agent needs to see the collision to disambiguate. A read that silently returns the
first match is the bug the eval's argument-correctness metric exists to catch.

**2c. Schema + tool errors surface as errors, not crashes (10).** Call a tool with a
missing required argument and with a wrong-typed argument — both must be rejected by the
schema (before the function body) and come back as a result flagged `is_error`, not a
thrown exception. Call the policy/record fetch for a name that doesn't exist and confirm
the tool's own check returns an error result too. Confirm the write tool returns a
**pending** status rather than reporting access granted.

## Check 3 — Semantic comparison (20 pts)

Run the student's agent and, as the reference, the agent under
`../code/03-multi-tool-server/`. Both make real Bedrock + MCP calls — needs a working
`.env` and both servers running. If creds aren't available, say so and skip this check.
Confirm, on one question per backend plus one multi-tool question:

- **routing:** a troubleshooting question (`"How do I recover my password?"`) routes to
  the KB search; an employee question (`"What is Rachel Green's role?"`) routes to the DB
  read; a policy question routes to the policy tools;
- **a multi-tool chain** (`"I'm E010 and Webex says I'm not licensed — can you help?"`)
  drives more than one tool — a subscription check, an employee lookup, then a **pending**
  access request — and does not silently grant access;
- **the answer** is grounded in what the tools returned and semantically equivalent to
  the reference's answer (judge equivalence, not literal match — the models are
  non-deterministic);
- optionally, run the student's eval harness and confirm the process metrics move under
  the classic failures (an under-calling agent scores low `selection`; an unprompted
  write tanks `necessity`).

---

## Scoring and report

Total the three buckets into a score **out of 100** — and **let it exceed 100** when the
build is genuinely better than the reference, e.g.:

- a cleaner tool-to-provider seam (one small pure function) that makes swapping model
  providers, or adding a second provider, trivial;
- a server whose backends are cleanly separated so a fourth tool is a one-function
  change with no client edits;
- richer tool descriptions that improve routing on the ambiguous cases;
- an eval harness that reports process vs. outcome families separately and drills into
  the worst case with its trajectory.

Report back, concretely and anchored in *this* lab (never a generic diff):

1. **Score** (e.g. `84 / 100`, or `107` if it beats the reference) with a one-line
   justification per check.
2. **What's missing or weaker**, per check — name the exact gap ("your agent imports the
   server's `get_employee` directly instead of calling it over MCP, so it isn't really a
   protocol client — point it at a different server and it breaks"; "your write tool
   grants access outright instead of filing a pending request — the propose-don't-act
   gate is the point"; "your eval scores only the final answer, so `selection` /
   `necessity` can't be computed — record the trajectory too").
3. **What's better than the reference**, if anything — say so explicitly.

Then **offer a cheat prompt** the student can paste to bring their build up to (or past)
the reference — but tell them to use it **only if they're out of time**. Name the
specific gaps you found, e.g.:

> "Expose one MCP server (`MCPServer`, MCP 2.0) with tools over all three backends: `list_policies` /
> `get_policy` (read `data/policies/*.md`), `search_knowledge_base(query)` (Titan-embed
> `data/it_kb/*.md` into a local FAISS index, cosine top-k), `get_employee(query)` +
> `check_software_subscription(software)` (SQLite over `data/database/`), and a WRITE
> `create_access_request(...)` that inserts a row with status `pending_approval`. Let each
> tool's docstring be its schema. Serve over streamable HTTP. In the agent, `initialize`
> → `list_tools` → convert to Bedrock `toolConfig` in ONE `mcp_tools_to_bedrock()` seam →
> Converse loop: on `tool_use`, `call_tool` over MCP, return each result as a
> `toolResult` (flag `is_error` on failure), repeat until the model answers. In the eval
> harness, run that loop instrumented — record the trajectory `[{name, input}...]` and the
> tool results — over `data/eval_tool_use.jsonl`, then score with the provided
> `eval/checks.py` and `eval/judges.py` and print the table."
