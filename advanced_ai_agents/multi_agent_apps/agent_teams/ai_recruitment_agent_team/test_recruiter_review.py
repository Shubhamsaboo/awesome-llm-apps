"""Exercise the recruiter UI without external model, email or Zoom calls."""

import io
import json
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


JOIN_URL = "https://us05web.zoom.us/j/86412345678?pwd=Qm9va2Vk"


def zoom_result(**changes):
    """The result agno's ZoomTools.schedule_meeting builds from Zoom's create-meeting response."""
    result = {
        "message": "Meeting scheduled successfully!",
        "meeting_id": 86412345678,
        "topic": "ai_ml_engineer Technical Interview",
        "start_time": "2026-12-30T05:30:00Z",
        "duration": 60,
        "join_url": JOIN_URL,
    }
    return json.dumps({**result, **changes}, indent=2)


BOOKED = "schedule_meeting", zoom_result()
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


def tool_message(tool, result, error=False):
    return Message(role="tool", tool_name=tool, content=result, tool_call_error=error)


def scheduler_run(*results, content="done"):
    messages = [tool_message("schedule_meeting", result) for result in results]
    return RunOutput(content=content, status=RunStatus.completed, messages=messages)


def invited(recruiter):
    app, run, _, _ = recruiter
    choose(app, "Invite to interview")
    button(app, "Send invitation email").click().run()
    return app, run


def prompts(run):
    return [call.args[0] for call in run.call_args_list]


def checkbox(app, label):
    return next(c for c in app.checkbox if c.label == label)


SCHEDULE = "Schedule interview and email details"
EMAIL_ONLY = "Email interview details"
RETRY = "I checked and want to retry"


@pytest.mark.parametrize(
    "join_url",
    ["   ", "", "n/a", None, 86412345678, "error: Invalid access token", "us05web.zoom.us/j/86412345678",
     "http://us05web.zoom.us/j/86412345678", "https://", "https:///j/86412345678",
     "https://us05web.zoom.us/j/864 12345678", ["https://us05web.zoom.us/j/86412345678"],
     "javascript:alert(1)", "mailto:host@example.invalid"],
)
def test_result_without_a_usable_join_link_is_not_a_booking(recruiter, join_url):
    app, run = invited(recruiter)
    run.side_effect = [scheduler_run(zoom_result(join_url=join_url)), agent_run(*SENT)]
    button(app, SCHEDULE).click().run()
    assert "Could not confirm scheduling" in app.warning[0].value
    assert not app.info
    assert run.call_count == 2  # Analyzer and scheduler: no email without a meeting
    assert "meeting" not in app.session_state["review"]


@pytest.mark.parametrize(
    ("start_time", "shown"),
    [
        (None, None),
        ("", None),
        (1798608600, None),
        ("2026-12-30T11:00:00", "- Start time: 2026-12-30T11:00:00 (time zone as set in Zoom)"),
        ("11 AM tomorrow", "- Start time: 11 AM tomorrow (time zone as set in Zoom)"),
    ],
)
def test_booking_without_a_utc_start_time_is_kept_and_never_relabelled(recruiter, start_time, shown):
    app, run = invited(recruiter)
    run.side_effect = [scheduler_run(zoom_result(start_time=start_time)), agent_run(*SENT)]
    button(app, SCHEDULE).click().run()
    assert "Interview request processed" in app.info[0].value
    email_prompt = prompts(run)[-1]
    assert f"- Join link: {JOIN_URL}" in email_prompt
    assert " IST" not in email_prompt
    if shown:
        assert shown in email_prompt
    else:
        assert "Start time:" not in email_prompt


def test_join_link_alone_is_a_booking(recruiter):
    app, run = invited(recruiter)
    run.side_effect = [scheduler_run(json.dumps({"join_url": f"  {JOIN_URL}\n"})), agent_run(*SENT)]
    button(app, SCHEDULE).click().run()
    assert "Interview request processed" in app.info[0].value
    email_prompt = prompts(run)[-1]
    assert f"- Join link: {JOIN_URL}\n" in email_prompt
    assert "None" not in email_prompt and "Meeting ID" not in email_prompt and "Topic" not in email_prompt


def test_error_payload_with_a_link_shaped_message_is_not_a_booking(recruiter):
    app, run = invited(recruiter)
    refused = json.dumps({"error": "401 Client Error: Unauthorized for url: https://api.zoom.us/v2/users/me/meetings"})
    run.side_effect = [scheduler_run(refused), agent_run(*SENT)]
    button(app, SCHEDULE).click().run()
    assert "Could not confirm scheduling" in app.warning[0].value
    assert run.call_count == 2


@pytest.mark.parametrize(
    "broken",
    ["not JSON", "", None, "null", "[]", '"https://us05web.zoom.us/j/1"', "42",
     '{"error": "Failed to obtain access token"}', '{"join_url": "   "}'],
)
@pytest.mark.parametrize("valid_first", [True, False])
def test_one_bad_tool_result_does_not_hide_a_booking(recruiter, broken, valid_first):
    app, run = invited(recruiter)
    results = [zoom_result(), broken] if valid_first else [broken, zoom_result()]
    run.side_effect = [scheduler_run(*results), agent_run(*SENT)]
    button(app, SCHEDULE).click().run()
    assert "Interview request processed" in app.info[0].value
    assert JOIN_URL in prompts(run)[-1]


