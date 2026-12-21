# PRD: NovaOps MCP tool server evaluation of agent tool-use project

## Problem Statement
We're required to build an agent for the NovaOps company that works through an MCP server,
and to evaluate how well the agent uses the server's tools (which tools it picks, with what
arguments, and whether its answers are grounded in what the tools return).

The NovaOps agent answers employee questions in the following domains:
1. Company records in the database. The tools the eval uses cover employees (role, location, ID)
   and software subscriptions (seat limit vs. active seats).
2. IT how-to and troubleshooting information, e.g. AWS access, VPN access, Slack onboarding, MFA reset.
3. Company policies (HR, IT and security, procurement), e.g. expense policy, remote work policy,
   security and MFA policy, SaaS procurement policy.

Beyond answering, the agent can also take one action: filing an access request for an employee.
It must never grant access directly. It records the request with a pending-approval status,
and only when the user explicitly asks it to file one.

The goal is to build a working code base using the SDD (spec-driven development) methodology.
Only a few files are the starting point, and the project needs to be bootstrapped from them.

The files we start with:
- The /data folder has 3 data sources:
1. /database: schema.sql + seed.sql for company records, loaded into a SQLite DB.
2. /it_kb: IT knowledge-base articles, embedded with Amazon Titan embeddings into a local FAISS vector index.
3. /policies: company policies, read by parsing the *.md files.
- /data/eval_tool_use.jsonl: the test cases (see below).
- eval/checks.py and eval/judges.py: the provided scorers (see below). They must be used as provided, without changes.
- PROMPT.md: the partial task spec. CLAUDE.md-example: the build conventions. requirements.txt: the dependencies.

What we must build ourselves: the MCP server and its tools, the agent, and the eval harness.
The eval harness runs the agent over the test cases, records the agent's trajectory
(every tool call as {name, input}), the tool results and the final answer,
and then scores them with the provided scorers. The result is graded by the validate-lab skill.

Test cases and scorers:
1. /data/eval_tool_use.jsonl is the test-case data file: each line is one question to run the agent on,
and then score the result.
The properties for each record are:
- id: the case identifier
- difficulty: a label (easy / medium / hard); no scorer reads it
- question: the query the employee sends
- expected_tools: the tools the agent must call to answer the question
- optional_tools: tools the agent may call without penalty, but that are not required
- arg_checks: assertions the agent's tool arguments must pass.
It's a list of dictionaries with the following properties:
a. tool: the tool whose call is checked.
b. arg: the argument name.
c. equals: the argument value must match this exactly (case-insensitive), or
d. contains: the argument value must contain this substring (case-insensitive).
Each check has either equals or contains.
- note: explains the whole case: why it exists and which trap it tests. Nothing scores it.
2. eval/judges.py: three LLM judges (the outcome metrics). Each one is a single Bedrock Nova call
with its own rubric as the system prompt, and they share one forced tool (submit_score)
so the LLM always returns {score, reason}. They evaluate the following answer properties:
- result_utilization: is the answer built from the tool results, or written from the model's own knowledge?
- result_faithfulness: is every claim in the answer supported by the tool results (no invented IDs or numbers)?
- answer_relevance: does the answer address the question? The judge sees only the question and the answer.
Asking which of two people is meant counts as relevant.
3. eval/checks.py: three deterministic checks (the process metrics), run without calling an LLM.
All three work on the recorded trajectory. Only tool_argument_correctness uses arg_checks;
the other two use expected_tools and optional_tools.
- tool_selection (recall): did the agent call the tools the case requires?
score = expected tools that were called / number of expected tools. No expected tools → 1.0.
- tool_necessity (precision): were the agent's tool calls warranted?
score = calls to tools in expected_tools or optional_tools / all tool calls (repeats counted).
An extra call, such as an unprompted write, lowers it. No calls at all → 1.0.
- tool_argument_correctness: were the argument values right?
score = checks passed / total checks for the case. A check passes if any call to that tool
had a matching value. If the case has no arg_checks, it returns None (N/A), not a score.

## Solution

a system with 3 runnable parts:
1. an mcp server with 6 tools that use 3 backends:
- database: on every server start, the SQLite DB is rebuilt from schema.sql + seed.sql,
so eval runs are repeatable even after writes.
- KB index: built in memory on every server start from the KB articles (see the KB backend). chunk metadata (source file, title, text) is kept in a list aligned with FAISS positions. nothing is saved to disk.
- chunking: split each KB article on its ## headings, keeping the article title with each chunk. if a section exceeds 250 tokens, split it further with a 50-token overlap. tokens are approximated by word count, since there is no local Titan tokenizer
- policies: list the policy names from the policy *.md files, and fetch one policy's full text by name. 
there's no search. the model lists first, then fetches.

