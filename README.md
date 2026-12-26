# Krikbuzz Live

A real-time cricket match centre with a continuously running demo match, ball-by-ball replay, predictions, fan chat, and grounded AI features.

## Architecture

- **Frontend:** React + Vite
- **Backend:** FastAPI + Python
- **Database:** PostgreSQL (Supabase-compatible)
- **Realtime:** FastAPI WebSockets
- **Authentication:** JWT bearer tokens
- **AI:** Groq-compatible chat completions API
- **Deployment:** Vercel (frontend), Render (backend)

## Repository layout

```text
frontend/        React web client
backend/         FastAPI application
docs/            Architecture and API notes
```

## Development

### Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

The API is available at `http://localhost:8000`. Health check: `GET /api/health`.

### Frontend

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

## Important implementation notes

- The demo match has the fixed ID `demo`.
- Every simulated delivery receives a monotonically increasing sequence number.
- WebSocket clients may send `since=<seq>`; the server replays missed deliveries before sending live ones.
- The simulator is server-side and continues independently of browser connections.
- Never commit real API keys or production secrets. Use environment variables.

## Current status

Initial project scaffold. Features will be implemented and tested incrementally against the India AI Open Round 2 contract.
