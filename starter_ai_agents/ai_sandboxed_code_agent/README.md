# 🧪 AI Sandboxed Code Agent

Ask a question in plain English. The agent writes a Python script to answer it, runs the script in a
disposable [kosa8](https://kosa8.com) microVM sandbox, reads the output, and fixes its own errors for up to three
attempts. **Nothing the model writes runs on your machine.**

### Why a sandbox?

Running LLM-written code with `exec()` or `subprocess` on your laptop gives the model your files, your
environment variables and your network. Here every script runs in a fresh microVM with its own kernel and disk.
The sandbox is deleted when the agent finishes, and `ttl_s` with `on_timeout: "delete"` removes it anyway if the agent crashes.

### Features

- Write → run → read errors → fix loop, bounded by `MAX_ATTEMPTS`
- Per-command timeout (60 s); a script that runs too long counts as a failed attempt
- The kosa8 client is stdlib only (`sandbox.py`, ~70 lines), easy to swap for another sandbox provider
- Offline unit tests with the model and the sandbox API mocked

### How to get started

1. Clone the repository and enter the folder:

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/starter_ai_agents/ai_sandboxed_code_agent
```

2. Get the keys and set them:
   - OpenAI API key: https://platform.openai.com/api-keys
   - kosa8 API key: sign up at https://app.kosa8.com (the free Starter plan includes some cloud usage), then **Keys**

```bash
cp .env.example .env   # fill in the two keys
set -a; source .env; set +a
```

3. Run it:

```bash
uv run agent.py "What is the 40th Fibonacci number, and is it prime?"
```

4. Run the tests (no keys needed):

```bash
python3 -m unittest discover -s tests
```

### How it works

1. `Sandbox()` creates a kosa8 sandbox from the `python` template (`POST /v1/sandboxes`).
2. The model replies with one Python script. `agent.py` pulls the code out of the reply.
3. `run_python` runs it with `python3 -c` inside the sandbox (`POST /v1/sandboxes/{id}/exec`) and returns
   the exit code, stdout and stderr.
4. On a non-zero exit, the error output goes back to the model, which sends a corrected script.
5. The last line printed is the answer. The sandbox is deleted on exit.

Set `OPENAI_MODEL` to use another model.
