import { useEffect, useMemo, useState } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

const WS_URL = import.meta.env.VITE_GRID_WS_URL ?? 'ws://localhost:8000/ws';
const EMPTY_STATE = {
  telemetry: {},
  history: [],
  logs: [],
  predictedWatts5m: 0,
  savingsKwh: 0,
  lastCommand: 'NONE',
  criticalLimitWatts: 2000,
  controlThresholdWatts: 1600,
};

function formatTime(value) {
  if (!value) return '--:--';
  return new Intl.DateTimeFormat(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(new Date(value));
}

function GridGauge({ watts, limit }) {
  const safeWatts = Number(watts || 0);
  const percentage = Math.min(100, Math.round((safeWatts / limit) * 100));
  const gaugeData = [
    { name: 'Load', value: percentage },
    { name: 'Headroom', value: 100 - percentage },
  ];
  const status = percentage >= 100 ? 'Critical' : percentage >= 80 ? 'Watch' : 'Healthy';

  return (
    <section className="card gauge-card">
      <div className="card-heading">
        <p>Live Grid Load</p>
        <span className={`status ${status.toLowerCase()}`}>{status}</span>
      </div>
      <ResponsiveContainer width="100%" height={230}>
        <PieChart>
          <Pie
            data={gaugeData}
            dataKey="value"
            startAngle={180}
            endAngle={0}
            innerRadius="72%"
            outerRadius="100%"
            paddingAngle={2}
          >
            <Cell fill={percentage >= 80 ? '#f59e0b' : '#22c55e'} />
            <Cell fill="#1f2937" />
          </Pie>
        </PieChart>
      </ResponsiveContainer>
      <div className="gauge-readout">
        <strong>{safeWatts.toFixed(0)}W</strong>
        <span>{percentage}% of {limit}W capacity</span>
      </div>
    </section>
  );
}

export default function App() {
  const [gridState, setGridState] = useState(EMPTY_STATE);
  const [connectionStatus, setConnectionStatus] = useState('Connecting');

  useEffect(() => {
    const socket = new WebSocket(WS_URL);
    socket.addEventListener('open', () => setConnectionStatus('Live'));
    socket.addEventListener('message', (event) => {
      setGridState(JSON.parse(event.data));
    });
    socket.addEventListener('close', () => setConnectionStatus('Offline'));
    socket.addEventListener('error', () => setConnectionStatus('Error'));
    return () => socket.close();
  }, []);

  const chartData = useMemo(
    () => gridState.history.map((point) => ({
      time: formatTime(point.time),
      totalWatts: point.totalWatts,
      homeA: point.homeA,
      homeB: point.homeB,
      chargingStation: point.chargingStation,
    })),
    [gridState.history],
  );

  const telemetry = gridState.telemetry ?? {};

  return (
    <main className="dashboard-shell">
      <header className="hero">
        <div>
          <p className="eyebrow">Santa Cruz, Goa Prototype</p>
          <h1>Eco-Smart IoT Grid Health</h1>
          <p className="subtitle">
            MQTT telemetry, Python prediction, and real-time load shedding for a smarter local grid.
          </p>
        </div>
        <div className={`connection ${connectionStatus.toLowerCase()}`}>{connectionStatus}</div>
      </header>

      <section className="grid">
        <GridGauge watts={telemetry.totalWatts} limit={gridState.criticalLimitWatts} />

        <section className="card savings-card">
          <div className="card-heading">
            <p>Savings Tracker</p>
            <span>AI intervention</span>
          </div>
          <strong>{Number(gridState.savingsKwh || 0).toFixed(4)} kWh</strong>
          <p>Energy avoided by dimming or turning off Home B non-essential load.</p>
          <div className="metric-row">
            <span>Predicted 5 min load</span>
            <b>{Number(gridState.predictedWatts5m || 0).toFixed(0)}W</b>
          </div>
          <div className="metric-row">
            <span>Last command</span>
            <b>{gridState.lastCommand}</b>
          </div>
        </section>

        <section className="card lane-card">
          <div className="card-heading">
            <p>Lane Consumption</p>
            <span>{telemetry.homeBMode ?? 'NORMAL'}</span>
          </div>
          <div className="lane"><span>Home A</span><b>{telemetry.homeA ?? 0}W</b></div>
          <div className="lane"><span>Home B</span><b>{telemetry.homeB ?? 0}W</b></div>
          <div className="lane"><span>EV Charging</span><b>{telemetry.chargingStation ?? 0}W</b></div>
          <div className="threshold">AI acts at {gridState.controlThresholdWatts}W</div>
        </section>
      </section>

      <section className="card chart-card">
        <div className="card-heading">
          <p>Real-Time Load Trend</p>
          <span>Last {chartData.length} telemetry points</span>
        </div>
        <ResponsiveContainer width="100%" height={300}>
          <AreaChart data={chartData} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="loadGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.8} />
                <stop offset="95%" stopColor="#38bdf8" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#223047" />
            <XAxis dataKey="time" stroke="#94a3b8" minTickGap={32} />
            <YAxis stroke="#94a3b8" />
            <Tooltip contentStyle={{ background: '#0f172a', border: '1px solid #334155' }} />
            <Area type="monotone" dataKey="totalWatts" stroke="#38bdf8" fill="url(#loadGradient)" strokeWidth={3} />
          </AreaChart>
        </ResponsiveContainer>
      </section>

      <section className="card logs-card">
        <div className="card-heading">
          <p>Action Logs</p>
          <span>Decision trail</span>
        </div>
        <ul>
          {gridState.logs.map((log) => (
            <li key={`${log.time}-${log.message}`}>
              <time>{formatTime(log.time)}</time>
              <span>{log.message}</span>
            </li>
          ))}
          {gridState.logs.length === 0 && <li>No AI actions yet. Waiting for grid data.</li>}
        </ul>
      </section>
    </main>
  );
}