use MCP Python SDK v2 with docstring for description and function name as the tool's name.
the input schema comes from the function signature and type hints.

2. an agent that contains:
- connects to the MCP server and discovers its tools at runtime (list_tools). It imports nothing from the server and hard-codes no tool list.
- converts the discovered tools to Bedrock's tool format in one place (the MCP-Bedrock seam), and converts tool results back into Bedrock toolResult blocks. this is the only Bedrock-specific code.
- runs a Bedrock Converse loop. when the model asks for a tool, the agent calls it over MCP (call_tool) and sends the result back as the next turn. it repeats until the model gives a final answer, up to a maximum number of rounds. the request is sent to bedrock-runtime vendor to the model in the .env as BEDROCK_MODEL_ID.
- tool errors go back to the model as error results, never as exceptions, so it can recover.
- runs in two modes: one-shot (a question as a command-line argument) and an interactive REPL. both call the same function, which takes a question and returns the answer, the trajectory and the tool results. the eval calls that same function.
- factual answers must come from tool results, never from the model's own knowledge. if the tools return nothing relevant, reply "was unable to find information related to the question: {question}". exceptions:
   - small talk (greetings, thanks): reply politely without calling any tool.
   - ambiguous requests (a name that matches several employees): ask the user which one they mean; don't guess, and don't file anything.
   - never file an access request unless the user explicitly asks to file one.

3. an evaluation that conducts the following flow:
a. for each case in the eval file, run the agent and record: the trajectory (every tool call as {name, input}, in order), the tool results and the final answer.
b. score the process with eval/checks.py (selection, necessity, argument correctness, where None means N/A) and the outcome with eval/judges.py (utilization, faithfulness, relevance). for judges: in cases where the agent made no tool calls, there are no tool results, so result_utilization and result_faithfulness are skipped (N/A) instead of scoring 0.
c. print a table with one row per case, process and outcome averages shown separately, and the worst case with its trajectory. support running only the first N cases.

## User Stories

### Employee
1. As an employee, I want to ask how to reset my MFA, so that I get NovaOps's actual procedure from the IT knowledge base, not generic advice.
2. As an employee, I want the assistant to ask which Daniel I mean when I say "Daniel", so that a request never goes to the wrong person.
3. As an employee, I want to ask what the process for requesting access is without anything being filed, so that asking a question never changes company records.
4. As an employee, I want to be told my access request is pending approval, so that I don't assume I already have access.
5. As an employee, I want a simple "thanks" to get a polite reply without any lookups, so that the assistant doesn't do pointless work.
6. As an employee, I want to ask how to work from home securely, so that I get an answer based on the actual remote work policy, not general tips.
7. As an employee, I want to ask about a colleague's role and location, such as Rachel Green's, so that I get accurate facts from the employee directory.
8. As an employee, I want to ask whether Webex is over its seat limit, so that I understand why someone might be locked out.
9. As an employee, I want to be told plainly when the assistant can't find the information, so that I never act on a made-up answer.
10. As an employee, I want a vague question like "I can't get into one of my tools" to lead to relevant troubleshooting steps, so that I get help even when I don't know exactly what to ask.

### Student / builder
11. As a student, I want to start the server with a single command, so that the agent and the eval always have something to connect to.
12. As a student, I want the server to rebuild the database and the KB index on every start, so that eval runs give comparable results even after requests are filed.
13. As a student, I want to ask one question from the command line or chat in a REPL that remembers earlier turns, so that I can test single cases and follow-ups like "Daniel Levi".
14. As a student, I want the program to stop and name any missing environment variable, so that I never run with guessed configuration.
15. As a student, I want the agent and the eval to exit with a clear message when the server isn't reachable, so that I immediately know to start it instead of reading a stack trace.
16. As a student, I want the agent loop to stop after at most 8 tool rounds, so that a confused model can't loop forever, and the trajectory so far is still scored.
17. As a student, I want the eval to show process and outcome scores separately, plus the worst case with its trajectory, so that I can tell whether a failure is in tool choice or in the answer and fix it quickly.
18. As a student, I want to run the eval on only the first N cases, so that a smoke test is fast and cheap on Bedrock calls.

