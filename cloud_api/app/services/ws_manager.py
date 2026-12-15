from collections import defaultdict
from typing import Dict, Set
from fastapi import WebSocket


class AlertConnectionManager:
    """Quản lý kết nối WebSocket theo user_id để đẩy cảnh báo real-time tới Desktop/Android App."""

    def __init__(self):
        self.connections: Dict[str, Set[WebSocket]] = defaultdict(set)

    async def connect(self, user_id: str, websocket: WebSocket):
        await websocket.accept()
        self.connections[user_id].add(websocket)

    def disconnect(self, user_id: str, websocket: WebSocket):
        self.connections[user_id].discard(websocket)
        if not self.connections[user_id]:
            self.connections.pop(user_id, None)

    async def broadcast_to_user(self, user_id: str, payload: dict):
        sockets = list(self.connections.get(user_id, set()))
        for ws in sockets:
            try:
                await ws.send_json(payload)
            except Exception:
                self.disconnect(user_id, ws)


alert_ws_manager = AlertConnectionManager()
