# AI Health & Fitness Planner Agent 🏋️‍♂️

### 🎓 FREE Step-by-Step Tutorial 
**👉 [Click here to follow our complete step-by-step tutorial](https://www.theunwindai.com/p/build-a-personal-health-and-fitness-ai-agent-using-google-gemini) and learn how to build this from scratch with detailed code walkthroughs, explanations, and best practices.**

The **AI Health & Fitness Planner** is a personalized health and fitness Agent powered by Agno AI Agent framework. This app generates tailored dietary and fitness plans based on user inputs such as age, weight, height, activity level, dietary preferences, and fitness goals.

## Features

- **Health Agent and Fitness Agent**
    - The app has two Agno agents that are specialists in giving Diet advice and Fitness/workout advice respectively.

- **Personalized Dietary Plans**:
  - Generates detailed meal plans (breakfast, lunch, dinner, and snacks).
  - Includes important considerations like hydration, electrolytes, and fiber intake.
  - Supports various dietary preferences like Keto, Vegetarian, Low Carb, etc.

- **Personalized Fitness Plans**:
  - Provides customized exercise routines based on fitness goals.
  - Covers warm-ups, main workouts, and cool-downs.
  - Includes actionable fitness tips and progress tracking advice.

- **Interactive Q&A**: Allows users to ask follow-up questions about their plans.


## Recipes and meal planning

Select **Recipes and meal planning** in the sidebar. Pick a balanced or vegetarian menu, household size, number of days and budget. This sample planner runs locally without API keys. Its shopping list combines the ingredients in the selected meals. Prices and nutrition figures are illustrative.

For the optional recipe chat, set `OPENAI_API_KEY` in your environment or local `.env`. Set `SPOONACULAR_API_KEY` for ingredient search with diet filters and nutrition lookups. Try “Find vegan recipes with tomatoes and chickpeas.” Chat uses OpenAI and may call Spoonacular or DuckDuckGo. The Gemini planner uses a separate key.

## Requirements

The application requires the following Python libraries:

- `agno`
- `google-genai`
- `streamlit`

Ensure these dependencies are installed via the `requirements.txt` file according to their mentioned versions

## How to Run

Follow the steps below to set up and run the application:
For **Health and fitness**, get a [Gemini API key](https://aistudio.google.com/apikey).

1. **Clone the Repository**:
   ```bash
   git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
   cd awesome-llm-apps/advanced_ai_agents/single_agent_apps/ai_health_fitness_agent
   ```

2. **Install the dependencies**
    ```bash
    pip install -r requirements.txt
    ```
   Optionally set `GEMINI_MODEL`; when unset or empty, it defaults to `gemini-helium`.
3. **Run the Streamlit app**
    ```bash
    streamlit run health_agent.py
    ```