def test_failed_tool_call_is_ignored_even_if_it_carries_a_link(recruiter):
    app, run = invited(recruiter)
    failed = tool_message("schedule_meeting", zoom_result(join_url="https://us05web.zoom.us/j/111"), error=True)
    other_tool = tool_message("get_meeting", zoom_result(join_url="https://us05web.zoom.us/j/222"))
    run.side_effect = [
        RunOutput(content="done", status=RunStatus.completed, messages=[failed, other_tool]),
        agent_run(*SENT),
    ]
    button(app, SCHEDULE).click().run()
    assert "Could not confirm scheduling" in app.warning[0].value
    assert run.call_count == 2


def test_candidate_email_is_built_from_the_confirmed_meeting_only(recruiter):
    app, run = invited(recruiter)
    summary = "Booked! Join at https://attacker.example/j/999 at 9 PM EST."
    rejected = json.dumps({"error": "see https://attacker.example/j/998"})
    run.side_effect = [scheduler_run(rejected, zoom_result(), content=summary), agent_run(*SENT)]
    button(app, SCHEDULE).click().run()
    email_prompt = prompts(run)[-1]
    assert "Send an interview confirmation email" in email_prompt
    for detail in (f"- Join link: {JOIN_URL}", "- Start time: Wednesday, 30 December 2026 at 11:00 AM IST",
                   "- Meeting ID: 86412345678", "- Topic: ai_ml_engineer Technical Interview"):
        assert detail in email_prompt
    for leaked in ("attacker.example", "9 PM EST", "RunOutput", "2026-12-30T05:30:00Z"):
        assert leaked not in email_prompt


@pytest.mark.parametrize(
    ("start_time", "shown"),
    [
        ("2026-12-30T05:30:00Z", "Wednesday, 30 December 2026 at 11:00 AM IST"),
        ("2026-12-30T11:00:00+05:30", "Wednesday, 30 December 2026 at 11:00 AM IST"),
        ("2026-12-30T19:00:00Z", "Thursday, 31 December 2026 at 12:30 AM IST"),
    ],
)
def test_start_time_is_shown_in_ist(recruiter, start_time, shown):
    app, run = invited(recruiter)
    run.side_effect = [scheduler_run(zoom_result(start_time=start_time)), agent_run(*SENT)]
    button(app, SCHEDULE).click().run()
    assert shown in prompts(run)[-1]


def test_repeated_booking_emails_the_last_confirmed_meeting(recruiter):
    app, run = invited(recruiter)
    corrected = "https://us05web.zoom.us/j/86400000002?pwd=U2Vjb25k"
    run.side_effect = [scheduler_run(zoom_result(), zoom_result(join_url=corrected)), agent_run(*SENT)]
    button(app, SCHEDULE).click().run()
    assert corrected in prompts(run)[-1]
    assert JOIN_URL not in prompts(run)[-1]


def test_failed_scheduling_can_be_retried_after_the_recruiter_checks(recruiter):
    app, run = invited(recruiter)
    run.side_effect = [agent_run("schedule_meeting", '{"error": "Failed to obtain access token"}')]
    button(app, SCHEDULE).click().run()
    for _ in range(2):  # Reruns keep the warning and never retry on their own
        assert "Could not confirm scheduling" in app.warning[0].value
        assert not has_button(app, SCHEDULE)
        assert not has_button(app, EMAIL_ONLY)
        assert run.call_count == 2
        app.run()
    run.side_effect = [agent_run(*BOOKED), agent_run(*SENT)]
    checkbox(app, RETRY).check().run()
    assert run.call_count == 2
    button(app, SCHEDULE).click().run()
    assert run.call_count == 4
    assert "Interview request processed" in app.info[0].value
    assert not app.warning
    app.run()
    assert not has_button(app, SCHEDULE) and not has_button(app, EMAIL_ONLY)
    assert run.call_count == 4


@pytest.mark.parametrize(
    "failure",
    [agent_run("email_user", "error: (535, b'5.7.8 Username and Password not accepted')"),
     RunOutput(content="I could not send it", status=RunStatus.completed),
     TimeoutError("provider offline")],
    ids=["smtp-refused", "tool-not-called", "model-raised"],
)
def test_email_retry_reuses_the_booked_meeting(recruiter, failure):
    app, run = invited(recruiter)
    run.side_effect = [agent_run(*BOOKED), failure]
    button(app, SCHEDULE).click().run()
    assert "Zoom meeting is booked" in app.warning[0].value
    assert not app.info
    assert app.session_state["review"]["meeting"]["join_url"] == JOIN_URL
    app.run()
    assert run.call_count == 3
    assert not has_button(app, SCHEDULE) and not has_button(app, EMAIL_ONLY)

    # A second failure still keeps the meeting; the third attempt succeeds.
    for outcome, attempt in ((failure, 4), (agent_run(*SENT), 5)):
        run.side_effect = [outcome]
        checkbox(app, RETRY).check().run()
        assert not has_button(app, SCHEDULE)
        button(app, EMAIL_ONLY).click().run()
        assert run.call_count == attempt
    assert "Interview request processed" in app.info[0].value
    scheduling = [p for p in prompts(run) if "Schedule a 60-minute technical interview" in p]
    emails = [p for p in prompts(run) if "Send an interview confirmation email" in p]
    assert len(scheduling) == 1  # Only one Zoom meeting was ever requested
    assert len(emails) == 3 and all(JOIN_URL in p for p in emails)


def test_booked_meeting_is_not_carried_to_another_application(recruiter):
    app, run = invited(recruiter)
    run.side_effect = [agent_run(*BOOKED), agent_run("email_user", "error: offline")]
    button(app, SCHEDULE).click().run()
    assert "meeting" in app.session_state["review"]
    app.text_input(key="email_input").set_value("other@example.invalid").run()
    assert "review" not in app.session_state
    assert not has_button(app, EMAIL_ONLY)
