"""Validate a completed resume analysis before downstream actions."""

import json


def parse_analysis_result(response) -> tuple[bool, str]:
    assistant_message = response.content
    if not isinstance(assistant_message, str) or not assistant_message.strip():
        raise ValueError("No text analysis found in response.")

    result = json.loads(assistant_message.strip())
    if not isinstance(result, dict) or not all(k in result for k in ["selected", "feedback"]):
        raise ValueError("Invalid response format")
    if type(result["selected"]) is not bool:
        raise ValueError("Selection decision must be a JSON boolean")
    if not isinstance(result["feedback"], str) or not result["feedback"].strip():
        raise ValueError("Analysis feedback must be non-empty text")

    return result["selected"], result["feedback"]
