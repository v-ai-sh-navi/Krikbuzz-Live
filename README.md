# Krikbuzz Live

A mobile-first cricket match centre built for the India AI Open Full Stack Developer challenge.

**Live frontend:** https://krikbuzz-live-nine-iota.vercel.app  
**Backend API:** https://krikbuzz-live-wdvv.onrender.com  
**Repository:** https://github.com/v-ai-sh-navi/Krikbuzz-Live

## Features and implementation status

| Feature | Status | Notes |
|---|---|---|
| Current match listing | Implemented | Retrieved from CricketData API. |
| Match score summaries | Implemented | Provider score data shown for selected matches. |
| Real ball-by-ball (BBB) | Not available from current provider response | The ball-by-ball panel therefore uses the clearly labelled demo simulator. Demo deliveries are not real match events. |
| Demo ball-by-ball feed | Implemented | Simulated deliveries are broadcast over WebSockets. |
| Fan signup and login | Implemented | JWT bearer authentication; fan accounts can be created in the app. |
| Predictions and leaderboard | Implemented for demo match | Predictions are scored against simulated demo deliveries. |
| Fan chat | Implemented for demo match | Authenticated posting, rate limiting and moderation. |
| Ask the match | Implemented for demo match | Answers are grounded in stored demo match data. |
| Admin controls | Implemented | Admin account is provisioned using backend environment variables. |
| AI-assisted commentary | Optional | Groq is used when configured; deterministic fallback commentary is available. |

**Important scope note:** Real match selection and score summaries are separate from the interactive demo match. Predictions, leaderboard, chat, Ask the Match and admin simulator operate on the internal `demo` match.

## Technology stack

- Frontend: React 18, Vite and Lucide React
- Backend: Python, FastAPI and SQLAlchemy
- Database: PostgreSQL in hosted deployment; SQLite can be used for local development
- Authentication: JWT bearer tokens and PBKDF2-SHA256 password hashing
- Realtime: WebSockets with per-match sequence numbers and reconnect replay
- External cricket data: CricketData (CricAPI) current-match and match-info endpoints
- Optional AI provider: Groq Chat Completions API
- Deployment: Vercel (frontend) and Render (backend/database)

## Local setup

### 1. Backend

Use Python 3.12 or another version supported by the dependencies.

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment:

**Windows PowerShell**
```powershell
.venv\Scripts\Activate.ps1
```

**macOS/Linux**
```bash
source .venv/bin/activate
```

Install dependencies and create your local environment file:

```bash
pip install -r requirements.txt
cp .env.example .env
```

On Windows, copy the file with `copy .env.example .env` if `cp` is unavailable. Edit `.env` and set a unique `JWT_SECRET`. Add `CRICKET_API_KEY` for current match data. Add `GROQ_API_KEY` to enable Groq-backed AI features. Keep all real keys private.

Start the API:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 2. Frontend

Open a second terminal from the repository root:

```bash
cd frontend
npm install
```

For local development, the Vite configuration proxies `/api` and `/ws` to the backend on port 8000 when `VITE_API_URL` is not set.

```bash
npm run dev -- --host 0.0.0.0
```

Open http://localhost:5173.

### 3. Environment variables

The backend template is **`backend/.env.example`**. Copy it to **`backend/.env`** for local development.

| Variable | Purpose |
|---|---|
| `APP_NAME` | Application display name |
| `ENVIRONMENT` | Runtime environment |
| `DATABASE_URL` | SQLAlchemy database connection URL |
| `JWT_SECRET` | Secret used to sign access tokens; replace the template value |
| `JWT_ALGORITHM` | JWT signing algorithm (default `HS256`) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Token lifetime |
| `ADMIN_EMAIL` | Optional email for the admin account provisioned at startup |
| `ADMIN_PASSWORD` | Optional password for that admin account |
| `CRICKET_API_KEY` | CricketData API key for match listings and score summaries |
| `GROQ_API_KEY` | Optional Groq API key for AI-assisted features |
| `GROQ_MODEL` | Groq model name |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins |
| `SIMULATOR_INTERVAL_SECONDS` | Demo simulator delivery interval |

The frontend uses `VITE_API_URL` at build time. Set it to the backend base URL for hosted deployment.

Never commit `.env` files, real API keys, passwords, JWT secrets or database credentials.

## Test accounts and login

- There are no hard-coded public test credentials in the repository.
- Create a fan account using the **Create account** option in the deployed application.
- To provision an administrator, set `ADMIN_EMAIL` and `ADMIN_PASSWORD` as backend environment variables before the backend startup. Use private credentials and do not publish them in this README.
- The administrator account is created at startup only when the configured email does not already exist.

