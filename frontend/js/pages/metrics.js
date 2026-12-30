import { api, formatBytes, formatDateTime, formatPercent, formatRate, formatTime, thresholdTone } from "../api.js";
import { renderPacketDiagram } from "../packet_diagram.js";
import { card, dataTable, el, kpiCard, rangeSelect, renderChart } from "../ui.js";

export async function renderCpu(root, state) {
  const range = state.range || "1h";
  const [overview, hist] = await Promise.all([
    api("/api/overview"),
    api(`/api/metrics/cpu?range=${range}&limit=300`),
  ]);

  const metrics = overview.metrics || [];
  const getVal = (name, src = "cpu") => metrics.find((m) => m.metric_name === name && m.source_id === src)?.metric_value;
  const cores = metrics
    .filter((m) => m.metric_name === "cpu.usage_percent" && /^cpu\d+$/.test(m.source_id))
    .sort((a, b) => Number(a.source_id.slice(3)) - Number(b.source_id.slice(3)));

  const kpis = el(
    "section",
    { class: "kpi-grid" },
    kpiCard({ label: "Overall CPU", value: formatPercent(getVal("cpu.usage_percent")), subtext: "Total processor load", iconName: "cpu", progress: getVal("cpu.usage_percent"), tone: thresholdTone(getVal("cpu.usage_percent")), tip: "Combined CPU usage across all cores." }),
    kpiCard({ label: "User Space", value: formatPercent(getVal("cpu.user_percent")), subtext: "Your apps & services", iconName: "activity", tip: "CPU time spent running your applications and containers." }),
    kpiCard({ label: "Kernel / System", value: formatPercent(getVal("cpu.system_percent")), subtext: "Ubuntu OS tasks", iconName: "settings", tip: "CPU time spent on core Linux operating system work." }),
    kpiCard({ label: "I/O Wait", value: formatPercent(getVal("cpu.iowait_percent")), subtext: "Waiting on disk/network", iconName: "hard-drive", tip: "Time the CPU is idle waiting for a slow disk or network read/write. High values (>20%) can indicate a disk bottleneck." }),
  );

  const chartBox = el("div");
  const samples = (hist.samples || []).filter((s) => s.source_id === "cpu");
  const chartCard = card({
    title: "CPU Utilization History",
    subtitle: "Overall host CPU percentage",
    iconName: "cpu",
    actions: rangeSelect(range, true, (next) => {
      state.range = next;
      state.reload();
    }),
    body: chartBox,
  });

  const coreCard = cores.length
    ? card({
        title: "Per-Core Utilization",
        subtitle: `${cores.length} logical cores`,
        iconName: "cpu",
        body: el(
          "div",
          { class: "grid-cores" },
          cores.map((c) =>
            el(
              "div",
              { class: "kv-item" },
              el("div", { style: "display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;" }, el("span", { class: "kv-key mono", text: c.source_id }), el("span", { class: "tnum", style: "font-weight:700; font-size:13px;", text: formatPercent(c.metric_value) })),
              el("div", { class: "progress-track" }, el("div", { class: `progress-fill ${thresholdTone(c.metric_value)}`, style: `width: ${Math.min(100, c.metric_value || 0)}%` })),
            ),
          ),
        ),
      })
    : null;

  const samplesCard = card({
    title: "Recent Samples",
    subtitle: "Raw collected CPU data points",
    iconName: "scroll-text",
    body: dataTable({
      columns: [
        { label: "Timestamp", sortable: true, sortValue: (r) => r.recorded_at, render: (r) => formatDateTime(r.recorded_at), className: "tnum" },
        { label: "Source", sortable: true, sortValue: (r) => r.source_id, render: (r) => r.source_id, className: "mono" },
        { label: "Value", sortable: true, sortValue: (r) => r.metric_value, render: (r) => formatPercent(r.metric_value), className: "tnum" },
      ],
      rows: [...(hist.samples || [])].reverse().slice(0, 100),
      searchable: true,
      searchPlaceholder: "Filter source (e.g. cpu0)…",
    }),
  });

  root.replaceChildren(kpis, chartCard, coreCard, samplesCard);
  renderChart(chartBox, {
    labels: samples.map((s) => formatTime(s.recorded_at)),
    datasets: [{ label: "CPU %", data: samples.map((s) => s.metric_value) }],
    percent: true,
    tall: true,
  });
}

