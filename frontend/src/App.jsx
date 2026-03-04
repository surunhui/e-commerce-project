import { useEffect, useMemo, useState } from "react";
import { Activity, Database, Download, Gauge, RefreshCw, ServerCog, TriangleAlert } from "lucide-react";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  BarChart,
  Bar,
} from "recharts";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "";
const ADMIN_API_KEY = import.meta.env.VITE_ADMIN_API_KEY || "eops-local-dev";

function authHeaders() {
  return ADMIN_API_KEY ? { "X-API-Key": ADMIN_API_KEY } : {};
}

function StatCard({ title, value, subtitle, icon: Icon }) {
  return (
    <div className="panel p-4">
      <div className="flex items-center justify-between">
        <p className="text-sm text-cyan-100/80">{title}</p>
        <Icon className="h-5 w-5 text-cyan-300" />
      </div>
      <p className="mt-3 text-2xl font-bold">{value}</p>
      <p className="mt-1 text-xs text-cyan-100/70">{subtitle}</p>
    </div>
  );
}

function SectionTitle({ icon: Icon, text, compact = false }) {
  return (
    <div className={`${compact ? "mb-0" : "mb-3"} flex items-center gap-2 text-cyan-200`}>
      <Icon className="h-4 w-4" />
      <h2 className="text-lg font-semibold">{text}</h2>
    </div>
  );
}

