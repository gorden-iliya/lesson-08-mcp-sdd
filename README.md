# Lesson 8 — MCP · Spec-Driven Build (SDD)

The build-it-yourself half of Lesson 8. You've studied the worked lab in
[`../code/`](../code/) — the pure server + discovery client (Ex1), the Bedrock agent
over it (Ex2), and the multi-tool server with an eval (Ex3). Now **rebuild Ex3 from a
spec**: one MCP server fronting three backends, an agent that discovers and calls its
tools over the protocol, and an eval that scores the agent's tool use — driving a coding
agent with `PROMPT.md`, then scoring yourself with the `validate-lab` skill.

## How it works

You build in a **fresh clone of the build slate** so your agent starts from a focused
slate. Only the **eval scoring** is provided — `eval/checks.py` (deterministic trajectory
checks) and `eval/judges.py` (the LLM judges) — everything else is yours: the server and
its tools, the agent loop, the MCP→Bedrock seam, and the eval harness that wires your
agent to those two scorers. No answer key, no rubric to game. You clone **just** the
standalone `lesson-08-mcp-2.0-sdd` repo (§1) — the reference answer lives in a *different*
repo, so it isn't even downloaded. This `SDD/` folder (in the reference repo) holds the
**task** (`PROMPT.md`) and the **validator** (`validate-lab/`).

## 1. Get a clean build workspace

Clone **just the build slate** into a fresh folder — also sent via WhatsApp / Google
Drive:

```bash

cd lesson-08-mcp-2.0-sdd
# create a working .env here before the next line
source setup.sh                  # venv + deps + Bedrock smoke test
mv CLAUDE.md-example CLAUDE.md   # activate the build conventions your agent reads
```

> The slate ships only the eval scorers (`eval/checks.py` + `eval/judges.py`) + `data/`
> + conventions — **not** the server, the agent, the seam, the eval harness, the answer,
> or the rubric, and no `.env.example`. **Bring your own `.env`** (the same one you used
> for the rest of this lesson). It needs `AWS_ACCESS_KEY_ID` + `AWS_SECRET_ACCESS_KEY`,
> `AWS_REGION` (e.g. `us-east-1`), `BEDROCK_MODEL_ID` (`us.amazon.nova-2-lite-v1:0`), and
> `BEDROCK_EMBEDDING_MODEL_ID` (`amazon.titan-embed-text-v2:0`).
>
> **On Windows?** Run these from Git Bash (easiest via VS Code's integrated terminal).

## 2. Build, then run, then measure

Hand your agent the task — **`PROMPT.md` in this `SDD/` folder** (open it and paste it,
or point your agent at it). It's a *partial* spec; the load-bearing decisions are yours
(the `▢ YOU DECIDE` block — the tool set and their descriptions, the runtime discovery,
the MCP→Bedrock seam, and the propose-don't-act write are the big ones).

Your build produces its own server, agent, and eval harness — names are whatever your
agent chose. Run them in two terminals (the agent and eval talk to the server over MCP,
so leave it running); the reference uses:

```bash
# Terminal 1 — the MCP server (builds the KB index on boot, ~a second)
python server.py

# Terminal 2 — the agent, then the eval
python agent.py "How can I work from home securely?"   # one-shot
python agent.py                                          # interactive REPL
python eval.py 3                                         # quick 3-case smoke test
python eval.py                                           # full set (a few minutes)
```

## 3. Validate

Back here in this lesson's `SDD/` folder, invoke the **validate-lab** skill. It asks for
the path to your build folder, then scores your build against the reference (the
three-backend server, the discovery + tool-use loop, the MCP→Bedrock seam, and the eval
harness) out of 100 — naming what's missing, weaker, or better per check, with a cheat
prompt if you're out of time.
