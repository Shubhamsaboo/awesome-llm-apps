"""Run the research-to-planning handoff independently of the Streamlit UI."""


def generate_financial_plan(researcher, planner, financial_goals, current_situation):
    if not financial_goals.strip() or not current_situation.strip():
        raise ValueError("Enter both your financial goals and current situation.")

    context = (
        f"Financial goals: {financial_goals}\n"
        f"Current situation: {current_situation}"
    )
    research = researcher.run(context, stream=False)
    if not isinstance(research.content, str) or not research.content.strip():
        raise RuntimeError("Research returned no usable results. Please try again.")

    return planner.run(
        f"{context}\n\nResearch results:\n{research.content}", stream=False
    )
