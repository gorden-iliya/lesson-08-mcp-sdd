"""REPL memory with a fake agent: no server, no Bedrock."""
import asyncio
import io

import agent


def fake_agent():
    seen_histories = []

    async def answer(question, history):
        seen_histories.append(list(history))
        messages = history + [{"role": "user", "content": [{"text": question}]},
                              {"role": "assistant", "content": [{"text": f"answer to {question}"}]}]
        return agent.AgentResult(answer=f"answer to {question}", messages=messages)

    answer.seen = seen_histories
    return answer


def scripted_input(*lines):
    it = iter(lines)

    def read(_prompt):
        try:
            return next(it)
        except StopIteration:
            raise EOFError
    return read


def run(answer, *lines):
    out = io.StringIO()
    asyncio.run(agent.repl(answer, scripted_input(*lines), out))
    return out.getvalue()


def test_follow_up_turn_sees_the_earlier_conversation():
    answer = fake_agent()
    output = run(answer, "File a Slack request for Daniel.", "Daniel Levi", "exit")
    assert answer.seen[0] == []
    assert [m["content"][0]["text"] for m in answer.seen[1]] == ["File a Slack request for Daniel.", "answer to File a Slack request for Daniel."]
    assert "answer to Daniel Levi" in output


def test_blank_lines_are_skipped_and_ctrl_d_exits():
    answer = fake_agent()
    run(answer, "", "   ", "hello")
    assert len(answer.seen) == 1


def test_exit_words_end_the_session():
    answer = fake_agent()
    run(answer, "QUIT", "never asked")
    assert answer.seen == []