## Deployment

### Frontend — Vercel

- Repository: `v-ai-sh-navi/Krikbuzz-Live`
- Root directory: `frontend`
- Framework preset: Vite
- Build command: `npm run build`
- Output directory: `dist`
- Environment variable: `VITE_API_URL=https://krikbuzz-live-wdvv.onrender.com`

### Backend — Render

- Deploy the backend using `backend/Dockerfile` and the `backend` build context.
- Configure the required environment variables in Render, including `DATABASE_URL`, `JWT_SECRET`, `CRICKET_API_KEY` and `CORS_ORIGINS`.
- Include the Vercel frontend origin in `CORS_ORIGINS`, for example `https://krikbuzz-live-nine-iota.vercel.app`.
- Keep provider keys and credentials in the hosting provider's environment settings, not in Git.

## API endpoints

The implemented HTTP and WebSocket routes are:

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Health check |
| POST | `/api/auth/signup` | Create a fan account |
| POST | `/api/auth/login` | Log in and receive a JWT |
| GET | `/api/cricket/matches` | Fetch current matches from CricketData |
| GET | `/api/cricket/matches/{provider_match_id}` | Fetch provider match details |
| GET | `/api/matches` | List internal application matches |
| GET | `/api/matches/{match_id}/balls?since={seq}` | Replay stored deliveries after a sequence |
| GET | `/api/matches/{match_id}/score` | Get internal match score |
| GET | `/api/matches/{match_id}/chat` | Get chat history |
| POST | `/api/matches/{match_id}/chat` | Post a moderated chat message |
| POST | `/api/matches/{match_id}/predictions` | Submit a prediction |
| GET | `/api/matches/{match_id}/predictions/me` | Get the current user's predictions |
| GET | `/api/matches/{match_id}/leaderboard` | Get prediction leaderboard |
| POST | `/api/matches/{match_id}/ask` | Ask a question about stored match data |
| POST | `/api/matches/{match_id}/simulate` | Admin: add one demo delivery |
| POST | `/api/admin/matches/{match_id}/stop` | Admin: pause a match |
| POST | `/api/admin/matches/{match_id}/resume` | Admin: resume a match |
| POST | `/api/admin/matches/{match_id}/reset` | Admin: reset demo match activity |
| WS | `/ws?matchId=demo&since={seq}` | Realtime delivery and event stream |

## AI usage log

| Area | AI usage | Grounding / fallback |
|---|---|---|
| Demo delivery commentary | Optional Groq model generates a concise line from the simulated delivery facts | Local deterministic commentary is used if Groq is not configured or unavailable. |
| Ask the match | Optional Groq model rewrites verified facts from the internal demo match context | The application first checks supported questions and constructs facts from stored score and batter data; unsupported questions receive a limitation response. |
| Fan chat moderation | Optional Groq moderation decision after a deterministic blocked-term pre-filter | If Groq is unavailable, the deterministic pre-filter is used and other messages are allowed. |
| Real match data | Not AI-generated | Match listings and score summaries come from the CricketData API. |

AI-generated text is not used to invent real ball-by-ball events. The demo simulator remains separate from the provider's real match score data.

## Architecture and trade-offs

See [ARCHITECTURE.md](ARCHITECTURE.md) for the component flow, data model, realtime event path and known trade-offs.

Key trade-offs:
- The realtime WebSocket hub is single-process. Multi-instance fan-out would require a shared broker such as Redis Pub/Sub.
- The current cricket provider integration exposes current-match summaries and match-info scores, not the required real BBB feed for the selected matches. The app labels the simulated feed as demo data instead of presenting it as live match commentary.
- Prediction, leaderboard, chat and Ask the Match features are scoped to the internal demo match rather than being synchronized to each selected provider match.

## Docker Compose

At the repository root, configure the variables used by `docker-compose.yml` and run:

```bash
docker compose up --build
```

The Compose setup starts PostgreSQL, FastAPI and the React frontend served by Nginx. Open http://localhost:3000.

## Security and limitations

- Use strong, unique deployment secrets. Do not commit real credentials.
- JWT bearer authentication protects fan and admin actions; admin endpoints require the admin role.
- Chat has server-side rate limiting and moderation.
- The WebSocket hub is single-process; horizontal fan-out across multiple API instances is not implemented.
- No load-test result or multi-client capacity claim is made in this README.
