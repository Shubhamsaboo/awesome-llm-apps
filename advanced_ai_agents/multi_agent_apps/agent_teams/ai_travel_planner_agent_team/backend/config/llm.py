import os

from agno.models.google import Gemini
from agno.models.openai import OpenAIChat
from agno.models.openrouter import OpenRouter

# Gemini and OpenAI models via OpenRouter (override with env vars)
MODEL_ID = os.getenv("GEMINI_MODEL", "google/gemini-helium")
OPENAI_MODEL_ID = os.getenv("OPENAI_MODEL", "").strip() or "openai/gpt-6-luna"

# model = Gemini(id="gemini-helium", temperature=0.1)
# model2 = OpenAIChat(id="gpt-6-luna", temperature=0.1)

model = OpenRouter(id=MODEL_ID, temperature=0.3, max_tokens=8096)
model2 = OpenRouter(id=OPENAI_MODEL_ID, temperature=0.1)
model_zero = OpenRouter(id=MODEL_ID, temperature=0.1, max_tokens=8096)
