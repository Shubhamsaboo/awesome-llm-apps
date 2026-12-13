# Stateful local Llama chat

This Streamlit example sends the active conversation to the OpenAI-compatible
LM Studio server at `http://localhost:1234/v1`.

## Run

Start LM Studio's local server and load the model named in
`local_llama3_chat.py`, then run from this folder:

```bash
pip install -r requirements.txt
streamlit run local_llama3_chat.py
```

Each request contains one leading system instruction followed by the completed
user/assistant turns and the current question. Completed turns appear in the
chat history. A failed completion leaves the previous conversation available,
so resubmitting the question does not duplicate an unanswered user turn.

## Offline regression tests

```bash
python test_conversation_history.py
```

The tests execute the complete app script across Streamlit reruns with UI and
completion boundaries replaced by fixtures. They cover multi-turn request
contents, server failure and retry, display-only reruns, and existing sessions
containing the earlier repeated instructions. They do not start a model server.
