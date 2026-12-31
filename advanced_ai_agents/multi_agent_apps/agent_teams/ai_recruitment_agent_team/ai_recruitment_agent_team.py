from typing import Literal, Tuple, Dict, Optional
from analysis_result import parse_analysis_result
import json
import os
import time
from uuid import uuid4
from email.errors import HeaderParseError
from email.headerregistry import Address
from urllib.parse import urlsplit
import requests
import pypdf
from datetime import datetime, timedelta
import pytz

import streamlit as st
from agno.agent import Agent
from agno.run.agent import RunOutput
from agno.models.openai import OpenAIResponses
from agno.tools.email import EmailTools
from agno.tools.zoom import ZoomTools
from agno.utils.log import logger
from streamlit_pdf_viewer import pdf_viewer



DEFAULT_OPENAI_MODEL = "gpt-6-luna"


def get_openai_model_id() -> str:
    return os.getenv("OPENAI_MODEL", "").strip() or DEFAULT_OPENAI_MODEL


class CustomZoomTool(ZoomTools):
    def __init__(self, *, account_id: Optional[str] = None, client_id: Optional[str] = None, client_secret: Optional[str] = None):
        super().__init__(account_id=account_id, client_id=client_id, client_secret=client_secret)
        self.token_url = "https://zoom.us/oauth/token"
        self.access_token = None
        self.token_expires_at = 0

    def get_access_token(self) -> str:
        if self.access_token and time.time() < self.token_expires_at:
            return str(self.access_token)
            
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        data = {"grant_type": "account_credentials", "account_id": self.account_id}

        try:
            response = requests.post(self.token_url, headers=headers, data=data, auth=(self.client_id, self.client_secret), timeout=30)
            response.raise_for_status()

            token_info = response.json()
            self.access_token = token_info["access_token"]
            expires_in = token_info["expires_in"]
            self.token_expires_at = time.time() + expires_in - 60

            self._set_parent_token(str(self.access_token))
            return str(self.access_token)

        except requests.RequestException as e:
            logger.error(f"Error fetching access token: {e}")
            return ""

    def _set_parent_token(self, token: str) -> None:
        """Helper method to set the token in the parent ZoomTools class"""
        if token:
            self._ZoomTools__access_token = token


# Role requirements as a constant dictionary
ROLE_REQUIREMENTS: Dict[str, str] = {
    "ai_ml_engineer": """
        Required Skills:
        - Python, PyTorch/TensorFlow
        - Machine Learning algorithms and frameworks
        - Deep Learning and Neural Networks
        - Data preprocessing and analysis
        - MLOps and model deployment
        - RAG, LLM, Finetuning and Prompt Engineering
    """,

    "frontend_engineer": """
        Required Skills:
        - React/Vue.js/Angular
        - HTML5, CSS3, JavaScript/TypeScript
        - Responsive design
        - State management
        - Frontend testing
    """,

    "backend_engineer": """
        Required Skills:
        - Python/Java/Node.js
        - REST APIs
        - Database design and management
        - System architecture
        - Cloud services (AWS/GCP/Azure)
        - Kubernetes, Docker, CI/CD
    """
}


