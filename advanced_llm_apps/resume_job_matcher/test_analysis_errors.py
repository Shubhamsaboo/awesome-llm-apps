import io
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests
import streamlit
from streamlit.testing.v1 import AppTest


def uploaded(text):
    file = io.BytesIO(text.encode())
    file.type = "text/plain"
    return file


def run_analysis(response=None, error=None, previous=None):
    app = AppTest.from_file(str(Path(__file__).with_name("app.py")))
    if previous is not None:
        app.session_state["resume_match"] = previous
    with patch.object(streamlit, "file_uploader", side_effect=lambda *a, **k: uploaded("fixture")), \
            patch.object(requests, "post", return_value=response, side_effect=error) as post:
        app.run()
        app.button[0].click().run()
    assert not app.exception
    return app, post


@pytest.mark.parametrize("body", [{"error": "model not found"}, {}, {"response": "  "},
                                  {"response": None}, {"response": ["not text"]}, []])
def test_invalid_response_does_not_publish_a_downloadable_analysis(body):
    response = Mock()
    response.json.return_value = body
    app, _ = run_analysis(response)
    assert app.error
    assert "resume_match" not in app.session_state


def test_http_error_keeps_the_last_successful_analysis():
    response = Mock()
    response.raise_for_status.side_effect = requests.HTTPError("503 Service Unavailable")
    response.json.return_value = {"response": "error-page text"}
    app, _ = run_analysis(response, previous="previous result")
    assert "503" in app.error[0].value
    assert app.session_state["resume_match"] == "previous result"
    response.json.assert_not_called()


def test_success_uses_a_bounded_request_and_keeps_report_text():
    response = Mock()
    response.json.return_value = {"response": "## Fit analysis\nUseful result"}
    app, post = run_analysis(response)
    assert not app.error
    assert app.session_state["resume_match"] == "## Fit analysis\nUseful result"
    connect, read = post.call_args.kwargs["timeout"]
    assert (connect, read) == (10, 600)
    response.raise_for_status.assert_called_once()


def test_transport_timeout_is_reported_without_replacing_a_report():
    app, _ = run_analysis(error=requests.Timeout("timed out"), previous="previous result")
    assert "timed out" in app.error[0].value
    assert app.session_state["resume_match"] == "previous result"
