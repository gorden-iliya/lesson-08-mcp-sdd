# PRD: NovaOps MCP Tool Server, Agent and Tool-Use Eval

> **Status:** DRAFT, to be refined in a grilling session.
> Items marked **▢ TO CONFIRM** are proposals from our discussion that haven't been decided yet.

## Problem Statement

I'm a student in Lesson 7/8 of the DevOpsExperts AI agents course, and I have to rebuild the "multi-tool MCP server" exercise from a partial spec. The only things provided are the eval scorers (the trajectory checks and the LLM judges) and the NovaOps data: 12 policy files, 15 IT knowledge-base articles, and a SQLite schema with seed data. There's no server, no agent, no seam between MCP and the model, and no eval harness. The spec deliberately leaves out the important design decisions: which tools to expose, how the agent discovers them, how MCP tools map to Bedrock's tool format, how a state-changing tool behaves, and what the eval records.

Without those decisions, a coding agent would produce something that runs but misses the point. For example, an agent that imports the tool functions directly isn't really an MCP client, and an eval that scores only the final answer can't measure tool use. I need a design I can defend, built so that it scores well on the `validate-lab` grader and teaches me how MCP, tool-calling agents and tool-use evals actually work.

NovaOps employees, the in-world users, need an assistant that answers IT, policy and people questions from the company's own data. It has to choose the right source, resolve ambiguous names correctly, and never grant access on its own.

## Solution

A system of three runnable parts:

1. **An MCP server**, started in its own terminal. It exposes six NovaOps tools over three backends:
   - **Policies:** list policies and fetch one by name.
   - **IT knowledge base:** semantic search over Titan embeddings in a local FAISS index.
   - **Employee database:** look up employees, check software seat usage, and file an access request. The access request is recorded as **pending approval** and is never granted.

   Each tool's schema and description come from the function's own signature and docstring.
2. **An agent**, run as a one-shot question or as an interactive REPL. It connects to the server over MCP and **discovers** the tools at runtime. It then converts them to Bedrock's tool format in **one seam** and runs a Bedrock Converse loop. Every tool call goes over MCP, and tool errors go back to the model so it can recover.
3. **An eval harness.** It runs the same agent loop over the 12 cases in the eval file, recording the trajectory and the tool results along with the answer. It scores each run with the provided process checks and LLM judges, then prints a table: process and outcome scores shown separately, plus the worst case with its trajectory.

## User Stories

### Employee (in-world user)
1. As an employee, I want to ask how to reset my password, so that I get the steps from the IT knowledge base.
2. As an employee, I want to ask a vague question like "I can't get into one of my tools", so that the assistant points me to relevant troubleshooting steps instead of guessing.
3. As an employee, I want to ask how to work from home securely, so that I get an answer based on the actual remote-work policy.
4. As an employee, I want to ask about a colleague's role and location, so that I get accurate facts from the employee directory.
5. As an employee, I want to ask whether a tool is over its seat limit, so that I understand why I might be locked out.
6. As an employee, I want to ask the assistant to file an access request for someone, so that the request reaches an approver without me filling in forms.
7. As an employee, I want the assistant to ask which person I mean when a name matches more than one employee, so that the request goes to the right person.
8. As an employee, I want to be told that my request is pending approval, so that I don't assume access was granted.
9. As an employee, I want to ask what the process for requesting access is without the assistant filing anything, so that asking about a process never changes state.
10. As an employee, I want a simple "thanks" to get a polite reply with no lookups, so that the assistant doesn't do pointless work.
11. As an employee, I want answers grounded in company data, with no invented IDs or numbers, so that I can trust them.
12. As an employee, I want a sensible reply when a policy or employee doesn't exist, so that I'm not left with a crash or silence.