def init_session_state() -> None:
    """Initialize only necessary session state variables."""
    defaults = {
        'candidate_email': "", 'openai_api_key': "", 'resume_text': "",
        'zoom_account_id': "", 'zoom_client_id': "", 'zoom_client_secret': "",
        'email_sender': "", 'email_passkey': "", 'company_name': "", 'current_pdf': None
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def create_resume_analyzer() -> Agent:
    """Creates and returns a resume analysis agent."""
    return Agent(
        model=OpenAIResponses(
            id=get_openai_model_id(),
            api_key=st.session_state.openai_api_key
        ),
        description="You are an expert technical recruiter who analyzes resumes.",
        instructions=[
            "Analyze the resume against the provided job requirements",
            "Be lenient with AI/ML candidates who show strong potential",
            "Consider project experience as valid experience",
            "Value hands-on experience with key technologies",
            "Return a JSON response with selection decision and feedback"
        ],
        markdown=False
    )


def candidate_mailbox() -> EmailTools:
    return EmailTools(
        receiver_email=st.session_state.candidate_email,
        sender_email=st.session_state.email_sender,
        sender_name=st.session_state.company_name,
        sender_passkey=st.session_state.email_passkey
    )


def create_email_agent() -> Agent:
    return Agent(
        model=OpenAIResponses(
            id=get_openai_model_id(),
            api_key=st.session_state.openai_api_key
        ),
        tools=[candidate_mailbox()],
        description="You are a professional recruitment coordinator handling email communications.",
        instructions=[
            "Draft and send professional recruitment emails",
            "Use lowercase prose but preserve meeting details exactly, including case-sensitive links",
            "Maintain a friendly yet professional tone",
            "Always end emails with exactly: 'best,\nthe ai recruiting team'",
            "Never include the sender's or receiver's name in the signature",
            f"The name of the company is '{st.session_state.company_name}'"
        ],
        markdown=True
    )


def create_scheduler_agent() -> Agent:
    zoom_tools = CustomZoomTool(
        account_id=st.session_state.zoom_account_id,
        client_id=st.session_state.zoom_client_id,
        client_secret=st.session_state.zoom_client_secret
    )

    return Agent(
        name="Interview Scheduler",
        model=OpenAIResponses(
            id=get_openai_model_id(),
            api_key=st.session_state.openai_api_key
        ),
        tools=[zoom_tools],
        description="You are an interview scheduling coordinator.",
        instructions=[
            "You are an expert at scheduling technical interviews using Zoom.",
            "Schedule interviews during business hours (9 AM - 5 PM EST)",
            "Create meetings with proper titles and descriptions",
            "Ensure all meeting details are included in responses",
            "Use ISO 8601 format for dates",
            "Handle scheduling errors gracefully"
        ],
        markdown=True
    )


def extract_text_from_pdf(pdf_file) -> str:
    try:
        pdf_reader = pypdf.PdfReader(pdf_file)
        text = ""
        for page in pdf_reader.pages:
            text += page.extract_text()
        return text.strip()
    except Exception as e:
        st.error(f"Error extracting PDF text: {str(e)}")
        return ""


def analyze_resume(
    resume_text: str,
    role: Literal["ai_ml_engineer", "frontend_engineer", "backend_engineer"],
    analyzer: Agent
) -> Tuple[bool, str]:
    response: RunOutput = analyzer.run(
        f"""Please analyze this resume against the following requirements and provide your response in valid JSON format:
        Role Requirements:
        {ROLE_REQUIREMENTS[role]}
        Resume Text:
        {resume_text}
        Your response must be a valid JSON object like this:
        {{
            "selected": true/false,
            "feedback": "Detailed feedback explaining the decision",
            "matching_skills": ["skill1", "skill2"],
            "missing_skills": ["skill3", "skill4"],
            "experience_level": "junior/mid/senior"
        }}
        Evaluation criteria:
        1. Match at least 70% of required skills
        2. Consider both theoretical knowledge and practical experience
        3. Value project experience and real-world applications
        4. Consider transferable skills from similar technologies
        5. Look for evidence of continuous learning and adaptability
        Important: Return ONLY the JSON object without any markdown formatting or backticks.
        """
    )

    return parse_analysis_result(response)


def tool_results(run: RunOutput, name: str) -> list:
    """Read results from the messages: run.tools is empty when a model call fails after the tool ran."""
    return [m.content for m in run.messages or [] if m.role == "tool" and m.tool_name == name and not m.tool_call_error]


IST = pytz.timezone('Asia/Kolkata')


def booked_meeting(run: RunOutput) -> Optional[dict]:
    """Return the meeting Zoom confirmed in this run, or None.

    Each tool result is read on its own: a failed or malformed call must not hide
    a booking made by another call. Use the last confirmed meeting if the scheduler
    made multiple bookings.
    """
    meeting = None
    for result in tool_results(run, "schedule_meeting"):
        try:
            details = json.loads(result)
            join_url = details["join_url"].strip()
            link = urlsplit(join_url)
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        # Only a link the candidate can open counts as a booking.
        if link.scheme != "https" or not link.hostname or any(c.isspace() for c in join_url):
            continue
        meeting = {
            "join_url": join_url,
            "start": interview_start(details.get("start_time")),
            "meeting_id": details.get("meeting_id"),
            "topic": details.get("topic"),
        }
    return meeting


def interview_start(start_time) -> Optional[str]:
    """Zoom reports the start in UTC. Show it in IST, or as reported when it has no offset."""
    if not isinstance(start_time, str) or not start_time.strip():
        return None
    try:
        start = datetime.fromisoformat(start_time.strip().replace("Z", "+00:00"))
        if start.tzinfo is not None:
            return start.astimezone(IST).strftime("%A, %d %B %Y at %I:%M %p IST")
    except (ValueError, OverflowError):
        pass
    return f"{start_time.strip()} (time zone as set in Zoom)"


def book_interview(candidate_email: str, role: str) -> Optional[dict]:
    """
    Book a Zoom interview during business hours (9 AM - 5 PM IST).
    """
    try:
        scheduler = create_scheduler_agent()
        # Get current time in IST
        current_time_ist = datetime.now(IST)

        tomorrow_ist = current_time_ist + timedelta(days=1)
        interview_time = tomorrow_ist.replace(hour=11, minute=0, second=0, microsecond=0)
        formatted_time = interview_time.strftime('%Y-%m-%dT%H:%M:%S')

        meeting_response = scheduler.run(
            f"""Schedule a 60-minute technical interview with these specifications:
            - Title: '{role} Technical Interview'
            - Date: {formatted_time}
            - Timezone: IST (India Standard Time)
            - Attendee: {candidate_email}
            
            Important Notes:
            - The meeting must be between 9 AM - 5 PM IST
            - Use IST (UTC+5:30) timezone for all communications
            - Include timezone information in the meeting details
            """
        )
        # Agno returns model and Zoom failures in the result instead of raising them.
        return booked_meeting(meeting_response)
    except Exception as exc:
        logger.error(f"Interview scheduling failed ({type(exc).__name__})")
        return None


def email_interview_details(role: str, meeting: dict) -> bool:
    """Email the candidate the meeting Zoom confirmed, not the scheduler's wording of it."""
    labels = {"join_url": "Join link", "start": "Start time", "meeting_id": "Meeting ID", "topic": "Topic"}
    details = "\n".join(f"            - {label}: {meeting[key]}" for key, label in labels.items() if meeting.get(key))
    try:
        confirmation = create_email_agent().run(
            f"""Send an interview confirmation email with these details:
            - Role: {role} position
{details}
            
            Important:
            - Copy the supplied meeting details exactly. Omit any missing details.
            - Ask the candidate to join 5 minutes early
            - Encourage the candidate to prepare for the interview
            """
        )
        return "email sent successfully" in tool_results(confirmation, "email_user")
    except Exception as exc:
        logger.error(f"Interview details email failed ({type(exc).__name__})")
        return False


def review_application(role: str, email: str) -> None:
    """Keep analysis separate from candidate communication and scheduling."""
    state = st.session_state
    # Streamlit reruns on each edit. Never reuse approval across applications.
    context = (state.current_pdf.file_id, role, email, state.email_sender, state.company_name)
    review = state.get("review")
    if review and review["context"] != context:
        state.pop("review")
        review = None

    if not email or not state.resume_text:
        return

    try:
        recipient = Address(addr_spec=email)
        if not recipient.username or not recipient.domain:
            raise ValueError
    except (ValueError, HeaderParseError, IndexError):
        st.error("Enter a single candidate email address.")
        return

    if not review:
        if not st.button("Analyze Resume"):
            return
        with st.spinner("Analyzing resume..."):
            try:
                selected, feedback = analyze_resume(state.resume_text, role, create_resume_analyzer())
            except Exception as exc:
                logger.error(f"Resume analysis failed ({type(exc).__name__})")
                st.error("Resume analysis failed. No decision was made or email sent. Try again.")
                return
        review = {"context": context, "id": uuid4().hex, "selected": selected, "feedback": feedback}
        state.review = review

    st.subheader("Recruiter review")
    recommendation = "Invite to interview" if review["selected"] else "Decline"
    st.text(f"AI recommendation: {recommendation}")
    st.text(review["feedback"])
    st.caption("The decision email includes only the message you approve.")
    st.text(f"To: {email}\nFrom: {state.company_name} <{state.email_sender}>")

    if "sent" not in review:
        panel = st.empty()
        with panel.container():
            review_email(review, role)
        if "sent" not in review:
            return
        panel.empty()

    st.success(f"{review['sent']} email sent to {email}.")
    if review["sent"] == "Invitation":
        review_scheduling(review, email, role)


def review_scheduling(review: dict, email: str, role: str) -> None:
    if not review.get("scheduled"):
        panel = st.empty()
        with panel.container():
            requested = scheduling_requested(review)
        if not requested:
            return
        panel.empty()
        review["schedule_attempts"] = review.get("schedule_attempts", 0) + 1
        review["scheduled"] = False
        with st.spinner("Scheduling interview..."):
            # Keep a confirmed meeting, so a retry after a failed email cannot book a second one.
            if "meeting" not in review:
                meeting = book_interview(email, role)
                if meeting:
                    review["meeting"] = meeting
            if "meeting" in review:
                review["scheduled"] = email_interview_details(role, review["meeting"])
    if review.get("scheduled"):
        st.info("Interview request processed. Check Zoom and your sent mail.")
    else:
        scheduling_requested(review)


def scheduling_requested(review: dict) -> bool:
    """Show the scheduling action, or the retry for what is still missing. True when clicked."""
    attempts = review.get("schedule_attempts", 0)
    booked = "meeting" in review
    if attempts:
        if booked:
            st.warning("Could not confirm scheduling: the Zoom meeting is booked, but the details email "
                       "was not confirmed. Check sent mail before retrying. A retry only sends the email.")
        else:
            st.warning("Could not confirm scheduling. Check Zoom and sent mail before retrying.")
        if not st.checkbox("I checked and want to retry", key=f"schedule_retry_{review['id']}_{attempts}"):
            return False
    label = "Email interview details" if booked else "Schedule interview and email details"
    return st.button(label, key=f"schedule_{review['id']}_{attempts}")


def review_email(review: dict, role: str) -> None:
    decision = st.radio("Your decision", ["Invite to interview", "Decline"], index=None,
                        key=f"decision_{review['id']}")
    if decision is None:
        return

    invite = decision == "Invite to interview"
    title = "AI/ML Engineer" if role == "ai_ml_engineer" else role.replace("_", " ").title()
    subject = f"Interview invitation for {title}" if invite else f"Your application for {title}"
    outcome = (
        "We would like to invite you to an interview. We will follow up with the details."
        if invite else "We have decided not to move forward with your application for this role."
    )
    draft = (f"Thank you for applying for the {title} position at {st.session_state.company_name}.\n\n"
             f"{outcome}\n\nBest,\n{st.session_state.company_name} recruiting team")
    key = f"{review['id']}_{decision}"
    st.text(f"Subject: {subject}")
    body = st.text_area("Message to candidate", draft, height=190, key=f"body_{key}")
    label = "Send invitation email" if invite else "Send rejection email"
    attempts = review.get("attempts", 0)
    if attempts:
        st.warning("Delivery is uncertain. Check sent mail before trying again.")
        if not st.checkbox("I checked sent mail and want to retry", key=f"retry_{key}_{attempts}"):
            return
    if st.button(label, key=f"send_{key}_{attempts}", disabled=not body.strip()):
        review["attempts"] = attempts + 1
        # Send the reviewed text directly. No model can rewrite it or call another tool.
        try:
            result = candidate_mailbox().email_user(subject=subject, body=body)
        except Exception:
            result = None
        if result != "email sent successfully":
            st.error("Could not confirm delivery. Check sent mail before trying again.")
            return
        review["sent"] = "Invitation" if invite else "Rejection"


def main() -> None:
    mode = st.sidebar.radio("Workspace", ["Recruiter", "Applicant (local)"])
    if mode == "Applicant (local)":
        st.session_state.pop("review", None)
        from local_match import render_local_match

        render_local_match(extract_text_from_pdf)
        return

    st.title("AI Recruitment System")

    init_session_state()
    with st.sidebar:
        st.header("Configuration")
        
        # OpenAI Configuration
        st.subheader("OpenAI Settings")
        api_key = st.text_input("OpenAI API Key", type="password", value=st.session_state.openai_api_key, help="Get your API key from platform.openai.com")
        st.session_state.openai_api_key = api_key

        st.subheader("Zoom Settings")
        zoom_account_id = st.text_input("Zoom Account ID", type="password", value=st.session_state.zoom_account_id)
        zoom_client_id = st.text_input("Zoom Client ID", type="password", value=st.session_state.zoom_client_id)
        zoom_client_secret = st.text_input("Zoom Client Secret", type="password", value=st.session_state.zoom_client_secret)
        
        st.subheader("Email Settings")
        email_sender = st.text_input("Sender Email", value=st.session_state.email_sender, help="Email address to send from")
        email_passkey = st.text_input("Email App Password", type="password", value=st.session_state.email_passkey, help="App-specific password for email")
        company_name = st.text_input("Company Name", value=st.session_state.company_name, help="Name to use in email communications")

        st.session_state.zoom_account_id = zoom_account_id
        st.session_state.zoom_client_id = zoom_client_id
        st.session_state.zoom_client_secret = zoom_client_secret
        st.session_state.email_sender = email_sender
        st.session_state.email_passkey = email_passkey
        st.session_state.company_name = company_name

        required_configs = {'OpenAI API Key': st.session_state.openai_api_key, 'Zoom Account ID': st.session_state.zoom_account_id,
                          'Zoom Client ID': st.session_state.zoom_client_id, 'Zoom Client Secret': st.session_state.zoom_client_secret,
                          'Email Sender': st.session_state.email_sender, 'Email Password': st.session_state.email_passkey,
                          'Company Name': st.session_state.company_name}

    missing_configs = [k for k, v in required_configs.items() if not v]
    if missing_configs:
        st.session_state.pop("review", None)
        st.warning(f"Please configure the following in the sidebar: {', '.join(missing_configs)}")
        return

    role = st.selectbox("Select the role:", ["ai_ml_engineer", "frontend_engineer", "backend_engineer"])
    with st.expander("View Required Skills", expanded=True): st.markdown(ROLE_REQUIREMENTS[role])

    if st.button("📝 New Application"):
        for key in ("resume_text", "candidate_email", "current_pdf", "email_input", "review"):
            st.session_state.pop(key, None)
        st.session_state.upload_id = st.session_state.get("upload_id", 0) + 1
        st.rerun()

    resume_file = st.file_uploader("Upload resume (PDF)", type=["pdf"],
                                   key=f"resume_uploader_{st.session_state.get('upload_id', 0)}")
    if resume_file != st.session_state.current_pdf:
        if st.session_state.current_pdf is not None:
            st.session_state.pop("email_input", None)
            st.session_state.candidate_email = ""
        st.session_state.current_pdf = resume_file
        st.session_state.resume_text = ""
        st.session_state.pop("review", None)

    if resume_file:
        st.subheader("Uploaded Resume")
        col1, col2 = st.columns([4, 1])
        
        with col1:
            import tempfile, os
            with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as tmp_file:
                tmp_file.write(resume_file.getvalue())
                tmp_file_path = tmp_file.name
            resume_file.seek(0)
            try: pdf_viewer(tmp_file_path)
            finally: os.unlink(tmp_file_path)
        
        with col2:
            st.download_button(label="📥 Download", data=resume_file, file_name=resume_file.name, mime="application/pdf")
        # Process the resume text
        if not st.session_state.resume_text:
            with st.spinner("Processing your resume..."):
                resume_text = extract_text_from_pdf(resume_file)
                if resume_text:
                    st.session_state.resume_text = resume_text
                    st.success("Resume processed successfully!")
                else:
                    st.error("Could not process the PDF. Please try again.")

    # Email input with session state
    if "email_input" not in st.session_state:
        st.session_state.email_input = st.session_state.candidate_email
    email = st.text_input("Candidate's email address", key="email_input")
    st.session_state.candidate_email = email.strip()
    if resume_file:
        review_application(role, st.session_state.candidate_email)

    # Reset button
    if st.sidebar.button("Reset Application"):
        for key in st.session_state.keys():
            if key != 'openai_api_key':
                del st.session_state[key]
        st.rerun()

if __name__ == "__main__":
    main()
