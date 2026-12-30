# 💼 AI Recruitment Agent Team

Review resumes against a role, draft a response and schedule interviews in Streamlit. Recruiters decide whether to invite or decline each candidate. Applicants can also compare a resume with a job description locally.

## Applicant mode with local Ollama

Install the dependencies below, run `ollama pull llama3` and start Ollama on the same computer as Streamlit. Run `streamlit run ai_recruitment_agent_team.py` and choose **Applicant (local)**. Upload a resume and job description as text PDFs or UTF-8 text files. Compare them and download a Markdown report with strengths and suggested edits.

This mode sends the documents to Ollama on localhost. Run Streamlit locally to keep uploads on your machine. It does not use OpenAI, email, Zoom or the recruiter's selection workflow.

## Recruiter workflow

1. Choose a role, upload the resume and enter the candidate’s email address.
2. Click **Analyze Resume** to see a recommendation and private feedback. This step sends no email and creates no meeting. If the analysis fails, retry it.
3. Choose **Invite to interview** or **Decline**. You can choose either outcome regardless of the recommendation.
4. Check the recipient and subject, edit the message and click **Send invitation email** or **Send rejection email**. The app sends the reviewed text directly. If delivery is uncertain, check sent mail before retrying.
5. After sending an invitation, click **Schedule interview and email details** to let the scheduling and email agents coordinate the Zoom follow-up. The candidate is emailed only the join link, time, meeting ID and topic that Zoom returned. If scheduling cannot be confirmed, check Zoom and sent mail, tick the retry box and try again. A meeting that was booked is kept, so the retry only sends the email.

Changing the role, resume or recipient clears the review. Choose **New Application** to start over. Send and scheduling status only persist in the current Streamlit session.

## Recruiter account setup

- Create/Use a new Gmail account for the recruiter
- Enable 2-Step Verification and generate an App Password for the Gmail account
- The App Password is a 16 digit code (use without spaces) that should be generated here - [Google App Password](https://support.google.com/accounts/answer/185833?hl=en) Please go through the steps to generate the password - it will of the format - 'afec wejf awoj fwrv' (remove the spaces and enter it in the streamlit app) 
- Create/ Use a Zoom account and go to the Zoom App Marketplace to get the API credentials :
[Zoom Marketplace](https://marketplace.zoom.us)
- Go to Developer Dashboard and create a new app - Select Server to Server OAuth and get the credentials, You see 3 credentials - Client ID, Client Secret and Account ID
- After that, you need to add a few scopes to the app - so that the zoom link of the candidate is sent and created through the mail. 
- The Scopes are meeting:write:invite_links:admin, meeting:write:meeting:admin, meeting:write:meeting:master, meeting:write:invite_links:master, meeting:write:open_app:admin, user:read:email:admin, user:read:list_users:admin, billing:read:user_entitlement:admin, dashboard:read:list_meeting_participants:admin [last 3 are optional]

## How to Run

1. **Setup Environment**
   ```bash
   # Clone the repository
    git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
    cd awesome-llm-apps/advanced_ai_agents/multi_agent_apps/agent_teams/ai_recruitment_agent_team
    
   # Install dependencies
   pip install -r requirements.txt
   ```

2. **Configure API Keys for Recruiter mode only**
   - OpenAI API key for GPT-4o access
   - Zoom API credentials (Account ID, Client ID, Client Secret)
   - Email App Password of Recruiter's Email

3. **Run the Application**
   ```bash
   streamlit run ai_recruitment_agent_team.py
   ```

## Technical Stack

- **Framework**: Agno
- **Model**: OpenAI GPT-4o
- **Integration**: Zoom API, EmailTools Tool from Agno
- **PDF Processing**: pypdf
- **Time Management**: pytz
- **State Management**: Streamlit Session State


## Disclaimer

This demo supports human review. Verify the recommendation against the original resume and role requirements before contacting a candidate.

## Future Enhancements

- Integration with ATS systems
- Advanced candidate scoring
- Video interview capabilities
- Skills assessment integration
- Multi-language support
