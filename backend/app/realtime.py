import asyncio
from collections import defaultdict
from fastapi import WebSocket

class MatchHub:
    """Single-process hub. One per-match lock serializes replay, registration and publishing."""
    def __init__(self):
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
    def lock_for(self, match_id: str) -> asyncio.Lock:
        return self._locks[match_id]
    def add_unlocked(self, match_id: str, websocket: WebSocket) -> None:
        self._connections[match_id].add(websocket)
    def remove_unlocked(self, match_id: str, websocket: WebSocket) -> None:
        clients = self._connections.get(match_id)
        if clients is not None:
            clients.discard(websocket)
            if not clients:
                self._connections.pop(match_id, None)
    async def broadcast_unlocked(self, match_id: str, message: dict) -> None:
        clients = list(self._connections.get(match_id, set()))
        results = await asyncio.gather(*(client.send_json(message) for client in clients), return_exceptions=True)
        for client, result in zip(clients, results):
            if isinstance(result, Exception):
                self.remove_unlocked(match_id, client)
    async def broadcast(self, match_id: str, message: dict) -> None:
        async with self.lock_for(match_id):
            await self.broadcast_unlocked(match_id, message)

hub = MatchHub()
