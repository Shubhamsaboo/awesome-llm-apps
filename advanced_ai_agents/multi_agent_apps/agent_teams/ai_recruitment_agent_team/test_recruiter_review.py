"""Exercise the recruiter UI without external model, email or Zoom calls."""

import io
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from agno.models.message import Message
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from streamlit.testing.v1 import AppTest


def resume(file_id):
    upload = io.BytesIO(b"resume")
    upload.file_id = file_id
    upload.name = "resume.pdf"
    return upload


def button(app, label):
    return next(b for b in app.button if b.label == label)


def has_button(app, label):
    return any(b.label == label for b in app.button)


@pytest.fixture
def recruiter():
    app = AppTest.from_file(
        str(Path(__file__).with_name("ai_recruitment_agent_team.py")),
        default_timeout=30,
    )
    for key in (
        "openai_api_key",
        "zoom_account_id",
        "zoom_client_id",
        "zoom_client_secret",
        "email_passkey",
        "company_name",
    ):
        app.session_state[key] = "fixture"
    app.session_state["email_sender"] = "sender@example.invalid"
    app.session_state["candidate_email"] = "candidate@example.invalid"
    with patch("streamlit.file_uploader", return_value=resume("one")) as upload, patch(
        "streamlit_pdf_viewer.pdf_viewer"
    ), patch("pypdf.PdfReader") as pdf, patch("agno.agent.Agent.run") as run, patch(
        "smtplib.SMTP_SSL"
    ) as smtp:
        pdf.return_value.pages = [Mock(extract_text=lambda: "Resume text")]
        run.return_value = SimpleNamespace(
            content='{"selected":false,"feedback":"internal notes"}'
        )
        app.run()
        assert not app.exception
        yield app, run, smtp.return_value.__enter__.return_value.send_message, upload
        assert not app.exception


@pytest.mark.parametrize(
    "output",
    [
        "not JSON",
        None,
        '{"selected":"false","feedback":"bad"}',
        '{"selected":false}',
        TimeoutError("provider offline"),
    ],
)
def test_failed_analysis_never_becomes_a_decision(recruiter, output):
    app, run, send, _ = recruiter
    if isinstance(output, Exception):
        run.side_effect = output
    else:
        run.return_value.content = output
    button(app, "Analyze Resume").click().run()
    assert app.error and "No decision" in app.error[0].value
    assert "review" not in app.session_state
    assert not app.text_area
    assert has_button(app, "Analyze Resume")
    run.assert_called_once()
    send.assert_not_called()


def choose(app, decision="Decline"):
    button(app, "Analyze Resume").click().run()
    radio = next(r for r in app.radio if r.label == "Your decision")
    assert radio.value is None
    radio.set_value(decision).run()


def test_rejection_sends_only_reviewed_message_once(recruiter):
    app, run, send, _ = recruiter
    choose(app)
    assert "internal notes" not in app.text_area[0].value
    app.text_area[0].set_value("Reviewed message").run()
    send.assert_not_called()
    button(app, "Send rejection email").click().run()
    app.run()
    assert not has_button(app, "Send rejection email")
    assert not has_button(app, "Schedule interview and email details")
    run.assert_called_once()
    send.assert_called_once()
    message = send.call_args.args[0]
    assert message["To"] == "candidate@example.invalid"
    assert message.get_content().strip() == "Reviewed message"


@pytest.mark.parametrize("change", ["role", "recipient", "remove", "replace", "new"])
def test_changed_application_discards_the_review(recruiter, change):
    app, _, send, upload = recruiter
    choose(app)
    if change == "role":
        app.selectbox[0].set_value("backend_engineer")
    elif change == "recipient":
        app.text_input(key="email_input").set_value("other@example.invalid")
    elif change == "new":
        button(app, "📝 New Application").click()
    else:
        upload.return_value = None if change == "remove" else resume("two")
    app.run()
    assert "review" not in app.session_state
    assert not has_button(app, "Send rejection email")
    assert not app.text_area
    if change == "remove":
        assert not app.session_state["resume_text"]
        assert not has_button(app, "Analyze Resume")
    send.assert_not_called()


