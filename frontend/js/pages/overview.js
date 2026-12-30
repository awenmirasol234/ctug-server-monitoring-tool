import { api, formatBytes, formatDateTime, formatPercent, formatRate, formatTime, formatUptime, thresholdTone } from "../api.js";
import { icon } from "../icons.js";
import { card, el, kpiCard, rangeSelect, renderChart, statusBadge } from "../ui.js";

export async function renderOverview(root, state, onHostLoaded) {
  const range = state.overviewRange || "15m";
  const [data, cpuHist, memHist, alertsData, eventsData] = await Promise.all([
    api("/api/overview"),
    api(`/api/metrics/cpu?range=${range}&limit=300`),
    api(`/api/metrics/memory?range=${range}&limit=300`),
    api("/api/alerts?limit=10"),
    api("/api/events?limit=10"),
  ]);

  const metrics = data.metrics || [];
  const findMetric = (name, source) =>
    metrics.find((m) => m.metric_name === name && (source === undefined || m.source_id === source))?.metric_value;

  const cpu = findMetric("cpu.usage_percent", "cpu");
  const memPct = findMetric("memory.usage_percent");
  const memUsed = findMetric("memory.used_bytes");
  const memTotal = findMetric("memory.total_bytes");

  const filesystems = new Map();
  for (const s of data.disk || []) {
    const key = `${s.device}|${s.mount_point}`;
    const item = filesystems.get(key) || { device: s.device, mount: s.mount_point };
    item[s.metric_name] = s.metric_value;
    filesystems.set(key, item);
  }
  const fsList = [...filesystems.values()];
  const topFs = fsList.reduce((best, cur) => ((cur.usage_percent ?? -1) > (best?.usage_percent ?? -1) ? cur : best), null);

  const activeIfaces = (data.network || []).filter((n) => n.interface !== "lo");
  const primaryIface = activeIfaces[0]?.interface;
  const rx = primaryIface ? data.network.find((n) => n.interface === primaryIface && n.metric_name === "rx_bytes_per_second")?.metric_value : null;
  const tx = primaryIface ? data.network.find((n) => n.interface === primaryIface && n.metric_name === "tx_bytes_per_second")?.metric_value : null;

  const sys = data.system || {};
  onHostLoaded?.(sys.hostname || "localhost");

  const collectors = Object.entries(data.collectors || {});
  const failingCollectors = collectors.filter(([, v]) => v?.error).length;
  const activeAlerts = (alertsData.alerts || []).filter((a) => a.status === "active");
  const services = data.services || [];
  const servicesUp = services.filter((s) => s.status === "up").length;
  const sensors = data.sensors || [];
  const peakTemp = sensors.reduce((max, s) => (s.celsius > max ? s.celsius : max), -Infinity);

  const banner = el(
    "section",
    { class: "host-banner" },
    el(
      "div",
      { class: "host-banner-main" },
      el("div", { class: "host-avatar" }, icon("server", 20)),
      el(
        "div",
        {},
        el("h2", { class: "mono", text: sys.hostname || "Ubuntu Host" }),
        el(
          "div",
          { class: "host-meta" },
          sys.os ? el("span", { class: "host-meta-item" }, icon("info", 13), sys.os) : null,
          sys.kernel ? el("span", { class: "host-meta-item mono" }, `Kernel ${sys.kernel}`) : null,
          sys.cpu_count ? el("span", { class: "host-meta-item tnum" }, icon("cpu", 13), `${sys.cpu_count} vCPU`) : null,
          sys.uptime_seconds != null ? el("span", { class: "host-meta-item tnum" }, icon("clock", 13), `Up ${formatUptime(sys.uptime_seconds)}`) : null,
        ),
      ),
    ),
    el(
      "div",
      { class: "host-banner-stats" },
      Number.isFinite(peakTemp) ? statusBadge(peakTemp >= 85 ? "critical" : peakTemp >= 70 ? "warning" : "ok", `${peakTemp.toFixed(1)} °C peak`) : null,
      statusBadge(activeAlerts.length ? "critical" : "online", `${activeAlerts.length} active alerts`),
      statusBadge(data.containers?.unhealthy ? "warning" : "running", `${data.containers?.running ?? 0} containers`),
      statusBadge(services.length && servicesUp < services.length ? "warning" : "up", `${servicesUp}/${services.length} apps up`),
      statusBadge(failingCollectors ? "warning" : "ok", `${collectors.length - failingCollectors}/${collectors.length} collectors`),
    ),
  );

  const kpis = el(
    "section",
    { class: "kpi-grid", "aria-label": "Host metrics" },
    kpiCard({
      label: "CPU Usage",
      value: formatPercent(cpu),
      subtext: sys.cpu_count ? `${sys.cpu_count} cores · overall utilization` : "Overall utilization",
      iconName: "cpu",
      progress: cpu,
      tone: thresholdTone(cpu),
    }),
    kpiCard({
      label: "Memory",
      value: formatPercent(memPct),
      subtext: memUsed != null && memTotal != null ? `${formatBytes(memUsed)} of ${formatBytes(memTotal)} used` : "RAM utilization",
      iconName: "memory-stick",
      progress: memPct,
      tone: thresholdTone(memPct),
    }),
    kpiCard({
      label: "Storage Peak",
      value: formatPercent(topFs?.usage_percent),
      subtext: topFs ? `${topFs.mount} · ${formatBytes(topFs.available_bytes)} free` : "Waiting for disk collector",
      iconName: "hard-drive",
      progress: topFs?.usage_percent,
      tone: thresholdTone(topFs?.usage_percent, 80, 92),
    }),
    kpiCard({
      label: "Network Throughput",
      value: rx != null && tx != null ? `${formatRate(rx + tx)}` : "—",
      subtext: primaryIface && rx != null ? `${primaryIface}: ${formatRate(rx)} in · ${formatRate(tx)} out` : "Waiting for interface rate",
      iconName: "network",
    }),
  );

  // Resource History Chart (CPU + Memory)
  const chartContainer = el("div");
  const cpuSamples = (cpuHist.samples || []).filter((s) => s.source_id === "cpu");
  const memSamples = memHist.samples || [];
  const labels = cpuSamples.map((s) => formatTime(s.recorded_at));
  const memMap = new Map(memSamples.map((s) => [formatTime(s.recorded_at), s.metric_value]));

  const chartCard = card({
    title: "Resource History",
    subtitle: "CPU and memory utilization over time",
    iconName: "activity",
    actions: rangeSelect(range, false, (next) => {
      state.overviewRange = next;
      state.reload();
    }),
    body: chartContainer,
  });

  // Bottom split: Snapshot + Recent Activity
  const snapshotRows = fsList.slice(0, 4).map((fs) =>
    el(
      "div",
      { class: "activity-item" },
      el(
        "div",
        { class: "activity-main" },
        icon("hard-drive", 15),
        el("div", {}, el("div", { class: "mono", text: fs.mount }), el("span", { class: "muted-text", text: fs.device })),
      ),
      el(
        "div",
        { style: "min-width: 120px; text-align: right;" },
        el("div", { class: "tnum", style: "font-weight: 600; font-size: 13px;", text: formatPercent(fs.usage_percent) }),
        el(
          "div",
          { class: "progress-track", style: "margin-top: 4px;" },
          el("div", { class: `progress-fill ${thresholdTone(fs.usage_percent, 80, 92)}`, style: `width: ${Math.min(100, fs.usage_percent || 0)}%` }),
        ),
      ),
    ),
  );

  const snapshotCard = card({
    title: "Filesystem Snapshot",
    subtitle: `${fsList.length} mounted filesystems`,
    iconName: "hard-drive",
    actions: el("a", { class: "btn btn-ghost btn-sm", href: "#storage", text: "View all" }),
    body: snapshotRows.length
      ? el("div", { class: "activity-list" }, snapshotRows)
      : el("p", { class: "muted-text", text: "No filesystem samples collected yet." }),
  });

  const activityEntries = [
    ...activeAlerts.map((a) => ({ time: a.triggered_at, severity: "critical", text: a.message })),
    ...(eventsData.events || []).map((e) => ({ time: e.recorded_at, severity: e.severity || "info", text: e.message })),
  ]
    .sort((a, b) => String(b.time).localeCompare(String(a.time)))
    .slice(0, 6);

  const activityCard = card({
    title: "Recent Activity",
    subtitle: "Latest alerts and system events",
    iconName: "bell-ring",
    actions: el("a", { class: "btn btn-ghost btn-sm", href: "#events", text: "Event log" }),
    body: activityEntries.length
      ? el(
          "div",
          { class: "activity-list" },
          activityEntries.map((item) =>
            el(
              "div",
              { class: "activity-item" },
              el("div", { class: "activity-main" }, statusBadge(item.severity), el("span", { class: "activity-msg", text: item.text })),
              el("time", { class: "activity-time tnum", text: formatDateTime(item.time) }),
            ),
          ),
        )
      : el("p", { class: "muted-text", text: "No recent alerts or system events." }),
  });

  root.replaceChildren(banner, kpis, chartCard, el("section", { class: "grid-2" }, snapshotCard, activityCard));

  renderChart(chartContainer, {
    labels,
    datasets: [
      { label: "CPU %", data: cpuSamples.map((s) => s.metric_value) },
      { label: "Memory %", data: labels.map((t) => memMap.get(t) ?? null) },
    ],
    percent: true,
  });
}
