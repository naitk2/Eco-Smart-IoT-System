"""Eco-Smart IoT System Decision Agent.

Subscribes to ESP32 MQTT telemetry, predicts short-term load with linear
regression, publishes load-shedding commands, and streams dashboard state over
WebSockets.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import numpy as np
import paho.mqtt.client as mqtt
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sklearn.linear_model import LinearRegression

MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_TELEMETRY_TOPIC = os.getenv(
    "MQTT_TELEMETRY_TOPIC", "eco-grid/santa-cruz/node-01/telemetry"
)
MQTT_ALERT_TOPIC = os.getenv("MQTT_ALERT_TOPIC", "eco-grid/santa-cruz/node-01/alerts")
MQTT_COMMAND_TOPIC = os.getenv(
    "MQTT_COMMAND_TOPIC", "eco-grid/santa-cruz/node-01/commands"
)
CRITICAL_LIMIT_WATTS = int(os.getenv("CRITICAL_LIMIT_WATTS", "2000"))
CONTROL_THRESHOLD_RATIO = float(os.getenv("CONTROL_THRESHOLD_RATIO", "0.80"))
PREDICTION_WINDOW_SECONDS = 5 * 60
HISTORY_WINDOW_SECONDS = 30 * 60
COMMAND_COOLDOWN_SECONDS = 90
RESTORE_THRESHOLD_RATIO = 0.62


@dataclass
class GridState:
    telemetry: dict[str, Any] = field(default_factory=dict)
    history: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=720))
    logs: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=50))
    predicted_watts_5m: float = 0.0
    savings_kwh: float = 0.0
    last_command: str = "NONE"
    last_command_at: float = 0.0


state = GridState()
state_lock = threading.Lock()
event_loop: asyncio.AbstractEventLoop | None = None

app = FastAPI(title="Eco-Smart IoT Decision Agent", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class WebSocketHub:
    def __init__(self) -> None:
        self.connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.connections.add(websocket)
        await websocket.send_json(snapshot_state())

    def disconnect(self, websocket: WebSocket) -> None:
        self.connections.discard(websocket)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        stale_connections: list[WebSocket] = []
        for websocket in self.connections:
            try:
                await websocket.send_json(payload)
            except RuntimeError:
                stale_connections.append(websocket)
        for websocket in stale_connections:
            self.disconnect(websocket)


hub = WebSocketHub()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def log_action(message: str, action_type: str = "AI_ACTION") -> None:
    with state_lock:
        state.logs.appendleft(
            {"time": utc_now_iso(), "type": action_type, "message": message}
        )


def snapshot_state() -> dict[str, Any]:
    with state_lock:
        return {
            "telemetry": state.telemetry,
            "history": list(state.history)[-120:],
            "logs": list(state.logs),
            "predictedWatts5m": round(state.predicted_watts_5m, 2),
            "savingsKwh": round(state.savings_kwh, 5),
            "lastCommand": state.last_command,
            "criticalLimitWatts": CRITICAL_LIMIT_WATTS,
            "controlThresholdWatts": round(CRITICAL_LIMIT_WATTS * CONTROL_THRESHOLD_RATIO),
        }


def schedule_dashboard_broadcast() -> None:
    if event_loop and event_loop.is_running():
        asyncio.run_coroutine_threadsafe(hub.broadcast(snapshot_state()), event_loop)


def predict_next_load(history: list[dict[str, Any]], now_ts: float) -> float:
    recent_points = [
        point
        for point in history
        if now_ts - float(point["epochSeconds"]) <= HISTORY_WINDOW_SECONDS
    ]
    if len(recent_points) < 3:
        return float(recent_points[-1]["totalWatts"]) if recent_points else 0.0

    first_ts = float(recent_points[0]["epochSeconds"])
    x_values = np.array(
        [[float(point["epochSeconds"]) - first_ts] for point in recent_points], dtype=float
    )
    y_values = np.array([float(point["totalWatts"]) for point in recent_points], dtype=float)

    model = LinearRegression()
    model.fit(x_values, y_values)
    prediction_x = np.array([[now_ts - first_ts + PREDICTION_WINDOW_SECONDS]], dtype=float)
    return max(0.0, float(model.predict(prediction_x)[0]))


def publish_command(client: mqtt.Client, command: str, reason: str) -> None:
    payload = json.dumps({"command": command, "reason": reason, "time": utc_now_iso()})
    client.publish(MQTT_COMMAND_TOPIC, payload=payload, qos=1, retain=False)
    with state_lock:
        state.last_command = command
        state.last_command_at = datetime.now(timezone.utc).timestamp()
    log_action(reason)


def maybe_control_load(client: mqtt.Client, current_watts: float, predicted_watts: float) -> None:
    now_ts = datetime.now(timezone.utc).timestamp()
    threshold_watts = CRITICAL_LIMIT_WATTS * CONTROL_THRESHOLD_RATIO
    restore_watts = CRITICAL_LIMIT_WATTS * RESTORE_THRESHOLD_RATIO

    with state_lock:
        cooldown_active = now_ts - state.last_command_at < COMMAND_COOLDOWN_SECONDS
        last_command = state.last_command

    if cooldown_active:
        return

    if max(current_watts, predicted_watts) >= threshold_watts and last_command != "DIM_HOME_B":
        publish_command(
            client,
            "DIM_HOME_B",
            f"Dimmed Home B to prevent surge: current={current_watts:.0f}W, predicted_5m={predicted_watts:.0f}W.",
        )
    elif current_watts <= restore_watts and predicted_watts <= restore_watts and last_command != "RESTORE_HOME_B":
        publish_command(
            client,
            "RESTORE_HOME_B",
            f"Restored Home B after grid stabilized: current={current_watts:.0f}W, predicted_5m={predicted_watts:.0f}W.",
        )


def on_connect(client: mqtt.Client, _userdata: Any, _flags: dict[str, Any], reason_code: int, _properties: Any = None) -> None:
    print(f"Connected to MQTT broker with reason code {reason_code}")
    client.subscribe([(MQTT_TELEMETRY_TOPIC, 0), (MQTT_ALERT_TOPIC, 0)])
    log_action("Decision Agent connected to MQTT broker.", "SYSTEM")
    schedule_dashboard_broadcast()


def on_message(client: mqtt.Client, _userdata: Any, message: mqtt.MQTTMessage) -> None:
    try:
        payload = json.loads(message.payload.decode("utf-8"))
    except json.JSONDecodeError:
        log_action(f"Ignored non-JSON MQTT payload on {message.topic}.", "WARN")
        return

    if message.topic == MQTT_ALERT_TOPIC:
        log_action(payload.get("message", "ESP32 alert received"), payload.get("level", "ALERT"))
        schedule_dashboard_broadcast()
        return

    now_ts = datetime.now(timezone.utc).timestamp()
    total_watts = float(payload.get("totalWatts", 0))
    saved_watts = float(payload.get("savedWatts", 0))
    telemetry_point = {
        **payload,
        "time": utc_now_iso(),
        "epochSeconds": now_ts,
        "totalWatts": total_watts,
    }

    with state_lock:
        previous = state.history[-1] if state.history else None
        if previous:
            elapsed_hours = max(0.0, now_ts - float(previous["epochSeconds"])) / 3600
            state.savings_kwh += (saved_watts / 1000) * elapsed_hours
        state.telemetry = telemetry_point
        state.history.append(telemetry_point)
        history_copy = list(state.history)

    predicted_watts = predict_next_load(history_copy, now_ts)
    with state_lock:
        state.predicted_watts_5m = predicted_watts

    maybe_control_load(client, total_watts, predicted_watts)
    schedule_dashboard_broadcast()


def build_mqtt_client() -> mqtt.Client:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="eco-smart-decision-agent")
    client.on_connect = on_connect
    client.on_message = on_message
    return client


mqtt_client = build_mqtt_client()


@app.on_event("startup")
def start_mqtt() -> None:
    global event_loop
    event_loop = asyncio.get_running_loop()
    mqtt_client.connect(MQTT_HOST, MQTT_PORT, keepalive=60)
    mqtt_client.loop_start()


@app.on_event("shutdown")
def stop_mqtt() -> None:
    mqtt_client.loop_stop()
    mqtt_client.disconnect()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mqttHost": MQTT_HOST}


@app.get("/state")
def get_state() -> dict[str, Any]:
    return snapshot_state()


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await hub.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        hub.disconnect(websocket)
