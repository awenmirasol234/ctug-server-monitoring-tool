import Chart from "chart.js/auto";
import "../css/style.css";

const status = document.querySelector("#connection");
const canvas = document.querySelector("#history-chart");
const loginPanel = document.querySelector("#login-panel");
const chart = new Chart(canvas, {
  type: "line",
  data: { labels: [], datasets: [{ label: "CPU usage", data: [], borderColor: "#e95420", borderWidth: 2, pointRadius: 0, tension: 0.25 }] },
  options: { responsive: true, maintainAspectRatio: false, scales: { y: { min: 0, max: 100 } }, plugins: { legend: { display: false } } },
});

const formatBytes = (bytes) => {
  if (!Number.isFinite(bytes)) return "—";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit++; }
  return `${value.toFixed(unit ? 1 : 0)} ${units[unit]}`;
};

const overviewView = document.querySelector("#overview-view");
const detailView = document.querySelector("#detail-view");
let currentRoute = "overview";
let selectedRange = "1h";
let detailChart;

async function api(path, options) {
  const response = await fetch(path, options);
  if (response.status === 401) {
    loginPanel.hidden = false;
    throw new Error("Authentication required");
  }
  if (!response.ok) throw new Error("Request failed");
  if (response.status === 204) return null;
  return response.json();
}

function node(tag, text, className) {
  const item = document.createElement(tag);
  if (text != null) item.textContent = String(text);
  if (className) item.className = className;
  return item;
}

function panel(title) {
  const section = node("section", null, "detail-panel");
  section.append(node("h2", title));
  detailView.append(section);
  return section;
}

function table(parent, headers, rows) {
  const table = node("table", null, "data-table");
  const head = node("thead");
  const headerRow = node("tr");
  headers.forEach((header) => headerRow.append(node("th", header)));
  head.append(headerRow);
  const body = node("tbody");
  for (const values of rows) {
    const row = node("tr");
    values.forEach((value) => {
      const cell = node("td");
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value == null || value === "" ? "—" : String(value);
      row.append(cell);
    });
    body.append(row);
  }
  if (!rows.length) {
    const row = node("tr");
    const cell = node("td", "No data yet");
    cell.colSpan = headers.length;
    row.append(cell);
    body.append(row);
  }
  table.append(head, body);
  parent.append(table);
}

function rangeControl(section) {
  if (!["cpu", "memory"].includes(currentRoute) && ["30d", "90d"].includes(selectedRange)) selectedRange = "7d";
  const label = node("label", "Time range");
  const select = document.createElement("select");
  select.className = "range-select";
  const ranges = [["15m", "15 minutes"], ["1h", "1 hour"], ["6h", "6 hours"], ["24h", "24 hours"], ["7d", "7 days"]];
  if (currentRoute === "cpu" || currentRoute === "memory") ranges.push(["30d", "30 days"], ["90d", "90 days"]);
  ranges.forEach(([value, text]) => {
    const option = node("option", text);
    option.value = value;
    option.selected = value === selectedRange;
    select.append(option);
  });
  select.addEventListener("change", () => {
    selectedRange = select.value;
    showPage(currentRoute);
  });
  label.append(select);
  section.append(label);
}

function historyChart(section, labels, datasets, percent = false) {
  const canvas = document.createElement("canvas");
  canvas.setAttribute("aria-label", "Historical metric chart");
  section.append(canvas);
  detailChart?.destroy();
  detailChart = new Chart(canvas, {
    type: "line",
    data: { labels, datasets: datasets.map((dataset, index) => ({
      ...dataset,
      borderColor: ["#e95420", "#555a92", "#42a471", "#c0882b"][index % 4],
      borderWidth: 2,
      pointRadius: 0,
      tension: 0.2,
    })) },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: percent ? { y: { min: 0, max: 100 } } : {},
    },
  });
}

function addField(form, labelText, name, type = "text", value = "", required = false) {
  const label = node("label", labelText);
  const input = document.createElement("input");
  input.name = name;
  input.type = type;
  input.value = value;
  input.required = required;
  label.append(input);
  form.append(label);
}

function addSelect(form, labelText, name, options) {
  const label = node("label", labelText);
  const select = document.createElement("select");
  select.name = name;
  options.forEach(([value, title]) => {
    const option = node("option", title);
    option.value = value;
    select.append(option);
  });
  label.append(select);
  form.append(label);
}

