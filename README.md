# Eco-Smart IoT System

A prototype **Smart Energy Grid manager** that demonstrates how embedded hardware, real-time messaging, lightweight AI, and a modern dashboard can work together to reduce local overloads before they become outages.

The project models a neighborhood node in **Santa Cruz, Goa** with three simulated consumption lanes:

- **Home A**: essential residential load
- **Home B**: residential load with non-essential lights that can be dimmed
- **Charging Station**: variable EV charging demand

When the node approaches overload, a Python Decision Agent predicts near-future demand and sends MQTT control commands back to the ESP32 simulator.

## Why This Matters

Local power instability often happens when many homes and high-demand devices draw power at the same time. Traditional monitoring reacts after the grid is already stressed. This prototype shows a smarter approach:

1. **Sense** live lane-by-lane load at the edge.
2. **Stream** telemetry through MQTT instead of slow polling.
3. **Predict** the next load spike from recent history.
4. **Act** on controllable non-essential demand before the critical limit is crossed.
5. **Visualize** decisions for operators, citizens, and hackathon judges.

The result is a practical demonstration of smart-grid demand response: small, automated adjustments such as dimming extra lights can protect the whole local feeder.

## Architecture

```text
ESP32 / Arduino Simulator
  ├─ publishes telemetry: eco-grid/santa-cruz/node-01/telemetry
  ├─ publishes overload alerts: eco-grid/santa-cruz/node-01/alerts
  └─ receives commands: eco-grid/santa-cruz/node-01/commands
          │
          ▼
MQTT Broker, for example Mosquitto
          │
          ▼
Python AI Decision Agent
  ├─ subscribes to telemetry and alerts
  ├─ uses Linear Regression on the last 30 minutes of readings
  ├─ predicts the next 5 minutes of total wattage
  ├─ sends DIM_HOME_B or RESTORE_HOME_B commands
  └─ exposes FastAPI REST and WebSocket endpoints
          │
          ▼
React Dashboard
  ├─ live grid-load gauge
  ├─ real-time trend chart
  ├─ AI action logs
  └─ savings tracker
```

## Repository Layout

```text
firmware/esp32_grid_simulator/esp32_grid_simulator.ino  # ESP32 MQTT simulator
ai_agent/decision_agent.py                              # Python AI + WebSocket API
ai_agent/requirements.txt                               # Python dependencies
dashboard/                                              # React + Recharts frontend
```

## Phase 1: IoT Sensor Simulation

The ESP32 sketch simulates realistic lane loads every 5 seconds:

| Lane | Simulated range |
| --- | --- |
| Home A | 350W to 900W |
| Home B | 250W to 700W before control |
| Charging Station | 500W to 1400W |

If total wattage exceeds the default **2000W critical limit**, the device publishes an `OVERLOAD` alert. It also listens for these MQTT commands:

- `DIM_HOME_B`: reduce Home B to 50% of its simulated raw load
- `TURN_OFF_HOME_B`: remove Home B controllable load
- `RESTORE_HOME_B`: return Home B to normal

### Flashing the ESP32

1. Open `firmware/esp32_grid_simulator/esp32_grid_simulator.ino` in Arduino IDE.
2. Install the **PubSubClient** library.
3. Set your Wi-Fi and MQTT broker values:
   - `WIFI_SSID`
   - `WIFI_PASSWORD`
   - `MQTT_BROKER`
4. Select an ESP32 board and upload.

## Phase 2: AI Decision Agent

The Python agent is the brain of the prototype. It subscribes to the ESP32 telemetry topic, keeps a rolling history, trains a small Scikit-learn `LinearRegression` model, predicts the load 5 minutes ahead, and publishes control commands when the current or predicted load reaches **80% capacity**.

### Run the agent

```bash
cd ai_agent
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
MQTT_HOST=localhost uvicorn decision_agent:app --host 0.0.0.0 --port 8000
```

Useful environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `MQTT_HOST` | `localhost` | MQTT broker hostname |
| `MQTT_PORT` | `1883` | MQTT broker port |
| `CRITICAL_LIMIT_WATTS` | `2000` | feeder capacity used for AI thresholds |
| `CONTROL_THRESHOLD_RATIO` | `0.80` | load ratio that triggers control |

## Phase 3: Expert Dashboard

The dashboard is a Vite React app using Recharts. It connects to the Python agent WebSocket at `ws://localhost:8000/ws` by default.

### Run the dashboard

```bash
cd dashboard
npm install
npm run dev
```

To connect to a different agent URL:

```bash
VITE_GRID_WS_URL=ws://192.168.1.20:8000/ws npm run dev
```

Dashboard widgets:

- **Live Grid Load**: current wattage as a real-time capacity gauge
- **Real-Time Load Trend**: recent MQTT telemetry plotted over time
- **Action Logs**: explainable AI decisions such as dimming Home B
- **Savings Tracker**: estimated kWh saved from interventions

## Phase 4: Scaling to a Ward in Santa Cruz, Goa

A ward-level deployment can reuse this same pattern:

1. **Multiple nodes**: install one ESP32/energy-meter node per feeder, street transformer, apartment block, or EV charging point.
2. **Topic hierarchy**: publish telemetry under ward-aware MQTT topics such as `eco-grid/santa-cruz/ward-03/node-07/telemetry`.
3. **Local broker first**: run Mosquitto on a ward office gateway or edge server so the system keeps working during internet outages.
4. **Decision tiers**: keep immediate dim/off decisions at the edge, then send aggregated data to a municipal dashboard for planning.
5. **Fair demand response**: rotate non-essential load shedding so no single home or shop is always affected.
6. **Public transparency**: show energy saved, overloads prevented, and emissions avoided on a community dashboard.

This makes the prototype more than a generic IoT demo. It becomes a locally relevant smart-grid blueprint for reducing stress on Goa's distribution infrastructure.

## Demo Flow

1. Start an MQTT broker, for example Mosquitto.
2. Flash or simulate the ESP32 sketch.
3. Run the Python Decision Agent.
4. Run the React dashboard.
5. Watch the load rise. When current or predicted load reaches 80% of capacity, the agent publishes `DIM_HOME_B` and logs the intervention.
6. The ESP32 applies the command and reports saved watts in subsequent telemetry.

## Why This Is Expert Level

- **Hardware-software integration**: bridges microcontroller code, MQTT topics, Python services, and a browser UI.
- **Real-time data streaming**: uses MQTT and WebSockets rather than basic HTTP polling.
- **AI-assisted control**: applies a lightweight predictive model that can run on ordinary hardware.
- **Local impact**: frames the project around practical energy resilience for Santa Cruz, Goa.
- **Judging value**: clearly demonstrates sensing, prediction, action, and operator visibility in one system.

## Safety Note

This is a prototype. Do not connect it directly to mains loads without certified metering hardware, relays/contactors rated for the current, isolation, fuses, and professional electrical review.
