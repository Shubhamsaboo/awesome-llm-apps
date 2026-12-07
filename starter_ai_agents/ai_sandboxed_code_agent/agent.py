"""AI Sandboxed Code Agent.

Ask a question; the model writes Python to answer it, the code runs in a
disposable kosa8 microVM sandbox, and errors are fed back for a bounded
number of retries. Nothing the model writes runs on your machine.

    uv run agent.py "What is the 40th Fibonacci number, and is it prime?"
"""
import os
import re
import sys

from sandbox import Sandbox

SYSTEM = (
    "You answer questions by writing one self-contained Python 3 script. "
    "Use only the standard library. Print the final answer on the last line. "
    "Reply with the code in a single ```python block and nothing else."
)
FENCE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.S)


def extract_code(text):
    """Return the first fenced code block, or the whole reply if it has none."""
    m = FENCE.search(text or "")
    return (m.group(1) if m else (text or "")).strip()


def feedback(exit_code, stdout, stderr):
    """The message sent back to the model after a failed run."""
    return ("Your script exited with code %s.\nstdout:\n%s\nstderr:\n%s\nFix the script and reply with the full corrected code."
            % (exit_code, stdout[-2000:], stderr[-2000:]))


def solve(question, llm, sandbox, max_attempts=3, log=print):
    """Ask -> write code -> run in sandbox -> retry on error. Returns (answer, code) or raises."""
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
    for attempt in range(1, max_attempts + 1):
        reply = llm(messages)
        code = extract_code(reply)
        log("--- attempt %d: running %d lines in sandbox %s" % (attempt, code.count("\n") + 1, sandbox.id))
        exit_code, stdout, stderr = sandbox.run_python(code)
        if exit_code == 0 and stdout.strip():
            return stdout.strip().splitlines()[-1], code
        messages += [{"role": "assistant", "content": reply}, {"role": "user", "content": feedback(exit_code, stdout, stderr)}]
    raise RuntimeError("no working script after %d attempts" % max_attempts)


def openai_llm(model=None):
    from openai import OpenAI
    client, model = OpenAI(), model or os.environ.get("OPENAI_MODEL", "gpt-5.5")

    def call(messages):
        r = client.chat.completions.create(model=model, messages=messages)
        return r.choices[0].message.content
    return call


def main(argv):
    question = " ".join(argv[1:]) or input("Question: ")
    max_attempts = int(os.environ.get("MAX_ATTEMPTS", "3"))
    with Sandbox() as sbx:
        answer, code = solve(question, openai_llm(), sbx, max_attempts)
    print("\nCode that ran:\n" + code + "\n\nAnswer: " + answer)


if __name__ == "__main__":
    main(sys.argv)
