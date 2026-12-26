import asyncio
from collections import defaultdict
from fastapi import WebSocket


class MatchHub:
    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, match_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[match_id].add(websocket)

    async def disconnect(self, match_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections[match_id].discard(websocket)
            if not self._connections[match_id]:
                self._connections.pop(match_id, None)

    async def broadcast(self, match_id: str, message: dict) -> None:
        async with self._lock:
            clients = list(self._connections.get(match_id, set()))
        if not clients:
            return
        results = await asyncio.gather(*(client.send_json(message) for client in clients), return_exceptions=True)
        failed = [client for client, result in zip(clients, results) if isinstance(result, Exception)]
        if failed:
            async with self._lock:
                for client in failed:
                    self._connections[match_id].discard(client)


hub = MatchHub()
