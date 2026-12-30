# 👨‍⚖️ AI Legal Agent Team

### 🎓 FREE Step-by-Step Tutorial 
**👉 [Click here to follow our complete step-by-step tutorial](https://www.theunwindai.com/p/build-an-ai-legal-team-run-by-ai-agents) and learn how to build this from scratch with detailed code walkthroughs, explanations, and best practices.**

A Streamlit application that simulates a full-service legal team using multiple AI agents to analyze legal documents and provide comprehensive legal insights. Each agent represents a different legal specialist role, from research and contract analysis to strategic planning, working together to provide thorough legal analysis and recommendations.

## Features

- **Specialized Legal AI Agent Team**
  - **Legal Researcher**: Equipped with DuckDuckGo search tool to find and cite relevant legal cases and precedents. Provides detailed research summaries with sources and references specific sections from uploaded documents.
  
  - **Contract Analyst**: Specializes in thorough contract review, identifying key terms, obligations, and potential issues. References specific clauses from documents for detailed analysis.
  
  - **Legal Strategist**: Focuses on developing comprehensive legal strategies, providing actionable recommendations while considering both risks and opportunities.
  
  - **Team Lead**: Coordinates analysis between team members, ensures comprehensive responses, properly sourced recommendations, and references to specific document parts. Acts as an Agent Team coordinator for all three agents.

- **Document Analysis Types**
  - Contract Review - Done by Contract Analyst
  - Legal Research - Done by Legal Researcher
  - Risk Assessment - Done by Legal Strategist, Contract Analyst
  - Compliance Check - Done by Legal Strategist, Legal Researcher, Contract Analyst
  - Custom Queries - Done by Agent Team - Legal Researcher, Legal Strategist, Contract Analyst

## How to Run

1. **Setup Environment**
   ```bash
   # Clone the repository
   git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
   cd awesome-llm-apps/advanced_ai_agents/multi_agent_apps/agent_teams/ai_legal_agent_team
   
   # Install dependencies
   pip install -r requirements.txt
   ```

2. **Configure API Keys**
   - Get OpenAI API key from [OpenAI Platform](https://platform.openai.com)
   - Get Qdrant API key and URL from [Qdrant Cloud](https://cloud.qdrant.io)
   - Optional: set `OPENAI_MODEL` to change the model for the team lead and all three agents (default: `gpt-6.2-sol`)
     ```bash
     export OPENAI_MODEL="gpt-6.2-sol"
     ```

3. **Run the Application**
   ```bash
   streamlit run legal_agent_team.py
   ```
4. **Use the Interface**
   - Enter API credentials
   - Upload a legal document (PDF)
   - Select analysis type
   - Add custom queries if needed
   - View analysis results

## Notes

- Supports PDF documents only
- Uses `gpt-6.2-sol` for analysis through OpenAI's Responses API, which that model needs for tool calling (`gpt-5` shuts down on Dec 11, 2026)
- Uses text-embedding-3-small for embeddings
- Requires stable internet connection
- API usage costs apply

## Tests

The offline tests run the real agent team against a fake OpenAI endpoint and check the model id, the endpoint and the tools on every request. They need no API key or network:

```bash
pip install -r requirements.txt pytest
pytest -v test_openai_model.py test_credential_changes.py
```

`test_credential_changes.py` drives the app through reruns: clearing a credential field disconnects the app, and changing the Qdrant URL or key empties the upload widget so a contract chosen for one cluster is not indexed into another.

### Document storage

Each new index uses a separate Qdrant collection. Reruns can reuse the active document within the same session. Changing sources or starting a new session can leave old collections on the server. Review retention and remove unused collections before storing sensitive documents.
