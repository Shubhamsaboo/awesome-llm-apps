# ADK imports
import os
from google.adk.tools import ToolContext, FunctionTool
from typing import List, Dict

# Local imports
from state import Metric


def _metric_state(metrics):
    """Validate the complete replacement before publishing JSON-compatible state."""
    values = [Metric.model_validate(metric).model_dump(mode="json") for metric in metrics]
    ids = [metric["id"] for metric in values]
    if len(set(ids)) != len(ids):
        raise ValueError("Metric IDs must be unique; use update_pinned_metrics to replace a metric")
    return values

def add_pinned_metrics(tool_context: ToolContext, new_pinned_metrics: List[Metric]) -> Dict[str, str]:
    """
    Add a list of new metrics to the dashboard.

    Make sure the metrics all have a unique id.
    """
    try:
        current_metrics = tool_context.state.get("pinnedMetrics", [])
        tool_context.state["pinnedMetrics"] = _metric_state(current_metrics + new_pinned_metrics)
        return {"status": "success", "message": "Pinned metrics set successfully"}

    except Exception as e:
        return {"status": "error", "message": f"Error updating pinned metrics: {str(e)}"}

def update_pinned_metrics(tool_context: ToolContext, updated_pinned_metrics: List[Metric]) -> Dict[str, str]:
    """
    Update a list of new metrics to the dashboard. Use for updates and removals. You must include the previously
    pinned metrics in the list, the end result of this will be the complete list of pinned metrics.
    """
    try:
        tool_context.state["pinnedMetrics"] = _metric_state(updated_pinned_metrics)
        return {"status": "success", "message": "Pinned metrics set successfully"}
    except Exception as e:
        return {"status": "error", "message": f"Error updating pinned metrics: {str(e)}"}

tools = [
    # UI owns charts. Agent can provide pinned metrics and do searches.
    FunctionTool(func=add_pinned_metrics),
    FunctionTool(func=update_pinned_metrics),
]
