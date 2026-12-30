import { api, formatDateTime, formatUptime } from "../api.js";
import { icon } from "../icons.js";
import { card, dataTable, el, kpiCard, openModal, statusBadge, toast } from "../ui.js";

export async function renderAlerts(root, state) {
  const [{ rules = [] }, { alerts = [] }] = await Promise.all([
    api("/api/alert-rules"),
    api("/api/alerts?limit=50&offset=0"),
  ]);

  const activeCount = alerts.filter((a) => a.status === "active").length;
  const kpis = el(
    "section",
    { class: "kpi-grid" },
    kpiCard({ label: "Active Alerts", value: activeCount, subtext: "Unresolved conditions", iconName: "bell-ring", tone: activeCount ? "crit" : "ok" }),
    kpiCard({ label: "Alert Rules", value: rules.length, subtext: "Configured thresholds", iconName: "settings" }),
    kpiCard({ label: "Enabled Rules", value: rules.filter((r) => r.enabled).length, subtext: "Actively evaluated", iconName: "check-circle" }),
    kpiCard({ label: "Recent History", value: alerts.length, subtext: "Latest alert events", iconName: "history" }),
  );

  const openRuleModal = () => {
    const errEl = el("p", { class: "form-error", hidden: true });
    const metricSelect = el(
      "select",
      { name: "metric_name" },
      el("option", { value: "cpu.usage_percent", text: "CPU usage %" }),
      el("option", { value: "memory.usage_percent", text: "Memory usage %" }),
      el("option", { value: "disk.usage_percent", text: "Disk usage %" }),
      el("option", { value: "temperature.celsius", text: "Temperature (°C)" }),
      el("option", { value: "service.unavailable", text: "Application unavailable" }),
      el("option", { value: "container.state", text: "Container state" }),
    );
    const operatorSelect = el("select", { name: "operator" });
    const thresholdField = el("label", { class: "field" }, el("span", { text: "Threshold (%)" }), el("input", { name: "threshold", type: "number", step: "any", value: "90" }));
    const targetField = el("label", { class: "field" }, el("span", { text: "Target (optional)" }), el("input", { name: "target", placeholder: "Mount, service, or container name" }));

    const syncOperators = () => {
      const m = metricSelect.value;
      operatorSelect.replaceChildren();
      if (m === "service.unavailable") {
        operatorSelect.append(el("option", { value: "unavailable", text: "Unavailable" }));
        thresholdField.hidden = true;
      } else if (m === "container.state") {
        operatorSelect.append(el("option", { value: "stopped", text: "Stopped" }), el("option", { value: "unhealthy", text: "Unhealthy" }));
        thresholdField.hidden = true;
      } else {
        operatorSelect.append(
          el("option", { value: ">", text: "Greater than (>)" }),
          el("option", { value: ">=", text: "At least (>=)" }),
          el("option", { value: "<", text: "Less than (<)" }),
          el("option", { value: "<=", text: "At most (<=)" }),
        );
        thresholdField.hidden = false;
      }
    };
    metricSelect.addEventListener("change", syncOperators);
    syncOperators();

    const form = el(
      "form",
      { class: "form-stack" },
      el(
        "div",
        { class: "field" },
        el("span", { text: "Quick presets (optional)" }),
        el(
          "div",
          { class: "preset-row" },
          [
            ["High CPU (>85%)", { name: "High CPU usage", metric: "cpu.usage_percent", op: ">", threshold: "85", duration: "60", severity: "warning" }],
            ["High Memory (>85%)", { name: "High Memory usage", metric: "memory.usage_percent", op: ">", threshold: "85", duration: "60", severity: "warning" }],
            ["Disk Almost Full (>90%)", { name: "Disk space low", metric: "disk.usage_percent", op: ">", threshold: "90", duration: "0", severity: "critical" }],
            ["Overheating (>80°C)", { name: "High temperature", metric: "temperature.celsius", op: ">", threshold: "80", duration: "30", severity: "critical" }],
            ["App Down", { name: "Application unreachable", metric: "service.unavailable", op: "unavailable", threshold: "", duration: "0", severity: "critical" }],
          ].map(([label, p]) =>
            el("button", {
              class: "preset-chip",
              type: "button",
              text: label,
              onClick: () => {
                form.elements.name.value = p.name;
                metricSelect.value = p.metric;
                syncOperators();
                operatorSelect.value = p.op;
                if (p.threshold !== "") form.elements.threshold.value = p.threshold;
                form.elements.duration_seconds.value = p.duration;
                form.elements.severity.value = p.severity;
              },
            }),
          ),
        ),
      ),
      el("label", { class: "field" }, el("span", { text: "Rule name" }), el("input", { name: "name", required: true, placeholder: "e.g. High CPU warning" })),
      el(
        "div",
        { class: "form-grid" },
        el("label", { class: "field" }, el("span", { text: "Metric" }), metricSelect),
        el("label", { class: "field" }, el("span", { text: "Condition" }), operatorSelect),
      ),
      el(
        "div",
        { class: "form-grid" },
        thresholdField,
        el("label", { class: "field" }, el("span", { text: "Duration (sec)" }), el("input", { name: "duration_seconds", type: "number", min: 0, max: 86400, required: true, value: "60" }), el("span", { class: "field-hint", text: "0 = alert immediately" })),
        el(
          "label",
          { class: "field" },
          el("span", { text: "Severity" }),
          el("select", { name: "severity" }, el("option", { value: "warning", text: "Warning" }), el("option", { value: "critical", text: "Critical" }), el("option", { value: "info", text: "Info" })),
        ),
      ),
      targetField,
      errEl,
    );

    openModal({
      title: "Create Alert Rule",
      body: form,
      confirmLabel: "Create rule",
      onConfirm: async (close) => {
        if (!form.reportValidity()) return;
        const fd = new FormData(form);
        const metric = fd.get("metric_name");
        const isNumeric = ["cpu.usage_percent", "memory.usage_percent", "disk.usage_percent", "temperature.celsius"].includes(metric);
        const payload = {
          name: fd.get("name").trim(),
          metric_name: metric,
          operator: fd.get("operator"),
          threshold: isNumeric ? Number(fd.get("threshold")) : null,
          duration_seconds: Number(fd.get("duration_seconds")),
          severity: fd.get("severity"),
          target: fd.get("target").trim() || null,
        };
        try {
          await api("/api/alert-rules", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
          toast("Alert rule created");
          close();
          state.reload();
        } catch (err) {
          errEl.textContent = err.message;
          errEl.hidden = false;
        }
      },
    });
  };

  const rulesCard = card({
    title: "Alert Rules",
    subtitle: "Automated threshold and availability triggers",
    iconName: "bell-ring",
    actions: el("button", { class: "btn btn-primary btn-sm", type: "button", onClick: openRuleModal }, icon("plus", 14), "Add rule"),
    body: dataTable({
      columns: [
        { label: "Name", sortable: true, sortValue: (r) => r.name, render: (r) => r.name },
        { label: "Metric", sortable: true, sortValue: (r) => r.metric_name, render: (r) => r.metric_name, className: "mono" },
        { label: "Condition", render: (r) => `${r.operator}${r.threshold != null ? ` ${r.threshold}` : ""}`, className: "mono" },
        { label: "Duration", sortable: true, sortValue: (r) => r.duration_seconds, render: (r) => `${r.duration_seconds}s`, className: "tnum" },
        { label: "Severity", sortable: true, sortValue: (r) => r.severity, render: (r) => statusBadge(r.severity) },
        { label: "State", render: (r) => statusBadge(r.enabled ? "enabled" : "disabled") },
        {
          label: "Actions",
          render: (r) =>
            el(
              "div",
              { class: "table-actions" },
              el(
                "button",
                {
                  class: "icon-btn",
                  type: "button",
                  title: r.enabled ? "Disable" : "Enable",
                  onClick: async () => {
                    await api(`/api/alert-rules/${r.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled: !r.enabled }) });
                    toast(r.enabled ? "Rule disabled" : "Rule enabled");
                    state.reload();
                  },
                },
                icon("power", 15),
              ),
              el(
                "button",
                {
                  class: "icon-btn",
                  type: "button",
                  title: "Delete rule",
                  onClick: () =>
                    openModal({
                      title: "Delete Alert Rule",
                      body: el("p", { text: `Delete rule "${r.name}" and resolve any active alerts for it?` }),
                      confirmLabel: "Delete",
                      danger: true,
                      onConfirm: async (close) => {
                        await api(`/api/alert-rules/${r.id}`, { method: "DELETE" });
                        toast("Alert rule deleted");
                        close();
                        state.reload();
                      },
                    }),
                },
                icon("trash-2", 15),
              ),
            ),
        },
      ],
      rows: rules,
      searchable: true,
      searchPlaceholder: "Filter rules…",
      emptyTitle: "No alert rules",
      emptyText: "Create a rule to monitor CPU, memory, disk, services, or containers.",
      emptyIcon: "bell-ring",
    }),
  });

  const historyCard = card({
    title: "Alert History",
    subtitle: "Triggered and resolved alert incidents",
    iconName: "history",
    body: dataTable({
      columns: [
        { label: "Status", sortable: true, sortValue: (a) => a.status, render: (a) => statusBadge(a.status) },
        { label: "Severity", render: (a) => statusBadge(rules.find((r) => r.id === a.rule_id)?.severity || "info") },
        { label: "Message", render: (a) => a.message },
        { label: "Triggered", sortable: true, sortValue: (a) => a.triggered_at, render: (a) => formatDateTime(a.triggered_at), className: "tnum" },
        { label: "Resolved", sortable: true, sortValue: (a) => a.resolved_at, render: (a) => formatDateTime(a.resolved_at), className: "tnum" },
      ],
      rows: alerts,
      searchable: true,
      searchPlaceholder: "Search alert history…",
      emptyTitle: "No alerts recorded",
      emptyText: "Triggered alerts will appear here.",
      emptyIcon: "check-circle",
    }),
  });

  root.replaceChildren(kpis, rulesCard, historyCard);
}

export async function renderEvents(root) {
  let offset = 0;
  const limit = 100;
  const { events = [] } = await api(`/api/events?limit=${limit}&offset=${offset}`);
  let allEvents = [...events];
  let severityFilter = "all";

  const container = el("div");
  const filterSelect = el(
    "select",
    {
      class: "select",
      "aria-label": "Filter severity",
      onChange: (e) => {
        severityFilter = e.target.value;
        draw();
      },
    },
    el("option", { value: "all", text: "All severities" }),
    el("option", { value: "info", text: "Info" }),
    el("option", { value: "warning", text: "Warning" }),
    el("option", { value: "critical", text: "Critical" }),
  );

  const draw = () => {
    const rows = allEvents.filter((e) => severityFilter === "all" || e.severity === severityFilter);
    const loadMoreBtn =
      allEvents.length >= offset + limit
        ? el(
            "button",
            {
              class: "btn btn-secondary btn-sm",
              type: "button",
              onClick: async () => {
                offset += limit;
                const next = await api(`/api/events?limit=${limit}&offset=${offset}`);
                allEvents = [...allEvents, ...(next.events || [])];
                draw();
              },
            },
            "Load older events",
          )
        : null;

    container.replaceChildren(
      card({
        title: "System Events",
        subtitle: `Showing ${rows.length} events`,
        iconName: "scroll-text",
        actions: loadMoreBtn,
        body: dataTable({
          columns: [
            { label: "Time", sortable: true, sortValue: (e) => e.recorded_at, render: (e) => formatDateTime(e.recorded_at), className: "tnum" },
            { label: "Type", sortable: true, sortValue: (e) => e.event_type, render: (e) => e.event_type, className: "mono" },
            { label: "Severity", sortable: true, sortValue: (e) => e.severity, render: (e) => statusBadge(e.severity) },
            { label: "Message", render: (e) => e.message },
          ],
          rows,
          searchable: true,
          searchPlaceholder: "Search events…",
          extraToolbar: filterSelect,
          emptyIcon: "scroll-text",
        }),
      }),
    );
  };

  draw();
  root.replaceChildren(container);
}

export async function renderSettings(root) {
  const [sysData, diagData, healthData] = await Promise.all([
    api("/api/system"),
    api("/api/diagnostics"),
    api("/api/health"),
  ]);

  const sys = sysData.system || {};
  const sysItems = [
    ["Hostname", sys.hostname || "—"],
    ["Operating System", sys.os || "—"],
    ["Kernel", sys.kernel || "—"],
    ["Architecture", sys.architecture || "—"],
    ["CPU Cores", sys.cpu_count ?? "—"],
    ["Uptime", formatUptime(sys.uptime_seconds)],
    ["Boot Time", sys.boot_time ? formatDateTime(sys.boot_time * 1000) : "—"],
    ["Schema Version", healthData.schema_version ?? "—"],
    ["App Version", `v${__APP_VERSION__}`],
  ];

  const hostCard = card({
    title: "Host & Platform Information",
    subtitle: "Detected hardware and OS configuration",
    iconName: "server",
    body: el(
      "div",
      { class: "kv-list" },
      sysItems.map(([k, v]) => el("div", { class: "kv-item" }, el("div", { class: "kv-key", text: k }), el("div", { class: "kv-val mono", text: String(v) }))),
    ),
  });

  const COLLECTOR_DESCRIPTIONS = {
    cpu: "Reads processor load and per-core usage",
    memory: "Reads RAM, cache, and swap usage",
    disk: "Reads drive space and disk read/write activity",
    network: "Reads download/upload speeds and interface errors",
    processes: "Tracks top programs by memory and CPU",
    docker: "Monitors running Docker containers (read-only)",
    system: "Reads server hostname, OS, kernel, and uptime",
    sensors: "Reads hardware & CPU temperature sensors",
    services: "Checks monitored website/app URLs",
    alerts: "Evaluates alert rules against live metrics",
    retention: "Cleans up old raw history data automatically",
  };

  const collectorRows = Object.entries(diagData.collectors || {}).map(([name, info]) => ({
    name,
    description: COLLECTOR_DESCRIPTIONS[name] || "Background monitoring task",
    status: info?.error ? "error" : "ok",
    updated: info?.last_success || info?.updated_at || info?.last_success_at || null,
    error: info?.error || "Running normally",
  }));

  const diagCard = card({
    title: "Background Monitors (Collectors)",
    subtitle: `Database: ${diagData.database || "unknown"} · Automated workers collecting server stats`,
    iconName: "settings",
    body: dataTable({
      columns: [
        { label: "Monitor", sortable: true, sortValue: (r) => r.name, render: (r) => r.name, className: "mono" },
        { label: "What it does", render: (r) => r.description },
        { label: "Status", render: (r) => statusBadge(r.status) },
        { label: "Last Run", render: (r) => formatDateTime(r.updated), className: "tnum" },
        { label: "Details", render: (r) => r.error },
      ],
      rows: collectorRows,
      emptyTitle: "No collector diagnostics yet",
      emptyIcon: "settings",
    }),
  });

  root.replaceChildren(hostCard, diagCard);
}
