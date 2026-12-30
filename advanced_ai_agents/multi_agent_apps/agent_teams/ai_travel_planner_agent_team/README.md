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

## Offline persistence checks

From this project's `backend` directory, run the database lifecycle and saved-plan
replacement regressions without provider credentials or a running PostgreSQL server:

```bash
uv run --no-project --with 'sqlalchemy[asyncio]>=2.0.41' --with aiosqlite \
  --with 'cuid2>=2.0.1' --with 'loguru>=0.7.3' --with 'pydantic>=2.11.5' \
  python -m unittest -v test_db_lifecycle test_trip_plan_replacement
```

The replacement tests run the actual generation service and repository against a
temporary SQLite database. Research and model responses are fixed offline inputs.
They check that serialization errors or a rejected replacement insert preserve a
previously saved itinerary, while a successful replacement leaves one new output
and does not change other trips. The previous itinerary is replaced in the same
transaction that inserts the new one.

`test_plan_attempts` covers concurrent triggers and retries for one trip. A new
trigger cancels the running job for that trip and waits for it to stop before it
starts, so one trip has at most one active job per backend process.

Accepting a trigger inserts its plan task and resets the trip's status (clearing
the previous error and completion time) in one transaction that holds a per-trip
lock: the trip row and its status row. Every status and itinerary write carries
its plan task id, takes the same lock and is refused once a newer task exists,
so a stale run (another worker, or a job that ignored cancellation) cannot
overwrite a newer itinerary or mark a successful retry as failed. The client
never sets a trip to processing itself. When the backend does not accept a
submit or retry, the client takes the same lock and records the failed start
only if no newer attempt was accepted meanwhile, the newest attempt is not still
queued or running, and the trip has no completed plan
(`client/test/plan-attempts.test.mjs`). A retry from a second tab that is
rejected therefore leaves the plan the first tab is generating alone.

The tests use SQLite, which has no row locks; their engine starts every
transaction with `BEGIN IMMEDIATE` so concurrent writers queue as they do behind
the row locks on PostgreSQL, and the tests check the `FOR UPDATE` statements the
repository sends to PostgreSQL.
If a retry cancels a query mid-read, the test engine rolls back the interrupted
transaction before closing its connection. SQLite's write-ahead log lets the
next writer commit while the old read cursor is still alive.

```bash
uv run --frozen --python 3.12 --with pytest --with aiosqlite python -m pytest -v test_plan_attempts.py
```

## Private plans

Set the same random BACKEND_API_SECRET in backend/.env and client/.env.local. Use a fresh value from `openssl rand -hex 32`. Also set BETTER_AUTH_SECRET in client/.env.local only, to a separately generated value from `openssl rand -base64 32`: it signs sign-in sessions, and without it the pinned Better Auth release would sign them with a default published in its source. In production the client rejects a missing, short (under 32 characters), default or reused value, so sign-in fails until one is set. Set BACKEND_API_URL to the private backend origin (local port 8000). The client uses a signed-in session. Previously unowned plans remain inaccessible until an administrator verifies ownership and assigns their userId. The Docker helper builds locally only. Bind published ports to loopback.