def test_failed_delivery_does_not_claim_success(recruiter):
    app, _, send, _ = recruiter
    choose(app)
    send.side_effect = OSError("offline")
    button(app, "Send rejection email").click().run()
    assert app.error and "Check sent mail" in app.error[0].value
    assert "sent" not in app.session_state["review"]
    app.run()
    send.assert_called_once()
    assert not has_button(app, "Send rejection email")
    send.side_effect = None
    app.checkbox[0].check().run()
    button(app, "Send rejection email").click().run()
    assert send.call_count == 2
    assert app.session_state["review"]["sent"] == "Rejection"


def agent_run(tool, result, status=RunStatus.completed):
    message = Message(role="tool", tool_name=tool, content=result, tool_call_error=False)
    return RunOutput(content="done", status=status, messages=[message])


BOOKED = "schedule_meeting", '{"join_url": "https://zoom.example/j/1"}'
SENT = "email_user", "email sent successfully"


@pytest.mark.parametrize("status", [RunStatus.completed, RunStatus.error])
def test_recruiter_can_override_recommendation_and_schedule_separately(recruiter, status):
    app, run, send, _ = recruiter
    choose(app, "Invite to interview")
    send.assert_not_called()
    button(app, "Send invitation email").click().run()
    send.assert_called_once()
    run.assert_called_once()
    assert not has_button(app, "Send invitation email")
    # A model call can still fail after the meeting is booked or the email is sent.
    run.side_effect = [agent_run(*BOOKED, status), agent_run(*SENT, status)]
    button(app, "Schedule interview and email details").click().run()
    app.run()
    assert run.call_count == 3  # Analyzer, scheduler, interview details
    assert "Interview request processed" in app.info[0].value
    assert not has_button(app, "Schedule interview and email details")


@pytest.mark.parametrize(
    "runs",
    [
        [agent_run("schedule_meeting", '{"error": "Failed to obtain access token"}')],
        [RunOutput(content="You exceeded your current quota", status=RunStatus.error)],
        [agent_run(*BOOKED), agent_run("email_user", "error: offline")],
        [agent_run(*BOOKED), RunOutput(content="I could not send it", status=RunStatus.completed)],
    ],
    ids=["zoom-refused", "model-failed", "email-failed", "email-not-sent"],
)
def test_failed_scheduling_is_not_reported_as_done(recruiter, runs):
    app, run, _, _ = recruiter
    choose(app, "Invite to interview")
    button(app, "Send invitation email").click().run()
    run.side_effect = runs + [agent_run(*SENT)]
    button(app, "Schedule interview and email details").click().run()
    assert app.warning and "Could not confirm scheduling" in app.warning[0].value
    assert not app.info
    assert run.call_count == 1 + len(runs)  # No candidate email without a meeting


@pytest.mark.parametrize(
    "address", ["incomplete@", "bad", "one@example.invalid,two@example.invalid"]
)
def test_requires_one_recipient(recruiter, address):
    app, run, send, _ = recruiter
    app.text_input(key="email_input").set_value(address).run()
    assert app.error and "single candidate" in app.error[0].value
    assert not has_button(app, "Analyze Resume")
    run.assert_not_called()
    send.assert_not_called()


def test_positive_recommendation_requires_review_after_retry(recruiter):
    app, run, send, _ = recruiter
    run.side_effect = [
        TimeoutError(),
        SimpleNamespace(content='{"selected":true,"feedback":"good"}'),
    ]
    button(app, "Analyze Resume").click().run()
    assert app.error
    choose(app, "Decline")
    assert app.session_state["review"]["selected"] is True
    assert has_button(app, "Send rejection email")
    send.assert_not_called()


def test_send_event_for_previous_recipient_is_ignored(recruiter):
    app, _, send, _ = recruiter
    choose(app)
    app.text_input(key="email_input").set_value("replacement@example.invalid")
    button(app, "Send rejection email").click().run()
    assert "review" not in app.session_state
    send.assert_not_called()