async function showPage(route) {
  currentRoute = route;
  overviewView.hidden = route !== "overview";
  detailView.hidden = route === "overview";
  document.querySelectorAll("nav a").forEach((link) => link.classList.toggle("active", link.hash === `#${route}`));
  if (route === "overview") return loadOverview();
  detailView.replaceChildren();
  try {
    if (["cpu", "memory"].includes(route)) {
      const name = route === "cpu" ? "cpu" : "memory";
      const result = await api(`/api/metrics/${name}?range=${selectedRange}&limit=300`);
      const section = panel(`${route.toUpperCase()} history`);
      rangeControl(section);
      const samples = result.samples.filter((sample) => route !== "cpu" || sample.source_id === "cpu");
      historyChart(section, samples.map((sample) => new Date(sample.recorded_at).toLocaleTimeString()), [
        { label: `${route} usage %`, data: samples.map((sample) => sample.metric_value) },
      ], true);
      table(section, ["Timestamp", "Source", "Value", "Unit"], result.samples.map((sample) => [
        new Date(sample.recorded_at).toLocaleString(), sample.source_id, sample.metric_value.toFixed(2), sample.unit,
      ]));
    } else if (route === "storage" || route === "network") {
      const [data, historyData] = await Promise.all([
        api("/api/overview"),
        api(`/api/metrics/${route === "storage" ? "disk" : "network"}?range=${selectedRange}&limit=300`),
      ]);
      const section = panel(route === "storage" ? "Filesystems" : "Network interfaces");
      rangeControl(section);
      if (route === "storage") {
        const grouped = new Map();
        data.disk.forEach((sample) => {
          const key = `${sample.device}|${sample.mount_point}`;
          const item = grouped.get(key) || { device: sample.device, mount: sample.mount_point };
          item[sample.metric_name] = sample.metric_value;
          grouped.set(key, item);
        });
        table(section, ["Device", "Mount", "Total", "Used", "Available", "Used %"], [...grouped.values()].map((item) => [
          item.device, item.mount, formatBytes(item.total_bytes), formatBytes(item.used_bytes), formatBytes(item.available_bytes),
          item.usage_percent == null ? "—" : `${item.usage_percent.toFixed(1)}%`,
        ]));
        const points = historyData.samples.filter((sample) => sample.mount_point === "/" || sample.mount_point === "/host");
        historyChart(section, points.map((sample) => new Date(sample.recorded_at).toLocaleTimeString()), [
          { label: "Filesystem used %", data: points.map((sample) => sample.metric_value) },
        ], true);
      } else {
        const grouped = new Map();
        data.network.forEach((sample) => {
          const item = grouped.get(sample.interface) || {};
          item[sample.metric_name] = sample.metric_value;
          grouped.set(sample.interface, item);
        });
        table(section, ["Interface", "Receive", "Transmit", "RX errors", "TX errors"], [...grouped].map(([name, item]) => [
          name, item.rx_bytes_per_second == null ? "warming up" : `${formatBytes(item.rx_bytes_per_second)}/s`,
          item.tx_bytes_per_second == null ? "warming up" : `${formatBytes(item.tx_bytes_per_second)}/s`,
          item.rx_errors, item.tx_errors,
        ]));
        const rxSamples = historyData.receive_samples.filter((sample) => sample.interface !== "lo");
        const txSamples = historyData.transmit_samples.filter((sample) => sample.interface !== "lo");
        const labels = [...new Set([...rxSamples, ...txSamples].map((sample) => sample.recorded_at))].sort();
        const interfaces = [...new Set([...rxSamples, ...txSamples].map((sample) => sample.interface))];
        const datasets = interfaces.flatMap((name) => ["rx", "tx"].map((direction) => {
          const source = direction === "rx" ? rxSamples : txSamples;
          const values = new Map(source.filter((sample) => sample.interface === name).map((sample) => [sample.recorded_at, sample.metric_value]));
          return { label: `${name} ${direction}`, data: labels.map((time) => values.get(time) ?? null) };
        }));
        historyChart(section, labels.map((time) => new Date(time).toLocaleTimeString()), datasets);
      }
    } else if (route === "docker") {
      const { containers } = await api("/api/docker/containers");
      const section = panel("Docker containers · read only");
      table(section, ["Name", "Image", "State", "Health", "CPU", "Memory", "Network RX / TX", "Block read / write", "Restart count"], containers.map((item) => [
        item.name, item.image, item.state, item.health, item.metrics.cpu_percent == null ? "—" : `${item.metrics.cpu_percent.toFixed(1)}%`,
        item.metrics.memory_bytes == null ? "—" : formatBytes(item.metrics.memory_bytes),
        `${formatBytes(item.metrics.network_rx_bytes)} / ${formatBytes(item.metrics.network_tx_bytes)}`,
        `${formatBytes(item.metrics.block_read_bytes)} / ${formatBytes(item.metrics.block_write_bytes)}`, item.restart_count,
      ]));
    } else if (route === "processes") {
      const { processes } = await api("/api/processes");
      const section = panel("Top processes by resident memory");
      table(section, ["PID", "Name", "User", "CPU", "Resident memory"], processes.map((item) => [
        item.pid, item.name, item.user, item.cpu_percent == null ? "—" : `${item.cpu_percent.toFixed(1)}%`, formatBytes(item.resident_bytes),
      ]));
    } else if (route === "applications") {
      const { services } = await api("/api/services");
      const section = panel("Monitored applications");
      table(section, ["Name", "URL", "Status", "HTTP", "Response", "Failures", "Actions"], services.map((item) => {
        const remove = node("button", "Remove");
        remove.addEventListener("click", async () => { await api(`/api/services/${item.id}`, { method: "DELETE" }); showPage(route); });
        const enabled = node("button", item.enabled ? "Disable" : "Enable");
        enabled.addEventListener("click", async () => {
          await api(`/api/services/${item.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled: !item.enabled }) });
          showPage(route);
        });
        const edit = node("button", "Edit");
        edit.addEventListener("click", async () => {
          const name = prompt("Service name", item.name);
          if (name == null) return;
          const url = prompt("Health-check URL", item.url);
          if (url == null) return;
          await api(`/api/services/${item.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name, url }) });
          showPage(route);
        });
        const history = node("button", "History");
        history.addEventListener("click", async () => {
          const result = await api(`/api/services/${item.id}/history?limit=100`);
          const historyPanel = panel(`${item.name} · recent checks`);
          table(historyPanel, ["Checked", "Status", "HTTP", "Response", "Failure"], result.checks.map((check) => [
            new Date(check.checked_at).toLocaleString(), check.status, check.status_code,
            check.response_time_ms == null ? "—" : `${check.response_time_ms.toFixed(0)} ms`, check.error_message,
          ]));
        });
        const actions = node("span");
        actions.append(history, document.createTextNode(" "), edit, document.createTextNode(" "), enabled, document.createTextNode(" "), remove);
        return [item.name, item.url, item.status, item.status_code, item.response_time_ms == null ? "—" : `${item.response_time_ms.toFixed(0)} ms`, item.consecutive_failures, actions];
      }));
      const form = node("form", null, "detail-form");
      addField(form, "Display name", "name", "text", "", true);
      addField(form, "HTTP(S) URL (public only)", "url", "url", "", true);
      addField(form, "Expected status", "expected_status", "text", "200", true);
      addField(form, "Interval seconds", "interval_seconds", "number", "30", true);
      addField(form, "Timeout seconds", "timeout_seconds", "number", "5", true);
      form.append(node("button", "Add service"));
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const values = Object.fromEntries(new FormData(form));
        values.interval_seconds = Number(values.interval_seconds);
        values.timeout_seconds = Number(values.timeout_seconds);
        await api("/api/services", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(values) });
        showPage(route);
      });
      const formPanel = panel("Add health check");
      formPanel.append(form);
    } else if (route === "alerts") {
      const [{ rules }, { alerts }] = await Promise.all([api("/api/alert-rules"), api("/api/alerts")]);
      const rulesPanel = panel("Alert rules");
      table(rulesPanel, ["Name", "Metric", "Condition", "Duration", "Severity", "Enabled", "Actions"], rules.map((item) => {
        const button = node("button", "Remove");
        button.addEventListener("click", async () => { await api(`/api/alert-rules/${item.id}`, { method: "DELETE" }); showPage(route); });
        const toggle = node("button", item.enabled ? "Disable" : "Enable");
        toggle.addEventListener("click", async () => {
          await api(`/api/alert-rules/${item.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled: !item.enabled }) });
          showPage(route);
        });
        const actions = node("span");
        actions.append(toggle, document.createTextNode(" "), button);
        return [item.name, item.metric_name, `${item.operator} ${item.threshold ?? ""}`, `${item.duration_seconds}s`, item.severity, item.enabled ? "Yes" : "No", actions];
      }));
      const form = node("form", null, "detail-form");
      addField(form, "Name", "name", "text", "", true);
      addSelect(form, "Metric", "metric_name", [["cpu.usage_percent", "CPU usage %"], ["memory.usage_percent", "Memory usage %"]]);
      addSelect(form, "Operator", "operator", [[">", "Greater than"], [">=", "At least"], ["<", "Less than"], ["<=", "At most"]]);
      addField(form, "Threshold", "threshold", "number", "90", true);
      addField(form, "Duration (seconds)", "duration_seconds", "number", "0", true);
      addSelect(form, "Severity", "severity", [["warning", "Warning"], ["critical", "Critical"], ["info", "Info"]]);
      form.append(node("button", "Add rule"));
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const values = Object.fromEntries(new FormData(form));
        values.threshold = Number(values.threshold);
        values.duration_seconds = Number(values.duration_seconds);
        await api("/api/alert-rules", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(values) });
        showPage(route);
      });
      const formPanel = panel("Add threshold rule");
      formPanel.append(form);
      const eventsPanel = panel("Alert history");
      table(eventsPanel, ["Status", "Severity", "Message", "Triggered", "Resolved"], alerts.map((item) => [
        item.status, rules.find((rule) => rule.id === item.rule_id)?.severity, item.message,
        new Date(item.triggered_at).toLocaleString(), item.resolved_at ? new Date(item.resolved_at).toLocaleString() : "—",
      ]));
    } else if (route === "events") {
      const { events } = await api("/api/events?limit=100");
      const section = panel("Recent system events");
      table(section, ["Time", "Type", "Severity", "Message"], events.map((item) => [
        new Date(item.recorded_at).toLocaleString(), item.event_type, item.severity, item.message,
      ]));
    } else if (route === "settings") {
      const { system } = await api("/api/system");
      const section = panel("Host information");
      table(section, ["Property", "Value"], Object.entries(system || {}).map(([key, value]) => [key, value]));
    }
  } catch (error) {
    const section = panel("Data unavailable");
    section.append(node("p", error.message === "Authentication required" ? "Sign in to view monitoring data." : "The requested data is unavailable."));
  }
}

async function checkBackend() {
  try {
    const response = await fetch("/api/health");
    if (!response.ok) throw new Error("Backend unavailable");
    const health = await response.json();
    status.textContent = `Backend ${health.status} · schema ${health.schema_version ?? "pending"}`;
    status.classList.add("online");
  } catch {
    status.textContent = "Backend unavailable";
    status.classList.remove("online");
  }
}

async function loadOverview() {
  try {
    const [overviewResponse, historyResponse, alertsData, eventsData] = await Promise.all([
      fetch("/api/overview"),
      fetch("/api/metrics/cpu?range=15m&limit=300"),
      fetch("/api/alerts?limit=5"),
      fetch("/api/events?limit=5"),
    ]);
    if (overviewResponse.status === 401) {
      loginPanel.hidden = false;
      return;
    }
    if (!overviewResponse.ok || !historyResponse.ok || !alertsData.ok || !eventsData.ok) throw new Error("Unavailable");
    const data = await overviewResponse.json();
    const alerts = (await alertsData.json()).alerts;
    const events = (await eventsData.json()).events;
    const metrics = data.metrics;
    const current = (name, source) => metrics.find((item) => item.metric_name === name && (source === undefined || item.source_id === source))?.metric_value;
    const cards = document.querySelectorAll(".metric-card");
    const cpu = current("cpu.usage_percent", "cpu");
    const memory = current("memory.usage_percent");
    const filesystems = new Map();
    for (const sample of data.disk) {
      const key = `${sample.device}|${sample.mount_point}`;
      const item = filesystems.get(key) || {};
      item[sample.metric_name] = sample.metric_value;
      filesystems.set(key, item);
    }
    const diskUsed = [...filesystems.values()].reduce((max, item) => Math.max(max, item.usage_percent ?? 0), 0);
    const active = data.network.filter((item) => item.interface !== "lo");
    const iface = active[0];
    const rx = iface ? data.network.find((item) => item.interface === iface.interface && item.metric_name === "rx_bytes_per_second")?.metric_value : null;
    const tx = iface ? data.network.find((item) => item.interface === iface.interface && item.metric_name === "tx_bytes_per_second")?.metric_value : null;
    const values = [
      [cpu, "%", "CPU overall"],
      [memory, "%", "Memory used"],
      [diskUsed, "%", "Highest filesystem usage"],
      [rx == null || tx == null ? null : `${formatBytes(rx)}/s ↓ ${formatBytes(tx)}/s ↑`, "", iface ? `${iface.interface} receive / transmit` : "Network rate warming up"],
    ];
    cards.forEach((card, index) => {
      const [value, suffix, label] = values[index];
      card.querySelector("strong").textContent = value == null ? "—" : `${typeof value === "number" ? value.toFixed(1) : value}${suffix}`;
      card.querySelector("small").textContent = label;
    });
    const activeAlerts = alerts.filter((item) => item.status === "active");
    const serviceCount = data.services.length;
    const serviceUp = data.services.filter((item) => item.status === "up").length;
    document.querySelector("#summary").textContent =
      `Host online · ${data.containers.running} containers running · ${serviceUp}/${serviceCount} applications up · ${activeAlerts.length} active alerts`;
    const collectors = Object.entries(data.collectors);
    const failing = collectors.filter(([, value]) => value.error).length;
    document.querySelector("#collector-freshness").textContent =
      `${collectors.length} collectors reporting · ${failing} with errors`;
    const activity = document.querySelector("#recent-activity");
    activity.replaceChildren();
    const entries = [
      ...activeAlerts.map((item) => ({ time: item.triggered_at, text: `Active alert: ${item.message}` })),
      ...events.map((item) => ({ time: item.recorded_at, text: item.message })),
    ].sort((a, b) => b.time.localeCompare(a.time)).slice(0, 6);
    if (!entries.length) activity.textContent = "No recent activity.";
    entries.forEach((item) => {
      const row = node("div", null, "activity-row");
      row.append(node("time", new Date(item.time).toLocaleString()), node("span", item.text));
      activity.append(row);
    });
    const samples = (await historyResponse.json()).samples.filter((sample) => sample.source_id === "cpu");
    chart.data.labels = samples.map((sample) => new Date(sample.recorded_at).toLocaleTimeString());
    chart.data.datasets[0].data = samples.map((sample) => sample.metric_value);
    chart.update("none");
    document.querySelector("#chart-empty").hidden = samples.length > 0;
    canvas.hidden = samples.length === 0;
    document.querySelector("#logout").hidden = false;
    connectStream();
  } catch {
    // Health status is shown separately; keep the dashboard's last good values.
  }
}

let stream;
function connectStream() {
  if (stream) return;
  stream = new EventSource("/api/stream");
  stream.onmessage = () => { if (currentRoute === "overview") loadOverview(); };
  stream.addEventListener("error", () => {
    status.textContent = "Reconnecting to backend…";
    status.classList.remove("online");
  });
}

document.querySelector("#login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  const response = await fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: form.get("username"), password: form.get("password") }),
  });
  if (!response.ok) {
    document.querySelector("#login-error").textContent = response.status === 429 ? "Too many attempts. Try again later." : "Sign-in failed.";
    return;
  }
  loginPanel.hidden = true;
  event.currentTarget.reset();
  await loadOverview();
});
document.querySelector("#logout").addEventListener("click", async () => {
  await fetch("/api/logout", { method: "POST" });
  stream?.close();
  stream = undefined;
  loginPanel.hidden = false;
  document.querySelector("#logout").hidden = true;
});

document.querySelectorAll("nav a").forEach((link) => link.addEventListener("click", (event) => {
  event.preventDefault();
  location.hash = link.hash;
}));
window.addEventListener("hashchange", () => {
  const route = location.hash.slice(1) || "overview";
  showPage(["overview", "cpu", "memory", "storage", "network", "docker", "processes", "applications", "alerts", "events", "settings"].includes(route) ? route : "overview");
});
checkBackend();
showPage(location.hash.slice(1) || "overview");
