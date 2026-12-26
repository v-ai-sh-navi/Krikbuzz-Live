# Krikbuzz Live architecture

## Realtime delivery and replay
- The simulator persists each delivery with an increasing sequence number per match.
- Persistence and publication are serialized with a per-match hub lock.
- A reconnecting client sends its last processed sequence in /ws?matchId=demo&since=<seq>.
- The WebSocket handler holds the same lock while it reads and sends all missed balls in sequence, then registers the client.
- The browser ignores duplicate or old sequence numbers defensively.

The current hub is single-process. Multi-instance deployment requires Redis Pub/Sub and a durable outbox or equivalent publish-after-commit strategy.

## Predictions
One prediction per fan, innings and over is enforced by a database unique constraint. Predictions are rejected once any delivery for that over exists. When the sixth legal delivery completes an over, the simulator totals runs including extras and scores predictions: 10 for an exact bucket, 3 for an adjacent bucket, otherwise 0.

## AI grounding and moderation
- Commentary is requested asynchronously after a delivery has been broadcast and is based only on delivery fields.
- Ask the Match receives database-derived score and top-scorer context. The prompt forbids unsupported answers.
- Chat uses an AI moderation prompt when GROQ_API_KEY is configured. A conservative local fallback is used without a key.

## Docker
Run docker compose up --build and open http://localhost:3000. This starts PostgreSQL, FastAPI and the built React app served by Nginx.

The in-memory WebSocket hub is not a horizontally scaled production design. Do not claim 100,000-user scale without Redis, load tests and operational safeguards.
