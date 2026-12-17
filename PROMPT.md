<!-- ──────────────────────────────────────────────────────────────────────────
  HOW TO USE THIS FILE  (for you, the student — NOT part of the prompt)

  Everything inside these <!-- ... --> comments is for you. Your editor greys
  them out, so what's left in plain text is the prompt itself.

  The plain text below is a STUB, not a spec. It names WHAT to build; the HOW —
  which tools you expose and over which backends, how the server describes them,
  how the agent learns and calls them at runtime, how you bridge MCP to Bedrock,
  and what your eval records and scores — is the exercise, and so are the
  TRADE-OFFS behind each choice. Don't hand this to your agent as-is: fold in your
  own decisions first, and say WHY (what each buys and what it costs). A blank
  where a decision should be is a wrong answer.

  Setup:
  - Rename CLAUDE.md-example -> CLAUDE.md so your agent reads the conventions.
  - Only the eval SCORING is provided — eval/checks.py (deterministic trajectory
    checks) and eval/judges.py (the LLM judges) — plus data/. Everything else is
    yours: the server, the agent, and the eval HARNESS that drives them.
  - Explore data/ first — it's what the tools operate on, and it decides how many
    tools you need and of what shape.
  - When it runs: start your server in one terminal, point your agent at it in
    another, then run your eval harness, then invoke validate-lab to score it
    against the reference.

  ▢ YOU DECIDE  (the substance — deliberately absent from the plain prompt)
  - Which tools to expose, over which backends in data/, and what each tool's
    DESCRIPTION says — the agent chooses tools from those words alone, so they're
    part of the interface, not documentation.
  - How a client learns the tools at runtime, and how a tool call travels to the
    server and its result back. (This is what makes MCP a protocol, not a library
    you import — your agent should hard-code nothing about the tools' logic.)
  - The ONE seam that adapts the discovered tools to your model's tool-calling
    API — and why keeping it to one place is the point.
  - Any tool that changes state: does it act directly, or propose and defer? What
    that trade-off costs and buys.
  - How a tool error should surface to the model so it can recover.
  - Your eval harness: what to record while the agent runs (beyond the final
    answer) so checks.py and judges.py can score it, and which cases in
    data/eval_tool_use.jsonl exercise which failure.
─────────────────────────────────────────────────────────────────────────── -->

# Build: an MCP tool server, an agent that uses it, and a tool-use eval

Build an **MCP server** that exposes NovaOps capabilities as tools over the data in
`data/`, an **agent** that discovers those tools at runtime and calls them to answer
employee questions, and an **eval** that measures how well the agent uses them.

Build on the two provided files — don't rewrite them:

- `eval/checks.py` — deterministic trajectory checks (the process metrics).
- `eval/judges.py` — the LLM judges (the outcome metrics). Score your agent's runs with these.

<!-- Deliverables — names and file split are yours; make all three runnable:
  - a SERVER you start in one terminal,
  - an AGENT you run in another (one-shot question and/or a REPL),
  - an eval HARNESS that runs the agent over data/eval_tool_use.jsonl and scores it
    with the provided eval/checks.py + eval/judges.py.
  Arrange them so `python <server>`, `python <agent> "..."`, and `python <eval>`
  all run, and validate-lab can find them — it will ask for your build folder. -->
