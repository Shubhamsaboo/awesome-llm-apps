# ✈️ TripCraft AI

**Your journey, perfectly crafted with intelligence.**

Travel planning is overwhelming—juggling dozens of tabs, comparing conflicting info, spending hours just to get started. TripCraft AI makes that disappear. It's a multi-agent AI system that turns simple inputs into complete travel itineraries. Describe your ideal trip, and it handles flights, hotels, activities, and budget automatically.

## 🎯 Goal

Make travel planning effortless and personal. No stress, no endless research—just a plan that feels crafted specifically for you.

---

## ⚙️ How It Works

1. **🎯 Input Your Vision** - Fill out a form with destination, dates, budget, travel style, and preferences
2. **🤖 AI Agents Collaborate** - Specialized agents handle flights, hotels, activities, and budgeting in parallel
3. **🗺️ Get Your Itinerary** - Receive a complete day-by-day plan with bookings, costs, and recommendations

### Key Features
- **Personalized Planning** - Tailored to your travel style and interests
- **Hidden Gems Discovery** - Beyond typical tourist spots using advanced search
- **Smart Optimization** - Balances cost, time, and experience
- **Complete Packages** - Everything from flights to dining recommendations

---

## 🛠️ Tech Stack

**Frontend:** Next.js, React, TypeScript
**Backend:** Python, FastAPI, PostgreSQL
**AI:** Agno (agent coordination), Gemini Helium via OpenRouter (LLM; override with `GEMINI_MODEL` in `backend/.env`), Exa (search), Firecrawl (web scraping)
**APIs:** Google Flights, Kayak

---

## 📸 Visuals

![Image](https://github.com/user-attachments/assets/5fae2938-6d2c-4fc7-86be-d22bb84729a6)
![Image](https://github.com/user-attachments/assets/1bd6e98f-ae32-47be-90a0-23ee6f06c613)
![Image](https://github.com/user-attachments/assets/45db7d19-67ca-4c92-985f-79a7cb976b1c)
![Image](https://github.com/user-attachments/assets/7a06c3de-281d-4820-a517-ea81137289d7)
![Image](https://github.com/user-attachments/assets/523f0d02-8a72-4709-b3d4-5102f1d1b950)
![Image](https://github.com/user-attachments/assets/dbab944a-7678-4eae-9ead-05f15c3de407)

---

## 👥 About

**Built by**: Amit Wani [@mtwn105](https://github.com/mtwn105)

Full-stack developer and software engineer passionate about building intelligent systems that solve real-world problems. TripCraft AI represents the intersection of advanced AI capabilities and practical travel planning needs.

---

## 🎬 Demo Video Link

[https://youtu.be/eTll7EdQyY8](https://youtu.be/eTll7EdQyY8)

---

## 🤖 AI Agents

Six specialized agents work together to create comprehensive travel plans:

1. **🏛️ Destination Explorer** - Researches attractions, landmarks, and experiences
2. **🏨 Hotel Search Agent** - Finds accommodations based on location, budget, and amenities
3. **🍽️ Dining Agent** - Recommends restaurants and culinary experiences
4. **💰 Budget Agent** - Handles cost optimization and financial planning
5. **✈️ Flight Search Agent** - Plans air travel routes and comparisons
6. **📅 Itinerary Specialist** - Creates detailed day-by-day schedules with optimal timing

## Access control

- Every plan route of the web client needs a signed-in user. A plan is stored with the id of
  the user who created it, and only that user can list, open, retry or delete it. Plans saved
  before this rule have no owner and are shown to nobody.
- The backend endpoint `POST /api/plan/trigger` starts a paid agent run, so it accepts only
  the Next.js server. Both example env files ship `BACKEND_API_SECRET` empty: before the
  first run, set the same long random value (for example from `openssl rand -hex 32`) in
  `backend/.env` and in `client/.env.local`. The client sends it in the `X-Backend-Secret`
  header, from the server only. Without it the client saves no plan and answers 503 with a
  message that names the variable, and the backend answers 503 and starts nothing. If the
  two values differ, the backend answers 401 and the plan is shown as failed.
- `python main.py` listens on `127.0.0.1`. Set `HOST=0.0.0.0` to accept connections from
  other machines. The Docker image listens on all interfaces of the container.

## Offline persistence checks

From this project's `backend` directory, run the database lifecycle, saved-plan
replacement and trigger secret regressions without provider credentials or a running
PostgreSQL server:

```bash
uv run --no-project --with 'sqlalchemy[asyncio]>=2.0.41' --with aiosqlite \
  --with 'cuid2>=2.0.1' --with 'loguru>=0.7.3' --with 'pydantic>=2.11.5' \
  --with fastapi --with httpx \
  python -m unittest -v test_db_lifecycle test_trip_plan_replacement test_trigger_auth
```

From the `client` directory, check the session and ownership rules of the plan routes
(Node 22.15 or later, no install and no database needed):

```bash
node --experimental-strip-types --test test/test-plan-routes.mjs
```

The replacement tests run the actual generation service and repository against a
temporary SQLite database. Research and model responses are fixed offline inputs.
They check that serialization errors or a rejected replacement insert preserve a
previously saved itinerary, while a successful replacement leaves one new output
and does not change other trips. The previous itinerary is replaced in the same
transaction that inserts the new one; this does not serialize concurrent requests
for the same trip.