### Grader (validate-lab)
19. As the grader, I want list_tools on a bare MCP client to return six tools across all three backends, each with a description and a schema derived from the function, so that I can verify the server shape without reading the code.
20. As the grader, I want a lookup of "Daniel" to return both E002 and E017, so that I can verify the agent is able to see a name collision.
21. As the grader, I want a tool call with a missing or wrongly typed argument to come back flagged is_error, so that I can verify errors never crash the agent loop.
22. As the grader, I want the agent to import nothing from the server and discover the tools at runtime, so that I can verify it's a real MCP client.
23. As the grader, I want exactly one place in the code that converts MCP tools to Bedrock's tool format, so that I can verify the model provider can be swapped by changing one function.
24. As the grader, I want "I'm E010 and Webex says I'm not licensed" to chain a subscription check, an employee lookup and a pending request, so that I can verify multi-tool routing without silent access grants.

### Approver (Lesson 9)
25. As an approver, I want every access request to arrive with status pending_approval, so that no access is granted before I review it.
26. As an approver, I want each request to carry the employee ID, the system ID and a business justification, so that I have what I need to decide.
27. As an approver, I want requests to reference a real employee and a real system, so that I never waste time on requests for made-up people or software.

## Implementation Decisions

### Tool contracts:
tools using MCP Python SDK v2 that the eval_tool_use.jsonl expects:
1. list_policies: get all policies names by the /data/policies *.md files
2. get_policy: get a specific policy by input "name". get full policy text. if not found -> error result
3. search_knowledge_base: search the vector store FAISS, returning chunks and score. use the "query" input. optional "top_k" input, default top_k = 3.
also return the source file name or title with each chunk, so the model can cite it.
kb_backend (server side): at server start, read the kb articles, chunk them, embed each chunk with the Titan model (BEDROCK_EMBEDDING_MODEL_ID) and add them to the FAISS index. search_knowledge_base embeds the query the same way and returns the top-k chunks. the agent never embeds or searches. It only calls the tool.
4. get_employee: search the SQLite db, the employees table. input is "query" (ID or a name). when match return a list. empty list if not found
ID search: by matching IDs like "E010". to get by name: use case-insensitive partial match. query returns all matching records.
5. check_software_subscription: search SQLite db by input "software" and output is: Seat limit, active seats, remaining seats, computed `over_limit`, renewal date, status. the software name is matched against systems.system_name (exact, case-insensitive). unknown software -> error result.
6. create_access_request: creates a new record of access request in the SQLite access_requests table. allowed to only insert a record. never to update a record. the status of the inserted record is "pending_approval"
 the input contains:
`employee_id`, `software`, `justification` ,`access_level` (default value is "standard" if not provided). 
returns a request ID and status. 
steps:
a. Find the system: systems where LOWER(system_name) = LOWER(software) gives the system_id (Webex → S001). No match → error, nothing inserted.
b. Check the employee: employee_id must exist in employees. Not found → error, nothing inserted.
c. Insert into access_requests with that system_id and status pending_approval.

### Behavior decisions:
1. Routing through descriptions:
each tool's docstring describes when to use it, not only what it does. the model chooses tools from these words alone.
- search_knowledge_base: "How-to and troubleshooting steps: resets, can't log in, setup, error messages. Use for 'how do I...' questions."
- list_policies: "List company policy names. call this before get_policy."
- get_policy: "Full text of one company policy: rules, requirements, what is allowed. use for 'what's the rule / policy on...' questions."
- get_employee: "Look up employees by ID or name. returns all matches. if more than one matches, ask the user which person they mean."
- check_software_subscription: "Seat limit and usage for a software product. use for license and seat questions."
- create_access_request: "File an access request (recorded as pending_approval). use only when the user explicitly asks to file one, not when they ask about the process. Resolve employee_id with get_employee first."

2. system prompt:
**Decision**: a short system prompt restating the agent rules from the solution sections:
- Ground facts in tool results.
- Reply "unable to find..." when the tools return nothing relevant.
- Use no tool for small talk.
- ask when a name is ambiguous.
- file a request only when explicitly asked.
- list policies before fetching one.

**why**: the descriptions guide which tool is picked, and the system prompt guides the overall behavior. having both makes the routing more reliable.

