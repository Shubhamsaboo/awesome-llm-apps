"""Run the research-to-planning handoff independently of the Streamlit UI."""

import os

from agno.run.base import RunStatus

DEFAULT_OPENAI_MODEL = "gpt-6-luna"


def get_openai_model_id() -> str:
    return os.getenv("OPENAI_MODEL", "").strip() or DEFAULT_OPENAI_MODEL


def generate_financial_plan(researcher, planner, financial_goals, current_situation):
    if not financial_goals.strip() or not current_situation.strip():
        raise ValueError("Enter both your financial goals and current situation.")

    context = (
        f"Financial goals: {financial_goals}\n"
        f"Current situation: {current_situation}"
    )
    research = researcher.run(context, stream=False)
    if research.status == RunStatus.error:
        raise RuntimeError("Research failed. Please try again.")
    if not isinstance(research.content, str) or not research.content.strip():
        raise RuntimeError("Research returned no usable results. Please try again.")

    plan = planner.run(
        f"{context}\n\nResearch results:\n{research.content}", stream=False
    )
    if plan.status == RunStatus.error:
        raise RuntimeError("Planning failed. Please try again.")
    return plan


def research_goal(goals, situation, openai_key, search_key):
    from agno.agent import Agent
    from agno.models.openai import OpenAIResponses
    from agno.tools.serpapi import SerpApiTools

    model_id = get_openai_model_id()
    researcher = Agent(
        model=OpenAIResponses(id=model_id, api_key=openai_key),
        tools=[SerpApiTools(api_key=search_key)],
        instructions=[
            "Search for public information relevant to the goal. Use generic queries only.",
            "Never include personal details or amounts in searches. Return sources and links.",
        ],
    )
    planner = Agent(
        model=OpenAIResponses(id=model_id, api_key=openai_key),
        instructions=["Draft a budget and savings plan. Cite the supplied research and list assumptions."],
    )
    return generate_financial_plan(researcher, planner, goals, situation)
