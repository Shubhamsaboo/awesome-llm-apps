import os
from agno.models.google import Gemini
from agno.models.openai import OpenAIChat
from agno.models.openrouter import OpenRouter

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "google/gemini-3.6-flash")

# model = Gemini(id="gemini-3.6-flash", temperature=0.1)
# model2 = OpenAIChat(id="gpt-4o", temperature=0.1)

model = OpenRouter(id=GEMINI_MODEL, temperature=0.3, max_tokens=8096)
model2 = OpenRouter(id="openai/gpt-4o", temperature=0.1)
model_zero = OpenRouter(
    id=GEMINI_MODEL, temperature=0.1, max_tokens=8096
)
