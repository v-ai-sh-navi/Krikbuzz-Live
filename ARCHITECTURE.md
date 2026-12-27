# Krikbuzz Live — Architecture

## High-level component diagram

```mermaid
flowchart LR
    Browser[React + Vite frontend] -->|HTTPS /api| API[FastAPI backend]
    Browser <-->|WebSocket /ws| API
    API --> DB[(PostgreSQL / SQLite)]
    API --> Cricket[CricketData API]
    API -. optional AI requests .-> Groq[Groq Chat Completions]
    API --> Hub[In-process WebSocket hub]
    Hub --> Browser
    Simulator[Demo match simulator] --> DB
    Simulator --> Hub
```

## Runtime responsibilities

- **Frontend:** Renders provider match listings and score summaries, plus the interactive demo match experience. It calls the backend using `VITE_API_URL`.
- **FastAPI:** Exposes authentication, provider data, demo match, prediction, leaderboard, chat, Ask the Match and admin routes.
- **Database:** Stores users, internal matches, demo balls, predictions and chat messages through SQLAlchemy.
- **CricketData:** Supplies current match summaries and match-info score data. The current integration does not expose a real BBB feed for the selected matches.
- **Demo simulator:** Generates synthetic deliveries for the internal `demo` match and persists them before broadcasting events.
- **Groq (optional):** Can generate concise commentary from simulated delivery facts, help phrase answers from verified demo-match facts, and moderate fan chat.

## Realtime event flow

1. The simulator acquires the per-match lock and creates a demo delivery.
2. The delivery is committed to the database.
3. The backend broadcasts the delivery over the in-process WebSocket hub.
4. Commentary is generated asynchronously when Groq is available; a deterministic fallback is used otherwise.
5. The commentary event is broadcast separately.
6. Reconnecting clients can request missed delivery events using the `since` sequence parameter.

## Data model

| Model | Main fields / relationships | Purpose |
|---|---|---|
| User | id, email, name, password_hash, role, created_at | Fan/admin identity and authentication |
| Match | id, title, status, created_at | Internal application match; the seeded interactive match is `demo` |
| Ball | match_id, seq, innings, over_number, ball_in_over, runs, wickets, extras, is_legal, batter, bowler, commentary | Persisted demo delivery and commentary |
| Prediction | match_id, user_id, innings, over_number, bucket, points, scored | Fan prediction and settlement |
| ChatMessage | match_id, user_id, text, created_at | Persisted fan chat |

## Important trade-offs and limitations

- The WebSocket hub and per-match locks are in-process. Multiple backend instances would not share connections or broadcasts; a shared pub/sub layer (for example Redis Pub/Sub) is a future requirement for horizontal scaling.
- Real provider match summaries are not the same as the internal `demo` match. Prediction, leaderboard, chat, Ask the Match and admin simulator routes use the internal demo match.
- Real ball-by-ball data was not available from the current provider response for the selected matches. The UI therefore identifies the synthetic simulator feed as demo data.
- Groq is optional. The backend uses deterministic commentary and fallback behavior when it is not configured or an AI request fails.
- The application has not been represented as load-tested or horizontally scalable.
