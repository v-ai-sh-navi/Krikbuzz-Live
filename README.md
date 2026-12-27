# Krikbuzz Live

A mobile-first live cricket match centre built for the India AI Open Full Stack Developer challenge.

**Live application:** https://krikbuzz-live-nine-iota.vercel.app  
**Backend API:** https://krikbuzz-live-wdvv.onrender.com

## Stack

- React + Vite frontend
- FastAPI + Python backend
- SQLAlchemy with SQLite for quick development or PostgreSQL for deployment
- JWT bearer authentication and server-enforced fan/admin roles
- WebSocket delivery feed with per-match sequence numbers and reconnect replay
- CricketData API integration for current match listings and score summaries
- Groq-compatible AI match Q&A and chat moderation
- Dockerfiles and Docker Compose

## Run in GitHub Codespaces

1. Open this repository on GitHub and choose **Code → Codespaces → Create codespace on main**.
2. Wait for the dev container setup to finish. It installs Python dependencies and frontend packages.
3. In the Codespaces terminal, start the backend:

   ```bash
   cd backend
   cp .env.example .env
   # Edit .env and set JWT_SECRET. Set GROQ_API_KEY to enable provider-backed AI.
   source .venv/bin/activate
   uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
   ```

4. Open a second terminal and start the frontend:

   ```bash
   cd frontend
   npm run dev -- --host 0.0.0.0
   ```

5. Open forwarded port **5173**. Vite proxies /api and /ws to the backend on port 8000.

The backend creates a local SQLite database and seeds the demo match with ID `demo`. The simulator emits a delivery about every three seconds.

## Deployment

- **Frontend:** Deployed on Vercel from the `frontend` directory. Build command: `npm run build`; output directory: `dist`.
- **Backend:** Deployed on Render from the `backend` directory using its Dockerfile.
- Configure `VITE_API_URL` on Vercel with the Render backend URL. Configure `CORS_ORIGINS` on Render to include the deployed Vercel frontend origin.
- Set provider keys and other secrets as environment variables in the hosting platform; do not commit them.

## Run with Docker Compose

At the repository root, create a local `.env` from `.env.example`, set a strong `JWT_SECRET`, and optionally set `GROQ_API_KEY`.

```bash
docker compose up --build
```

Open http://localhost:3000. Compose starts PostgreSQL, FastAPI and the React build served by Nginx.

## API contract

- `GET /api/health`
- `POST /api/auth/signup`, `POST /api/auth/login`
- `GET /api/matches`
- `GET /api/matches/{id}/balls?since={seq}`
- `GET /ws?matchId=demo&since={seq}`
- `POST /api/matches/{id}/predictions`
- `GET /api/matches/{id}/leaderboard`
- `POST /api/matches/{id}/chat`
- `POST /api/matches/{id}/ask`
- `POST /api/matches/{id}/simulate` (admin only)

## Important notes and limitations

- The current CricketData provider response did not make real ball-by-ball (BBB) data available for the selected matches. Therefore, the ball-by-ball panel uses the application's clearly labelled demo simulator feed; these deliveries are not real match events.
- Real match listings and score summaries are retrieved separately from CricketData.
- Commentary generation is asynchronous and cannot delay ball publication. Set `GROQ_API_KEY` to use Groq for commentary, Q&A and moderation; without it, local fallbacks keep the demo usable.
- The WebSocket hub is currently single-process. Horizontal fan-out across multiple API instances requires Redis Pub/Sub and a durable publish-after-commit mechanism.
- Before submission, test the live hosted URL, reconnect replay, predictions and rate limits. Do not claim 50-client performance until it has been measured.
- Never commit real API keys, passwords or deployment secrets.
