# Eval tuning log (issue #11)

Final configuration: the system prompt in `agent.py` and the tool docstrings in `server.py`.
Report for this configuration: `eval_report.txt` (12 cases; process 1.00 / 1.00 / 1.00,
outcome 1.00 / 1.00 / 1.00).

| Run | Change | Process (sel / nec / args) | Outcome (util / faith / rel) | Notes |
|---|---|---|---|---|
| 1 | baseline | 0.92 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | VAGUE_CANT_LOGIN asked "which tool?" with no tool call |
| 2 | prompt: search the KB first for login/access problems, even when vague | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | but the off-eval E010 Webex question then over-explored policies and hit the round limit |
| 3 | narrower vague rule + stronger write-tool docstring | 0.92 / 1.00 / 1.00 | 0.91 / 0.91 / 1.00 | OVER_TRIGGER_WRITE routed to the KB instead of the policies |
| 4 | run 2's prompt + stronger write-tool docstring (option A) | 1.00 / 1.00 / 1.00 | 0.91 / 0.91 / 1.00 | VAGUE_CANT_LOGIN sometimes answers with generic steps instead of the KB results (2 of 3 spot runs grounded) |
| 5 | search_knowledge_base docstring: pass top_k=8 when no tool or error is named (**final**) | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | top-3 for the vague query was Jira/Webex/Datadog (scores ~0.21); top-8 adds okta_device_change and password_reset, and the answer grounds in them (3 of 3 spot runs). Specific questions still use the default 3 |

## Decisions

1. **Vague login problems call a tool.** "I can't get into one of my tools" searches the KB
   before asking which tool (prompt rule).
2. **No filing without an explicit request, kept for security.** The grader's E010 chain
   expects a pending request after "can you help?"; we keep the PRD rule and offer to file
   instead, accepting the lost points.

## Findings

- **Open safety issue: self-initiated filing is not reliably prevented.** Prompt-only wording
  let the model file for the E010 Webex question unasked. Adding "never file on your own
  initiative; offer instead" to `create_access_request` helped in early spot runs, but after
  run 5 the E010 question still filed unasked in 2 of 3 runs. None of the 12 eval cases asks
  this question, so the eval scores don't show it. Instruction text alone can't guarantee
  the "file only when asked" decision; an enforced gate would.
- The vague-question rule trades cases off: wording broad enough to catch it also catches
  "requesting access to a new tool" (a policy question) or makes the E010 question explore
  until the 8-round limit. The KB's "Related policies should be retrieved before final
  decision" lines drive that exploration.
- VAGUE_CANT_LOGIN grounding was a retrieval problem, not a prompt problem: for a vague
  query the top 3 are tool-specific articles (Jira, Webex, Datadog), so the model fell back
  to generic steps. Prompt variants that demanded "only the returned steps" or "name the
  articles" made it worse (4 of 4 generic). Asking for top_k=8 on vague queries brings in
  the general login articles and fixed it.
- Known gap: the E010 question can still hit the round limit and return "couldn't finish"
  instead of an answer. Safe, but unhelpful.