### Student (builder)
13. As a student, I want to start the server with a single command, so that the agent and the eval have something to connect to.
14. As a student, I want the server to rebuild the database from schema and seed on every start, so that eval runs are repeatable even after writes. **▢ TO CONFIRM**
15. As a student, I want the KB index built automatically on server start, so that I have no separate indexing step to forget.
16. As a student, I want the agent to learn the tools only from the server, so that pointing it at a different MCP server just works.
17. As a student, I want exactly one place that converts MCP tools to Bedrock's tool format, so that swapping model providers touches one function.
18. As a student, I want tool descriptions written as routing instructions, so that the model picks the KB for how-to questions and the policies for rules questions.
19. As a student, I want a one-shot CLI mode and a REPL mode, so that I can test single questions and also explore interactively.
20. As a student, I want the agent loop to stop after a maximum number of tool rounds, so that a confused model can't loop forever. **▢ TO CONFIRM: limit around 8**
21. As a student, I want the agent to return the answer, the trajectory and the tool results from one function, so that the CLI and the eval exercise the same code.
22. As a student, I want schema violations rejected before the tool function runs, so that bad arguments never reach the backends.
23. As a student, I want tool errors to come back to the model as error results, so that the loop doesn't crash and the model can recover.
24. As a student, I want missing environment variables to stop the program with a clear message, so that I never run with guessed configuration.
25. As a student, I want to run the eval on the first N cases, so that a quick smoke test is cheap.
26. As a student, I want the eval to print the process metrics and the outcome metrics separately, so that I can see whether a failure is in tool choice or in the answer.
27. As a student, I want the eval to show the worst case together with its trajectory, so that I can debug the biggest failure quickly.
28. As a student, I want metrics that don't apply to a case to show as N/A rather than 0, so that averages aren't distorted. **▢ TO CONFIRM: skip the utilization and faithfulness judges when no tools were called**
29. As a student, I want a `PROMPT.md` that records each design decision and its trade-off, so that the decisions are defensible and graded as mine. **▢ TO CONFIRM: is PROMPT.md a deliverable?**

### Grader (`validate-lab`)
30. As the grader, I want to call `list_tools` on a bare MCP client and see tools covering all three backends, so that I can verify the server shape.
31. As the grader, I want each tool to carry a non-empty description and a schema derived from the function, so that I can verify there's no hand-written JSON.
32. As the grader, I want a lookup of a duplicated first name to return every match, so that I can verify disambiguation is possible.
33. As the grader, I want missing and wrongly typed arguments to come back flagged as errors, so that I can verify errors don't crash anything.
34. As the grader, I want the write tool to return a pending status, so that I can verify propose-don't-act.
35. As the grader, I want the multi-tool Webex question for E010 to chain a subscription check, an employee lookup and a pending request, so that I can verify multi-step routing.

### Course continuity
36. As a future Lesson 9 student, I want the write tool to go through a pending-approval gate, so that I can add a human approval step later without redesigning it.

## Implementation Decisions

### Modules
- **Server module:** declares the six tools through the MCP SDK v2 `MCPServer`, using each function's signature and docstring as its schema. It serves over **streamable HTTP**, which keeps the client and server separate. It holds no Bedrock-specific code.
- **Policy backend:** lists policy names from the policy folder and fetches one by name. An unknown name returns an error result.
- **RAG backend (deep module):** a small interface for building the index and searching it with a query and a k. Internally it reads the KB articles, chunks them, embeds them with Titan, normalizes the vectors and stores them in FAISS inner-product, which gives cosine similarity.
  - Each result carries the source file, the title and the score. **▢ TO CONFIRM:** also include the header metadata (KB ID, related systems). That would be returned only, never used as a filter.
- **DB backend (deep module):** builds the database from schema and seed, then offers four operations: employee lookup, subscription check, access request and connection management.
- **Client and seam module:** connects to the server, runs `initialize` and `list_tools`, and calls tools. It contains the **only** Bedrock-specific conversion: one function that turns MCP tool definitions into Bedrock `toolConfig`, and one that turns an MCP call result into a Bedrock `toolResult`.
- **Agent module:** the Converse loop plus the CLI and REPL. It has one entry point that takes a question and returns the answer, the trajectory and the tool results.
- **Eval harness module:** loads the cases, runs the agent, calls the provided checks and judges, and prints the reports.

