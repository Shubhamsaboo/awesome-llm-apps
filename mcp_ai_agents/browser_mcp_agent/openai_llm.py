"""OpenAI LLM wiring for the browser agent.

mcp-agent only treats ``o1``/``o3``/``o4``/``gpt-5`` model ids as reasoning models.
GPT-6 ids fall through to its legacy Chat Completions request, which sends the
deprecated ``max_tokens`` and no ``reasoning_effort``. GPT-6 Luna reasons at
``medium`` by default and only accepts tool calls on Chat Completions with
``reasoning_effort="none"``, so every Playwright tool request would be rejected.
"""

from mcp_agent.workflows.llm.augmented_llm_openai import OpenAIAugmentedLLM

GPT6_PREFIX = "gpt-6"


def is_gpt6_model(model) -> bool:
    return isinstance(model, str) and model.strip().lower().startswith(GPT6_PREFIX)


class BrowserOpenAIAugmentedLLM(OpenAIAugmentedLLM):
    """OpenAIAugmentedLLM that sends reasoning-model requests for GPT-6 ids.

    GPT-6 requests then carry ``max_completion_tokens`` and the
    ``openai.reasoning_effort`` from mcp_agent.config.yaml, which ships as
    ``none`` for GPT-6 Luna. Non-GPT-6 models, including local Ollama models,
    are sent exactly as before.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        is_known_reasoning_model = self._reasoning
        self._reasoning = lambda model: bool(
            is_known_reasoning_model(model) or is_gpt6_model(model)
        )
