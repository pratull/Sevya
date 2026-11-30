from collections import defaultdict

from fastapi import WebSocket


class LocationConnectionManager:
    """
    In-memory per-booking WebSocket connection manager.
    Can be swapped with Redis Pub/Sub when scaling to multiple backend workers.
    """

    def __init__(self) -> None:
        self._booking_viewers: dict[str, set[WebSocket]] = defaultdict(set)

    async def subscribe_viewer(self, booking_id: str, websocket: WebSocket) -> None:
        self._booking_viewers[booking_id].add(websocket)

    def unsubscribe_viewer(self, booking_id: str, websocket: WebSocket) -> None:
        viewers = self._booking_viewers.get(booking_id)
        if viewers:
            viewers.discard(websocket)
            if not viewers:
                self._booking_viewers.pop(booking_id, None)

    async def broadcast_to_booking(self, booking_id: str, message: dict) -> None:
        viewers = list(self._booking_viewers.get(booking_id, set()))
        for ws in viewers:
            try:
                await ws.send_json(message)
            except Exception:
                self.unsubscribe_viewer(booking_id, ws)


location_ws_manager = LocationConnectionManager()