export default function App() {
  const [tab, setTab] = useState("overview");
  const [refreshing, setRefreshing] = useState(false);
  const [health, setHealth] = useState(null);
  const [slowApis, setSlowApis] = useState([]);
  const [trends, setTrends] = useState([]);
  const [heatmap, setHeatmap] = useState([]);
  const [latencyResult, setLatencyResult] = useState([]);
  const [conversionResult, setConversionResult] = useState([]);
  const [anomalyResult, setAnomalyResult] = useState([]);
  const [suspiciousResult, setSuspiciousResult] = useState([]);
  const [alertsResult, setAlertsResult] = useState([]);
  const [alertConfig, setAlertConfig] = useState(null);
  const [overviewErrors, setOverviewErrors] = useState([]);
  const [sqlErrors, setSqlErrors] = useState([]);

  useEffect(() => {
    refreshAll();
    const timer = setInterval(() => {
      refreshAll();
    }, 15000);
    return () => clearInterval(timer);
  }, []);

  async function api(path) {
    const res = await fetch(`${API_BASE}${path}`, { headers: authHeaders() });
    if (!res.ok) throw new Error(`API error: ${path}`);
    return res.json();
  }

  async function loadOverview() {
    const [h, s, t, hm, ar] = await Promise.allSettled([
      api("/api/overview/health"),
      api("/api/overview/slow-apis"),
      api("/api/overview/trends/today"),
      api("/api/heatmap"),
      api("/api/alerts/recent?limit=20"),
    ]);
    const errors = [];
    if (h.status === "fulfilled") setHealth(h.value);
    else errors.push("overview/health");
    if (s.status === "fulfilled") setSlowApis(s.value);
    else errors.push("overview/slow-apis");
    if (t.status === "fulfilled") setTrends(t.value);
    else errors.push("overview/trends/today");
    if (hm.status === "fulfilled") setHeatmap(hm.value);
    else errors.push("heatmap");
    if (ar.status === "fulfilled") {
      setAlertsResult(ar.value?.events || []);
      setAlertConfig(ar.value?.config || null);
    } else {
      errors.push("alerts/recent");
    }
    setOverviewErrors(errors);
  }

  async function loadSqlLab() {
    const [a, c, m, s] = await Promise.allSettled([
      api("/api/sql-lab/latency-analysis"),
      api("/api/sql-lab/conversion-rate"),
      api("/api/sql-lab/anomaly-monitor"),
      api("/api/sql-lab/suspicious-accounts?lookback_hours=24&window_minutes=30&min_total_amount=10000&min_nodes=2"),
    ]);
    const errors = [];
    if (a.status === "fulfilled") setLatencyResult(a.value);
    else errors.push("sql-lab/latency-analysis");
    if (c.status === "fulfilled") setConversionResult(c.value);
    else errors.push("sql-lab/conversion-rate");
    if (m.status === "fulfilled") setAnomalyResult(m.value);
    else errors.push("sql-lab/anomaly-monitor");
    if (s.status === "fulfilled") setSuspiciousResult(s.value);
    else errors.push("sql-lab/suspicious-accounts");
    setSqlErrors(errors);
  }

  async function refreshAll() {
    setRefreshing(true);
    try {
      await Promise.all([loadOverview(), loadSqlLab()]);
    } finally {
      setRefreshing(false);
    }
  }

  async function exportExcel() {
    const res = await fetch(`${API_BASE}/api/export/anomalies`, { headers: authHeaders() });
    const blob = await res.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "anomaly_logs.xlsx";
    a.click();
    window.URL.revokeObjectURL(url);
  }

  async function exportConversionPivotSource() {
    const res = await fetch(`${API_BASE}/api/export/conversion-pivot-source?lookback_days=30`, { headers: authHeaders() });
    const blob = await res.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "conversion_pivot_source.xlsx";
    a.click();
    window.URL.revokeObjectURL(url);
  }

  const gmvToday = useMemo(() => trends.reduce((acc, x) => acc + (x.gmv || 0), 0), [trends]);
  const ordersToday = useMemo(() => trends.reduce((acc, x) => acc + (x.orders || 0), 0), [trends]);

  return (
    <div className="mx-auto max-w-7xl p-6 lg:p-10">
      <header className="mb-6 flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="text-2xl lg:text-3xl">E-Ops Dashboard</h1>
          <p className="mt-1 text-sm text-cyan-100/70">E-commerce Operations and Full-link Analytics</p>
          <p className="mt-1 text-xs text-cyan-100/60">API: {API_BASE}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            className={`rounded-lg px-4 py-2 text-sm ${tab === "overview" ? "bg-cyan-400 text-slate-900" : "bg-slate-800/70"}`}
            onClick={() => setTab("overview")}
          >
            Overview
          </button>
          <button
            className={`rounded-lg px-4 py-2 text-sm ${tab === "sql" ? "bg-cyan-400 text-slate-900" : "bg-slate-800/70"}`}
            onClick={() => setTab("sql")}
          >
            SQL Lab
          </button>
          <button
            className="flex items-center gap-2 rounded-lg border border-cyan-300/30 bg-slate-800/70 px-3 py-2 text-sm"
            onClick={refreshAll}
          >
            <RefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`} /> Refresh
          </button>
        </div>
      </header>

      {tab === "overview" && (
        <div className="space-y-6">
          {overviewErrors.length > 0 && (
            <div className="panel border border-rose-400/40 bg-rose-900/20 p-3 text-sm text-rose-200">
              Partial data load failure: {overviewErrors.join(", ")}
            </div>
          )}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-5">
            <StatCard
              title="500 Error Rate (last 1h)"
              value={`${health?.error_500_rate ?? 0}%`}
              subtitle={`${health?.error_500_count ?? 0}/${health?.total_requests ?? 0} requests`}
              icon={TriangleAlert}
            />
            <StatCard title="Today GMV" value={`$ ${gmvToday.toFixed(2)}`} subtitle="paid + completed" icon={Gauge} />
            <StatCard title="Today Orders" value={`${ordersToday}`} subtitle="all order statuses" icon={Activity} />
            <StatCard title="Anomaly APIs" value={`${anomalyResult.length}`} subtitle="spike in the last 1 hour" icon={ServerCog} />
            <StatCard
              title="Alert Events"
              value={`${alertsResult.length}`}
              subtitle={alertConfig ? `threshold ${alertConfig.threshold_500_rate_pct}%` : "auto alert monitor"}
              icon={TriangleAlert}
            />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section className="panel p-4">
              <SectionTitle icon={Activity} text="Today GMV and Order Trend" />
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={trends}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1f4d6c" />
                    <XAxis dataKey="hour" stroke="#9adcf0" />
                    <YAxis yAxisId="left" stroke="#9adcf0" />
                    <YAxis yAxisId="right" orientation="right" stroke="#9adcf0" />
                    <Tooltip />
                    <Legend />
                    <Line yAxisId="left" type="monotone" dataKey="gmv" stroke="#00d4ff" strokeWidth={2} dot={false} />
                    <Line yAxisId="right" type="monotone" dataKey="orders" stroke="#26ff98" strokeWidth={2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section className="panel p-4">
              <SectionTitle icon={Database} text="Top Slow APIs" />
              <div className="overflow-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-cyan-100/75">
                      <th className="py-2">API</th>
                      <th>Avg(ms)</th>
                      <th>Max(ms)</th>
                      <th>Count</th>
                    </tr>
                  </thead>
                  <tbody>
                    {slowApis.map((x) => (
                      <tr key={x.api_path} className="border-t border-cyan-500/10">
                        <td className="py-2">{x.api_path}</td>
                        <td>{x.avg_response_ms}</td>
                        <td>{x.max_response_ms}</td>
                        <td>{x.request_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>

          <section className="panel p-4">
            <SectionTitle icon={ServerCog} text="Data Center Heatmap (simulated load)" />
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
              {heatmap.map((node) => (
                <div key={node.server_node} className="rounded-xl border border-cyan-400/20 bg-slate-900/55 p-4">
                  <p className="font-semibold">{node.server_node}</p>
                  <p className="mt-1 text-xs text-cyan-100/70">Load score {node.load_score}%</p>
                  <div className="mt-3 h-2 rounded bg-slate-700">
                    <div
                      className="h-2 rounded"
                      style={{
                        width: `${node.load_score}%`,
                        background: "linear-gradient(90deg, #26ff98, #facc15, #ff4d4f)",
                      }}
                    />
                  </div>
                  <div className="mt-3 flex flex-wrap gap-2 text-xs">
                    <span className="tag">Requests {node.request_count}</span>
                    <span className="tag">Latency {node.avg_latency_ms}ms</span>
                    <span className="tag">Error {node.error_rate}%</span>
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="panel p-4">
            <SectionTitle icon={TriangleAlert} text="Recent 500-Rate Alerts" />
            <p className="mb-3 text-xs text-cyan-100/65">
              {alertConfig
                ? `Enabled: ${alertConfig.enabled ? "Yes" : "No"}, threshold: ${alertConfig.threshold_500_rate_pct}%, window: ${alertConfig.window_minutes}m, cooldown: ${alertConfig.cooldown_seconds}s`
                : "Alert config unavailable"}
            </p>
            <div className="overflow-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-cyan-100/75">
                    <th className="py-2">Time</th>
                    <th>Observed</th>
                    <th>Threshold</th>
                    <th>500/Total</th>
                    <th>Status</th>
                    <th>Message</th>
                  </tr>
                </thead>
                <tbody>
                  {alertsResult.map((x) => (
                    <tr key={x.id} className="border-t border-cyan-500/10">
                      <td className="py-2">{new Date(x.created_at).toLocaleString()}</td>
                      <td>{x.observed_value}%</td>
                      <td>{x.threshold_value}%</td>
                      <td>{x.error_requests}/{x.total_requests}</td>
                      <td>{x.sent ? "sent" : "logged_only"}</td>
                      <td>{x.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {alertsResult.length === 0 && (
                <p className="py-4 text-sm text-cyan-100/65">No recent alert events.</p>
              )}
            </div>
          </section>
        </div>
      )}

      {tab === "sql" && (
        <div className="space-y-6">
          {sqlErrors.length > 0 && (
            <div className="panel border border-rose-400/40 bg-rose-900/20 p-3 text-sm text-rose-200">
              Partial data load failure: {sqlErrors.join(", ")}
            </div>
          )}
          <section className="panel p-4">
            <SectionTitle icon={Database} text="Latency Analysis: top spenders on high-latency nodes" />
            <div className="overflow-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-cyan-100/75">
                    <th className="py-2">User</th>
                    <th>City</th>
                    <th>Node</th>
                    <th>Total Amount</th>
                    <th>Max Response</th>
                  </tr>
                </thead>
                <tbody>
                  {latencyResult.map((x) => (
                    <tr key={`${x.user_id}-${x.server_node}`} className="border-t border-cyan-500/10">
                      <td className="py-2">{x.username}</td>
                      <td>{x.city}</td>
                      <td>{x.server_node}</td>
                      <td>$ {x.total_amount}</td>
                      <td>{x.max_response_ms}ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel p-4">
            <SectionTitle icon={Gauge} text="Conversion Rate by Product Category" />
            <div className="mb-3">
              <button
                onClick={exportConversionPivotSource}
                className="flex items-center gap-2 rounded-lg bg-cyan-400 px-3 py-2 text-sm font-medium text-slate-900"
              >
                <Download className="h-4 w-4" /> Export Pivot Source
              </button>
            </div>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={conversionResult}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1f4d6c" />
                  <XAxis dataKey="category" stroke="#9adcf0" />
                  <YAxis stroke="#9adcf0" />
                  <Tooltip />
                  <Bar dataKey="completion_rate" fill="#00d4ff" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>

          <section className="panel p-4">
            <div className="mb-3 flex items-center justify-between">
              <SectionTitle icon={TriangleAlert} text="Anomaly Monitor: error-rate spikes in the last hour" compact />
              <button onClick={exportExcel} className="flex items-center gap-2 rounded-lg bg-cyan-400 px-3 py-2 text-sm font-medium text-slate-900">
                <Download className="h-4 w-4" /> Export Excel
              </button>
            </div>
            <div className="overflow-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-cyan-100/75">
                    <th className="py-2">API</th>
                    <th>Node</th>
                    <th>Current</th>
                    <th>Previous</th>
                    <th>Increase(pp)</th>
                    <th>Requests</th>
                  </tr>
                </thead>
                <tbody>
                  {anomalyResult.map((x) => (
                    <tr key={`${x.api_path}-${x.server_node}`} className="border-t border-cyan-500/10">
                      <td className="py-2">{x.api_path}</td>
                      <td>{x.server_node}</td>
                      <td>{x.current_error_rate}%</td>
                      <td>{x.previous_error_rate}%</td>
                      <td>{x.increase_pp}%</td>
                      <td>{x.requests_last_hour}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel p-4">
            <SectionTitle icon={ServerCog} text="Suspicious Accounts: cross-node login and rapid high-value trades" />
            <p className="mb-3 text-xs text-cyan-100/65">
              Rule: same account logged in from 2+ nodes and generated >= 10000 amount within 30 minutes (last 24h).
            </p>
            <div className="overflow-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-cyan-100/75">
                    <th className="py-2">User</th>
                    <th>Email</th>
                    <th>City</th>
                    <th>Nodes</th>
                    <th>Total Amount</th>
                    <th>Orders</th>
                    <th>Login Window</th>
                    <th>Order Window</th>
                  </tr>
                </thead>
                <tbody>
                  {suspiciousResult.map((x) => (
                    <tr key={x.user_id} className="border-t border-cyan-500/10">
                      <td className="py-2">{x.username}</td>
                      <td>{x.email}</td>
                      <td>{x.city}</td>
                      <td>{x.node_count}</td>
                      <td>$ {x.total_amount}</td>
                      <td>{x.order_count}</td>
                      <td>{new Date(x.first_login_time).toLocaleTimeString()} - {new Date(x.last_login_time).toLocaleTimeString()}</td>
                      <td>{new Date(x.first_order_time).toLocaleTimeString()} - {new Date(x.last_order_time).toLocaleTimeString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {suspiciousResult.length === 0 && (
                <p className="py-4 text-sm text-cyan-100/65">No suspicious accounts matched the rule.</p>
              )}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
