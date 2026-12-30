import os

from agents import Agent, Runner, RunConfig, ModelSettings
from openai.types.shared import Reasoning

OPENAI_MODEL = os.getenv("OPENAI_MODEL", "").strip() or "gpt-6-luna"


def supports_sampling_settings(model: str) -> bool:
    """Return True when `temperature` and `top_p` can be sent to the model.

    GPT-6 and GPT-5.6 models reason by default and reject sampling settings while
    reasoning is enabled. GPT-6 Luna can turn reasoning off (effort "none");
    the Sol models cannot, so they never accept sampling settings.
    """
    return model.strip().lower().startswith("gpt-6-luna")


def build_model_settings(model: str, temperature: float, top_p: float) -> ModelSettings:
    """Build model settings that the selected model accepts."""
    if supports_sampling_settings(model):
        return ModelSettings(
            reasoning=Reasoning(effort="none"),
            temperature=temperature,
            top_p=top_p,
        )
    return ModelSettings()

# Create an agent for demonstrating run configuration
root_agent = Agent(
    name="Configuration Demo Agent",
    instructions="You are a helpful assistant that demonstrates run configuration options."
)

# Example 1: Basic run configuration with model settings
async def model_config_example():
    """Demonstrates run configuration with model overrides and settings"""
    
    run_config = RunConfig(
        model=OPENAI_MODEL,  # Override agent's default model
        # Sampling settings require reasoning to be off; see build_model_settings.
        model_settings=build_model_settings(OPENAI_MODEL, temperature=0.1, top_p=0.9),
        workflow_name="demo_workflow",  # For tracing
        trace_metadata={"experiment": "config_demo"}
    )

    result = await Runner.run(
        root_agent,
        "Explain the weather in exactly 3 sentences.",
        run_config=run_config,
        max_turns=5,  # max_turns is a Runner.run() argument, not a RunConfig field
    )
    
    return result.final_output

# Example 2: Run configuration with tracing settings
async def tracing_config_example():
    """Demonstrates run configuration with tracing options"""
    
    run_config = RunConfig(
        tracing_disabled=False,  # Enable tracing
        trace_include_sensitive_data=False,  # Exclude sensitive data
        workflow_name="production_workflow",
        group_id="user_session_456",  # Link multiple runs
        trace_metadata={
            "user_id": "user_123",
            "feature": "chat_assistance"
        }
    )
    
    result = await Runner.run(
        root_agent,
        "What are the benefits of structured logging?",
        run_config=run_config
    )
    
    return result.final_output