### Tool contracts (the names and arguments are fixed by the eval file)
| Tool | Inputs | Output / behavior |
|---|---|---|
| `list_policies` | none | Policy names |
| `get_policy` | `name` | Full policy text. Unknown name → error |
| `search_knowledge_base` | `query`, optional `top_k` (default 3) | Top-k chunks with source and score |
| `get_employee` | `query` (an ID or a name) | A **list** of every match. An empty list means no match |
| `check_software_subscription` | `software` | Seat limit, active seats, remaining seats, computed `over_limit`, renewal date, status |
| `create_access_request` | `employee_id`, `software`, `justification` (**▢ TO CONFIRM:** `access_level`) | Inserts a row with status `pending_approval` and returns the request ID and status. Never changes seats. Unknown employee or system → error |

### Behavior decisions
- **Routing through descriptions:** the KB tool says "how-to and troubleshooting". The policy tools say "rules and requirements, list first". The write tool says "only on an explicit request to file; resolve the ID first; if several match, ask".
- **System prompt:** list policies before fetching one; ask when a name is ambiguous; never file a request unless asked; ground every answer in tool results. Temperature is 0.
- **Errors:** SDK schema validation handles argument errors, and tool-level checks return error results. Both reach Bedrock as a `toolResult` with error status and never as an exception.
- **Configuration:** everything comes from the environment through dotenv. The required variables are checked at startup, and the program stops if one is missing. Nothing is hard-coded, and the model IDs come from the environment.
- **LLM calls:** each Bedrock call lives in one small function, per the build conventions in `CLAUDE.md`.
- **Provided scorers:** they're imported as they are and never edited.

### Eval harness contract
- For each case it records the trajectory as an ordered list of `{name, input}`, the tool results as text, and the final answer.
- It derives the set of called tools for selection and the ordered list of called tools for necessity, and passes the full trajectory to argument correctness.
- An argument-correctness result of `None` is shown as N/A.
- Its output is a table with one row per case, the process and outcome averages, and a section for the worst case.

## Testing Decisions

- **What makes a good test:** it checks external behavior through a module's public interface (tool inputs to outputs, the seam's input to output) and doesn't depend on internals. It's deterministic where possible, with no Bedrock calls in unit tests.
- **Modules to test** **▢ TO CONFIRM which ones you want:**
  - **DB backend:** a known ID returns the right record; "Daniel" returns E002 and E017; "Rachel" returns E009 and E010; Webex shows 42/40 with `over_limit` true; an access request returns `pending_approval` and seat counts don't change; an unknown employee is an error.
  - **Policy backend:** listing returns 12 names; fetching a known name returns its text; an unknown name is an error.
  - **Seam:** a sample MCP tool definition becomes the exact Bedrock `toolSpec` envelope; an error result becomes a `toolResult` with error status.
  - **Server over MCP (integration):** a bare client sees six tools with descriptions and schemas; a missing or wrongly typed argument returns an error result.
  - **RAG backend:** tested with a stubbed embedder, so the index and search logic run with no Titan call.
- **End-to-end:** the eval harness itself (the 12 cases) is the end-to-end behavioral test. `validate-lab` is the external acceptance test.
- **Prior art:** the provided trajectory checks are the model for deterministic scoring. The repo has no existing unit tests.

## Out of Scope

- Actually granting access or changing seat counts. The approval workflow belongs to Lesson 9.
- Authentication or authorization of the people asking questions.
- Metadata or subject filtering in the KB search.
- Any model provider other than Bedrock, beyond keeping the seam swappable.
- Persisting filed access requests across server restarts.
- A web UI. The interface is the CLI and REPL only.
- Changing the provided scorers or the eval case file.
- Tools over other tables in the schema (tickets, assets, contracts, onboarding tasks). **▢ TO CONFIRM**

## Further Notes

- The MCP SDK v2 API (`MCPServer`, the client class, result field names) needs to be checked against the installed package before coding, because v2 removed `fastmcp` and renamed fields.
- `validate-lab` gives bonus points above 100 for:
  - a smaller, cleaner seam;
  - cleanly separated backends;
  - richer tool descriptions;
  - an eval that separates process from outcome and drills into the worst case.

  This design aims at all four.
- The grader expects the reference agent under `../code/`, which isn't in this repo, so only the structural and behavioral checks can run locally.
- Open questions for the grilling session: every item marked **▢ TO CONFIRM**, plus where to build (this repo or a fresh clone) and whether to post this PRD as a GitHub issue.
