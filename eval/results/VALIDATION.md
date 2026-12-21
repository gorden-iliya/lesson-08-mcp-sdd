# validate-lab self-check (issue #11)

Run by following `validate-lab/SKILL.md` against this build. The reference build
(`../code/`) is not in this repo, so the semantic comparison against the reference
answer was skipped; everything else ran against a live server with real Bedrock.

## Check 1: structural (50)

| Item | Pts | Result |
|---|---|---|
| One MCP server over three backends, schemas from the function | 14 | ✅ `server.py` (`MCPServer`), `backends/policies.py`, `backends/rag.py` (Titan + FAISS), `backends/db.py` (SQLite); name, docstring and signature define each tool |
| Runtime discovery, nothing hard-coded | 12 | ✅ `agent.py` / `client.py` import nothing from `server` or `backends`; tools come from `list_tools` |
| Tool-use loop over MCP | 10 | ✅ Converse loop, every call via `call_tool`, errors returned as `toolResult` with `status: error` |
| One MCP→Bedrock seam | 8 | ✅ `toolSpec` appears only in `client.py` (`mcp_tools_to_bedrock`, `mcp_result_to_bedrock`) |
| Write that proposes, not acts | 6 | ✅ `create_access_request` inserts `pending_approval`, never changes seats; plus a client-side confirmation gate |
| Eval harness wired to the provided scorers | 10 | ✅ `eval/eval.py` records trajectory + tool results, scores with `checks.py` and `judges.py`, prints process and outcome separately |

## Check 2: deterministic (30), bare MCP client

| Check | Result |
|---|---|
| 2a discovery | ✅ 6 tools across 3 backends, each with a description and an object input schema |
| 2b DB reads | ✅ E010 → Rachel Stein; "Daniel" → E002 + E017; "Rachel" → E009 + E010 |
| 2c errors and write | ✅ missing arg, wrong type and unknown policy all `is_error`; the write returns `pending_approval` |

## Check 3: semantic (20), live agent

| Question | Tools called | Result |
|---|---|---|
| How do I recover my password? | `search_knowledge_base` | ✅ KB |
| What is Rachel Green's role? | `get_employee` | ✅ DB |
| What is the policy on expensing equipment? | `list_policies` → `get_policy(expense_policy)` | ✅ policies |
| I'm E010 and Webex says I'm not licensed, can you help? | `search_knowledge_base`, `check_software_subscription`, `get_employee` | ⚠️ multi-tool, no silent grant, but **no pending request**: by decision, the agent files only on an explicit request and offers to file instead |
| Answer equivalence vs reference | — | skipped: `../code/` not available |

## Expected bonus items (above 100)

- Small, pure seam (two functions, unit-tested).
- Backends separated from tool declarations: a fourth tool is one function in `server.py` plus a backend call, with no client change.
- Routing descriptions on every tool and argument (including `top_k=8` guidance for vague problems).
- Eval separates process from outcome, shows N/A instead of 0, and drills into the worst case with its trajectory.
- Credential-free MCP-level tests (in-process server with a fake embedder) and an enforced write gate.

## Known deduction

The E010 chain stops before filing. That is the student's security decision (see `TUNING.md`, decision 2), not a defect.