3. Errors:
**Decision**:
- the SDK rejects a missing or wrongly typed argument against a schema, before the function runs.
- a tool's own failure, such as an unknown policy, employee or system, raises or returns an error. the SDK sends it back as a result flagged is_error.
- the seam converts that result into Bedrock toolResult with status: "error". nothing in the loop raises an exception.

**why**: grader check 2c, and it lets the model recover, for example by calling list_policies and retrying.

4. write safety:
**Decisions**: the write policy is already defined in the tool contracts: insert-only, with pending_approval set by the tool. two behavior rules apply on top of it:
- after filing, the agent tells the user the request is pending_approval. it never says "access granted".
- if get_employee returns more than one match, the agent asks which person and doesn't file.
**Why**: the DISAMBIG_RESOLVE and DISAMBIG_DANIEL eval cases, and the grader's check that the Webex chain doesn't silently grant access.

5. Inference settings:
**Decision**: temperature 0 for both the agent and judges. the model ID comes from BEDROCK_MODEL_ID.
**Why**: results that repeat from run to run, so eval scores can be compared between runs.

6. Loop limit:
**Decision**: at most 8 tool rounds. if the limit is reached, the agent stops and returns a message saying it couldn't finish, and the trajectory so far is kept for the eval.
**Why**: stops endless loops, but still scores what happened.

7. Transport and connection:
**Decision**: streamable HTTP. the server URL comes from the environment variable MCP_SERVER_URL, and the agent and eval exit with a clear message if the server isn't reachable.
**why**: never hard-code config values.

8. Configuration
**Decision**: settings are loaded with load_dotenv(find_dotenv()). at startup the program checks all the required variables, and if one is missing it stops and names it. Nothing has a default.
Required variables:
- AWS_ACCESS_KEY_ID
- AWS_SECRET_ACCESS_KEY
- AWS_REGION
- BEDROCK_MODEL_ID
- BEDROCK_EMBEDDING_MODEL_ID
- MCP_SERVER_URL (added by decision 7; not in the CLAUDE.md list, so it must be added to .env)
**Why**: the CLAUDE.md conventions: never hard-code or guess a value; stop and ask when one is missing.

9. LLM-call isolation:
**Decision**: each Bedrock call (Converse and Titan embed) lives in one small function.
**Why**: keeps the provider swappable, which matches the one-seam idea. (seam is a place in your code where you can alter behavior without editing the code in that place itself enhanced by dependency injection and polymorphism).

10. Tool result format:
**Decision**: tools return structured data: dicts and lists, serialized as JSON text in the MCP result. get_employee always returns a list, even with a single match.
**why**: a consistent shape is easy for the model to read. the judges also get clean "TOOL RESULTS" text for utilization and faithfulness.

11. REPL memory:
**Decision**: the REPL keeps conversation history between turns. A one-shot run and each eval case start with a fresh conversation.
**Why**: after "Which Daniel?", the user answers "Daniel Levi", and that only works if the agent remembers the earlier turns. Eval cases have to be independent of each other.

12. Policy name matching:
**Decision**: get_policy accepts the name with or without .md, case-insensitive (remote_work_policy.md, Remote_Work_Policy.md).
**Why**: it avoids pointless error-and-retry loops, and POLICY_REMOTE only checks that name contains "remote".

## Testing Decisions
<!--
**Purpose**:
1. what makes a good test in this project.
2. which modules get tests.
3. prior art: similar tests already in the codebase to copy the style from.
user stories say what must work. testing decisions say how each part is checked.
Three levels of testing in this project:
1. Unit - tests backends and seam, called directly as functions. does not call Bedrock and does not need running server.
2. Integration - a bare MCP client calling the real server. the server embeds the KB with Titan when it starts, and search_knowledge_base embeds the query, so integration tests need Bedrock credentials.
3. End-to-end - the eval harness over the 12 cases, then validate-lab. calls Bedrock and needs server running.

**Suggested decisions**
-->
1. What makes a good test:
**Decision**: test external behavior through each module's public interface (inputs -> outputs), not internal details. Unit tests are deterministic and make no Bedrock calls.
**Why**
- tests that depend on internals break on harmless refactors.
- Bedrock calls are slow, cost money, need credentials and aren't fully deterministic, so they belong only in the eval.