export async function renderMemory(root, state) {
  const range = state.range || "1h";
  const [overview, hist] = await Promise.all([
    api("/api/overview"),
    api(`/api/metrics/memory?range=${range}&limit=300`),
  ]);

  const metrics = overview.metrics || [];
  const getVal = (name) => metrics.find((m) => m.metric_name === name)?.metric_value;
  const usedPct = getVal("memory.usage_percent");
  const total = getVal("memory.total_bytes");
  const used = getVal("memory.used_bytes");
  const avail = getVal("memory.available_bytes");
  const cached = getVal("memory.cached_bytes");
  const swapTotal = getVal("memory.swap_total_bytes");
  const swapUsed = getVal("memory.swap_used_bytes");
  const swapPct = swapTotal ? (swapUsed / swapTotal) * 100 : 0;

  const kpis = el(
    "section",
    { class: "kpi-grid" },
    kpiCard({ label: "Memory Used", value: formatPercent(usedPct), subtext: `${formatBytes(used)} / ${formatBytes(total)}`, iconName: "memory-stick", progress: usedPct, tone: thresholdTone(usedPct), tip: "RAM actively used by running programs." }),
    kpiCard({ label: "Available", value: formatBytes(avail), subtext: "Free for new apps", iconName: "check-circle", tip: "Memory immediately available if an app needs it." }),
    kpiCard({ label: "Page Cache", value: formatBytes(cached), subtext: "Speeds up file reads", iconName: "hard-drive", tip: "Temporary file cache in RAM. Ubuntu frees this automatically when apps need memory." }),
    kpiCard({ label: "Swap Used", value: swapTotal ? formatBytes(swapUsed) : "Disabled", subtext: swapTotal ? `${formatPercent(swapPct)} of ${formatBytes(swapTotal)}` : "No swap configured", iconName: "activity", progress: swapTotal ? swapPct : null, tone: thresholdTone(swapPct), tip: "Emergency overflow space on disk used when RAM gets full." }),
  );

  const chartBox = el("div");
  const samples = hist.samples || [];
  const chartCard = card({
    title: "Memory Utilization History",
    subtitle: "RAM usage percentage over time",
    iconName: "memory-stick",
    actions: rangeSelect(range, true, (next) => {
      state.range = next;
      state.reload();
    }),
    body: chartBox,
  });

  const samplesCard = card({
    title: "Recent Samples",
    iconName: "scroll-text",
    body: dataTable({
      columns: [
        { label: "Timestamp", sortable: true, sortValue: (r) => r.recorded_at, render: (r) => formatDateTime(r.recorded_at), className: "tnum" },
        { label: "Usage %", sortable: true, sortValue: (r) => r.metric_value, render: (r) => formatPercent(r.metric_value), className: "tnum" },
      ],
      rows: [...samples].reverse().slice(0, 100),
    }),
  });

  root.replaceChildren(kpis, chartCard, samplesCard);
  renderChart(chartBox, {
    labels: samples.map((s) => formatTime(s.recorded_at)),
    datasets: [{ label: "Memory %", data: samples.map((s) => s.metric_value) }],
    percent: true,
    tall: true,
  });
}

export async function renderStorage(root, state) {
  const range = state.range || "1h";
  const [overview, hist] = await Promise.all([
    api("/api/overview"),
    api(`/api/metrics/disk?range=${range}&limit=300`),
  ]);

  const grouped = new Map();
  for (const s of overview.disk || []) {
    const key = `${s.device}|${s.mount_point}`;
    const item = grouped.get(key) || { device: s.device, mount: s.mount_point };
    item[s.metric_name] = s.metric_value;
    grouped.set(key, item);
  }
  const filesystems = [...grouped.values()];

  const tableCard = card({
    title: "Mounted Filesystems",
    subtitle: `${filesystems.length} drives & mounts · Read-only /snap packages always show 100% (this is normal on Ubuntu)`,
    iconName: "hard-drive",
    body: dataTable({
      columns: [
        {
          label: "Mount",
          sortable: true,
          sortValue: (r) => r.mount,
          render: (r) => {
            const isSnap = r.mount?.startsWith("/snap/") || r.device?.startsWith("/dev/loop");
            return isSnap ? el("span", { style: "display:inline-flex; align-items:center; gap:6px;" }, el("span", { class: "mono", text: r.mount }), el("span", { class: "badge", text: "Read-only app" })) : r.mount;
          },
          className: "mono",
        },
        { label: "Device", sortable: true, sortValue: (r) => r.device, render: (r) => r.device, className: "mono" },
        { label: "Total", sortable: true, sortValue: (r) => r.total_bytes, render: (r) => formatBytes(r.total_bytes), className: "tnum" },
        { label: "Used", sortable: true, sortValue: (r) => r.used_bytes, render: (r) => formatBytes(r.used_bytes), className: "tnum" },
        { label: "Available", sortable: true, sortValue: (r) => r.available_bytes, render: (r) => formatBytes(r.available_bytes), className: "tnum" },
        {
          label: "Utilization",
          sortable: true,
          sortValue: (r) => r.usage_percent,
          render: (r) =>
            el(
              "div",
              { class: "inline-bar" },
              el("div", { class: "progress-track" }, el("div", { class: `progress-fill ${thresholdTone(r.usage_percent, 80, 92)}`, style: `width: ${Math.min(100, r.usage_percent || 0)}%` })),
              el("span", { class: "tnum", text: formatPercent(r.usage_percent) }),
            ),
        },
      ],
      rows: filesystems,
      searchable: true,
      searchPlaceholder: "Filter mount or device…",
    }),
  });

  const chartBox = el("div");
  const rootPoints = (hist.samples || []).filter((s) => s.mount_point === "/" || s.mount_point === "/host");
  const chartCard = card({
    title: "Root Filesystem Usage History",
    subtitle: "Disk utilization percentage over time",
    iconName: "activity",
    actions: rangeSelect(range, false, (next) => {
      state.range = next;
      state.reload();
    }),
    body: chartBox,
  });

  root.replaceChildren(tableCard, chartCard);
  renderChart(chartBox, {
    labels: rootPoints.map((s) => formatTime(s.recorded_at)),
    datasets: [{ label: "Root used %", data: rootPoints.map((s) => s.metric_value) }],
    percent: true,
  });
}

