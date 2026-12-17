"""Six-seat coding team: each seat reads the previous seats' output."""
import os
SEATS = [
    ("Planner", "Split the job into small ordered steps. No code yet."),
    ("Builder", "Write the code for the plan. Complete and runnable."),
    ("Speed", "Find slow parts and simplify. Keep behavior identical."),
    ("Fact-check", "Check claims, APIs and assumptions. Flag anything wrong."),
    ("Writer", "Write plain-language docs: what it does, how to run it."),
    ("Reviewer", "Final review. Approve or list exact fixes. Be strict."),
]
MAX_SEATS = len(SEATS)

def run_team(task, client):
    outputs = []
    for name, job in SEATS[:MAX_SEATS]:
        prior = "\n\n".join(f"## {n}\n{o}" for n, o in outputs)
        user = f"Job: {task}\n\nPrevious seats:\n{prior or '(none)'}"
        model = os.environ.get(f"MERIDIAN_MODEL_{name.upper().replace('-', '_')}")
        outputs.append((name, client.complete(f"{name}: {job}", user, model=model)))
    return outputs