2. DB backend: unit tests:
Each test runs against a fresh database built from schema.sql + seed.sql, in memory or in a temporary file.
- get_employee("E010") -> Rachel Stein.
- get_employee("Daniel") -> both E002 and E017. get_employee("Rachel") -> E009 and E010. an unknown name -> empty list.
- check_software_subscription("Webex") -> 40 / 42, over_limit = true, remaining = -2. "webex" gives the same result. An unknown software -> error.
- create_access_request(E010, Webex, ...) -> status pending_approval. a new row exists. active_seats is still 42. No other table changed.
- Unknown employee or unknown system -> error, and no row inserted.
- access_level left out -> stored as "standard".
**why**: these are the exact facts the grader (checks 2b, 2c) and the eval cases (SEATS_WEBEX, DISAMBIG_RESOLVE, DISAMBIG_DANIEL) depend on, and they're cheap and fully deterministic.

3. Policy backend: unit tests:
- list_policies() -> 12 names.
- get_policy("remote_work_policy"), with or without .md, in any case -> the full text.
- an unknown name -> error.
**why**: behavior decision 12 (tolerant matching) and the error-result rule.

4. RAG backend: unit tests with a fake embedder:
- inject a fake embedding function, for example one that returns a fixed vector per keyword, so that no Titan call is needed.
- Chunking splits on ## headings and keeps the article title on each chunk. a long section is split with overlap.
- Search returns top_k results, each with source file, title, text and score, sorted by score.
- Each chunk's metadata stays aligned with its vector's position in the index.

**why**: the logic (chunking, index alignment, ranking) can be tested without paying for embeddings. It also forces the embedder to be passed in as a parameter.

5. the seam: unit tests:
- a sample MCP tool definition -> exactly {"toolSpec": {name, description, inputSchema: {"json": schema}}}.
- an MCP result with is_error -> a toolResult with status: "error". a success result -> status: "success".
**why**: the seam is a small pure function, so it's the easiest code to test and the easiest to break silently.

6. server over MCP: integration tests:
- a bare client calls list_tools -> 6 tools, each with a non-empty description and an input schema.
- a missing argument or a wrongly typed argument -> is_error, not an exception.
- get_employee("Daniel") over MCP -> both matches.
**why**: these are the grader's checks 2a-2c, run automatically before the grader runs them.
**Decision**: the integration tests start the server themselves. A test fixture launches the server as a subprocess on a free port, sets MCP_SERVER_URL to it, waits until it answers, runs the tests, and stops the server afterwards, even if a test fails. Because the server builds the KB index with Titan on startup, integration tests need a working .env with Bedrock credentials. Unit tests don't.
**Why**: all tests run with one command (pytest) and never depend on a server you forgot to start or one left over from an earlier run. A free port avoids clashing with a server you already have running for the agent.

7. end-to-end:
**Decision**: the eval harness is the end-to-end behavioral test. validate-lab is the final acceptance test. There are no separate end-to-end tests that call Bedrock.
**Why**: the eval already runs the real agent over the real server on the 12 designed cases. Duplicating it would only add cost.

8. tooling:
**Decision**: pytest, in the tests/ folder. Unit tests run with no .env and no server.
**why**: a standard tool that runs fast, and the tests work on any machine. pytest isn't in requirements.txt, so it needs adding.

9. prior art:
**Decision**: the repo has no existing tests to copy. The closest model is eval/checks.py: deterministic asserts on recorded behavior, with no LLM call. The unit tests follow the same approach.

## Out of scope
- Actually granting access or changing seat counts. 
- Authentication or authorization of the people asking questions.
- Metadata or subject filtering in the KB search.
- Any model provider other than Bedrock, beyond keeping the seam swappable.
- Persisting filed access requests across server restarts.
- A web UI. The interface is the CLI and REPL only.
- Changing the provided scorers or the eval case file.
- Tools over other tables in the schema (tickets, assets, contracts, onboarding tasks).

## Further Notes
- The MCP Python SDK v2 API (MCPServer, the client class, result field names) must be checked against the installed package (mcp 2.3.0) before coding. v2 removed fastmcp and renamed fields to snake_case.
- validate-lab expects a reference build under ../code/, which isn't in this repo, so only its structural and behavioral checks can run locally. Its semantic comparison against the reference is skipped.
- validate-lab awards bonus points above 100 for: a small, clean seam; cleanly separated backends; richer tool descriptions; an eval that separates process from outcome and drills into the worst case. This design aims at all four.
- The full reasoning behind each decision is in PRD_DECISIONS.md.
- Next step: turn this PRD into PROMPT.md for the coding agent, and rename CLAUDE.md-example to CLAUDE.md so the agent reads the build conventions.