export async function renderNetwork(root, state) {
  const range = state.range || "1h";
  const [overview, hist] = await Promise.all([
    api("/api/overview"),
    api(`/api/metrics/network?range=${range}&limit=300`),
  ]);

  const grouped = new Map();
  for (const s of overview.network || []) {
    const item = grouped.get(s.interface) || { iface: s.interface };
    item[s.metric_name] = s.metric_value;
    grouped.set(s.interface, item);
  }
  const interfaces = [...grouped.values()];

  const tableCard = card({
    title: "Network Interfaces",
    subtitle: `${interfaces.length} interfaces detected`,
    iconName: "network",
    body: dataTable({
      columns: [
        { label: "Interface", sortable: true, sortValue: (r) => r.iface, render: (r) => r.iface, className: "mono" },
        { label: "Download (RX)", sortable: true, sortValue: (r) => r.rx_bytes_per_second, render: (r) => (r.rx_bytes_per_second == null ? "Measuring…" : formatRate(r.rx_bytes_per_second)), className: "tnum" },
        { label: "Upload (TX)", sortable: true, sortValue: (r) => r.tx_bytes_per_second, render: (r) => (r.tx_bytes_per_second == null ? "Measuring…" : formatRate(r.tx_bytes_per_second)), className: "tnum" },
        { label: "RX Errors", sortable: true, sortValue: (r) => r.rx_errors, render: (r) => r.rx_errors ?? 0, className: "tnum" },
        { label: "TX Errors", sortable: true, sortValue: (r) => r.tx_errors, render: (r) => r.tx_errors ?? 0, className: "tnum" },
      ],
      rows: interfaces,
      searchable: true,
      searchPlaceholder: "Filter interface…",
    }),
  });

  const rxSamples = (hist.receive_samples || []).filter((s) => s.interface !== "lo");
  const txSamples = (hist.transmit_samples || []).filter((s) => s.interface !== "lo");
  const timestamps = [...new Set([...rxSamples, ...txSamples].map((s) => s.recorded_at))].sort();
  const ifaceNames = [...new Set([...rxSamples, ...txSamples].map((s) => s.interface))];
  const datasets = ifaceNames.flatMap((name) =>
    [
      ["RX", rxSamples],
      ["TX", txSamples],
    ].map(([dir, src]) => {
      const map = new Map(src.filter((s) => s.interface === name).map((s) => [s.recorded_at, s.metric_value]));
      return { label: `${name} ${dir} (B/s)`, data: timestamps.map((t) => map.get(t) ?? null) };
    }),
  );

  const chartBox = el("div");
  const chartCard = card({
    title: "Interface Throughput History",
    subtitle: "Bytes per second (excluding loopback)",
    iconName: "activity",
    actions: rangeSelect(range, false, (next) => {
      state.range = next;
      state.reload();
    }),
    body: chartBox,
  });

  const diagramCard = renderPacketDiagram({
    hostname: overview.system?.hostname,
    interfaces,
    selectedIface: state.selectedIface,
    onSelectIface: (iface) => {
      state.selectedIface = iface;
      state.reload();
    },
    containersRunning: overview.containers?.running ?? 0,
    appsUp: (overview.services || []).filter((s) => s.status === "up").length,
  });

  root.replaceChildren(diagramCard, tableCard, chartCard);
  renderChart(chartBox, {
    labels: timestamps.map((t) => formatTime(t)),
    datasets,
    tall: true,
  });
}
