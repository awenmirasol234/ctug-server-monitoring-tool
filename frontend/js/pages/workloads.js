import { api, formatBytes, formatDateTime, formatPercent, formatTime } from "../api.js";
import { icon } from "../icons.js";
import { card, dataTable, el, kpiCard, openModal, renderChart, statusBadge, toast } from "../ui.js";

export async function renderDocker(root) {
  const { containers = [] } = await api("/api/docker/containers");
  const running = containers.filter((c) => c.state === "running").length;
  const stopped = containers.filter((c) => c.state !== "running").length;
  const unhealthy = containers.filter((c) => c.health === "unhealthy").length;

  const kpis = el(
    "section",
    { class: "kpi-grid" },
    kpiCard({ label: "Total Containers", value: containers.length, subtext: "Read-only Docker socket", iconName: "container" }),
    kpiCard({ label: "Running", value: running, subtext: "Active containers", iconName: "check-circle" }),
    kpiCard({ label: "Stopped", value: stopped, subtext: "Exited or paused", iconName: "power" }),
    kpiCard({ label: "Unhealthy", value: unhealthy, subtext: "Failing health checks", iconName: "alert-triangle", tone: unhealthy ? "crit" : "ok" }),
  );

  let stateFilter = "all";
  const filterSelect = el(
    "select",
    {
      class: "select",
      "aria-label": "Filter container state",
      onChange: (e) => {
        stateFilter = e.target.value;
        renderTable();
      },
    },
    el("option", { value: "all", text: "All states" }),
    el("option", { value: "running", text: "Running" }),
    el("option", { value: "stopped", text: "Stopped" }),
    el("option", { value: "unhealthy", text: "Unhealthy" }),
  );

  const tableWrap = el("div");
  const renderTable = () => {
    const filtered = containers.filter((c) => {
      if (stateFilter === "running") return c.state === "running";
      if (stateFilter === "stopped") return c.state !== "running";
      if (stateFilter === "unhealthy") return c.health === "unhealthy";
      return true;
    });
    tableWrap.replaceChildren(
      dataTable({
        columns: [
          { label: "Name", sortable: true, sortValue: (c) => c.name, render: (c) => c.name, className: "mono" },
          { label: "Image", sortable: true, sortValue: (c) => c.image, render: (c) => c.image, className: "mono" },
          { label: "State", sortable: true, sortValue: (c) => c.state, render: (c) => statusBadge(c.state) },
          { label: "Health", sortable: true, sortValue: (c) => c.health || "", render: (c) => (c.health ? statusBadge(c.health) : "—") },
          { label: "CPU", sortable: true, sortValue: (c) => c.metrics?.cpu_percent, render: (c) => formatPercent(c.metrics?.cpu_percent), className: "tnum" },
          { label: "Memory", sortable: true, sortValue: (c) => c.metrics?.memory_bytes, render: (c) => formatBytes(c.metrics?.memory_bytes), className: "tnum" },
          { label: "Net RX / TX", render: (c) => `${formatBytes(c.metrics?.network_rx_bytes)} / ${formatBytes(c.metrics?.network_tx_bytes)}`, className: "tnum" },
          { label: "Block R / W", render: (c) => `${formatBytes(c.metrics?.block_read_bytes)} / ${formatBytes(c.metrics?.block_write_bytes)}`, className: "tnum" },
          { label: "Restarts", sortable: true, sortValue: (c) => c.restart_count, render: (c) => c.restart_count ?? 0, className: "tnum" },
          {
            label: "History",
            render: (c) =>
              el(
                "button",
                {
                  class: "btn btn-ghost btn-sm",
                  type: "button",
                  title: "View container history",
                  onClick: () => showContainerHistory(c),
                },
                icon("history", 14),
                "History",
              ),
          },
        ],
        rows: filtered,
        searchable: true,
        searchPlaceholder: "Search container or image…",
        extraToolbar: filterSelect,
        emptyTitle: "No containers found",
        emptyText: "Connect Docker or adjust your filter.",
        emptyIcon: "container",
      }),
    );
  };

  renderTable();
  const tableCard = card({
    title: "Docker Containers",
    subtitle: "Read-only container telemetry",
    iconName: "container",
    body: tableWrap,
  });

  root.replaceChildren(kpis, tableCard);
}

async function showContainerHistory(container) {
  const body = el("div", { class: "form-stack" }, el("p", { class: "muted-text", text: "Loading container metrics…" }));
  openModal({ title: `${container.name} · History`, body, wide: true });
  try {
    const { history = [] } = await api(`/api/docker/containers/${encodeURIComponent(container.id)}?limit=120`);
    const chartBox = el("div");
    body.replaceChildren(
      el("div", { class: "muted-text mono", text: container.image }),
      chartBox,
    );
    renderChart(chartBox, {
      labels: history.map((h) => formatTime(h.recorded_at)),
      datasets: [{ label: "CPU %", data: history.map((h) => h.cpu_percent) }],
      percent: true,
    });
  } catch (err) {
    body.replaceChildren(el("p", { class: "form-error", text: err.message }));
  }
}

export async function renderProcesses(root) {
  const { processes = [] } = await api("/api/processes");
  const tableCard = card({
    title: "Top Processes",
    subtitle: `Top ${processes.length} programs using the most memory right now`,
    iconName: "activity",
    body: dataTable({
      columns: [
        { label: "PID", sortable: true, sortValue: (p) => p.pid, render: (p) => p.pid, className: "mono tnum" },
        { label: "Name", sortable: true, sortValue: (p) => p.name, render: (p) => p.name, className: "mono" },
        { label: "User", sortable: true, sortValue: (p) => p.user, render: (p) => p.user },
        { label: "CPU %", sortable: true, sortValue: (p) => p.cpu_percent, render: (p) => formatPercent(p.cpu_percent), className: "tnum" },
        { label: "Resident Memory", sortable: true, sortValue: (p) => p.resident_bytes, render: (p) => formatBytes(p.resident_bytes), className: "tnum" },
      ],
      rows: processes,
      searchable: true,
      searchPlaceholder: "Filter PID, name, or user…",
      emptyIcon: "activity",
    }),
  });
  root.replaceChildren(tableCard);
}

export async function renderApplications(root, state) {
  const { services = [] } = await api("/api/services");
  const upCount = services.filter((s) => s.status === "up").length;
  const downCount = services.filter((s) => s.status === "down").length;

  const kpis = el(
    "section",
    { class: "kpi-grid" },
    kpiCard({ label: "Monitored Apps", value: services.length, subtext: "HTTP(S) health checks", iconName: "globe" }),
    kpiCard({ label: "Healthy (Up)", value: upCount, subtext: "Passing checks", iconName: "check-circle" }),
    kpiCard({ label: "Down", value: downCount, subtext: "Failing checks", iconName: "x-circle", tone: downCount ? "crit" : "ok" }),
    kpiCard({ label: "Disabled", value: services.filter((s) => !s.enabled).length, subtext: "Paused monitors", iconName: "power" }),
  );

  const openServiceModal = (existing = null) => {
    const errEl = el("p", { class: "form-error", hidden: true });
    const form = el(
      "form",
      { class: "form-stack" },
      el("label", { class: "field" }, el("span", { text: "Display name" }), el("input", { name: "name", required: true, value: existing?.name || "", placeholder: "e.g. Public Website" })),
      el("label", { class: "field" }, el("span", { text: "Website / App URL" }), el("input", { name: "url", type: "url", required: true, value: existing?.url || "", placeholder: "http://localhost:4000/" }), el("span", { class: "field-hint", text: "Any page or /health URL (public or local like http://localhost:4000/)." })),
      el(
        "div",
        { class: "field" },
        el("span", { text: "Check mode (for apps with or without /health)" }),
        el(
          "div",
          { class: "preset-row" },
          [
            ["Standard (200)", "200"],
            ["Page / Redirect (200-399)", "200-399"],
            ["Alive / No Health Ping (200-499)", "200-499"],
          ].map(([label, code]) =>
            el("button", {
              class: "preset-chip",
              type: "button",
              text: label,
              onClick: () => {
                form.elements.expected_status.value = code;
              },
            }),
          ),
        ),
      ),
      el(
        "div",
        { class: "form-grid" },
        el("label", { class: "field" }, el("span", { text: "Expected HTTP code" }), el("input", { name: "expected_status", required: true, value: existing?.expected_status || "200", placeholder: "200 or 200-499" }), el("span", { class: "field-hint", text: "Use 200-499 if app has no /health" })),
        el("label", { class: "field" }, el("span", { text: "Check every (sec)" }), el("input", { name: "interval_seconds", type: "number", min: 30, max: 86400, required: true, value: existing?.interval_seconds ?? 30 }), el("span", { class: "field-hint", text: "Minimum 30 seconds" })),
        el("label", { class: "field" }, el("span", { text: "Timeout (sec)" }), el("input", { name: "timeout_seconds", type: "number", min: 1, max: 10, required: true, value: existing?.timeout_seconds ?? 5 }), el("span", { class: "field-hint", text: "1 to 10 seconds" })),
      ),
      el("label", { class: "field" }, el("span", { text: "Expected body substring (optional)" }), el("input", { name: "expected_body", value: existing?.expected_body || "", placeholder: "Optional text to match" })),
      errEl,
    );

    openModal({
      title: existing ? `Edit ${existing.name}` : "Add Health Check",
      body: form,
      confirmLabel: existing ? "Save changes" : "Add service",
      onConfirm: async (close) => {
        if (!form.reportValidity()) return;
        const fd = new FormData(form);
        const payload = {
          name: fd.get("name").trim(),
          url: fd.get("url").trim(),
          expected_status: fd.get("expected_status").trim(),
          expected_body: fd.get("expected_body").trim() || null,
          interval_seconds: Number(fd.get("interval_seconds")),
          timeout_seconds: Number(fd.get("timeout_seconds")),
        };
        try {
          if (existing) {
            await api(`/api/services/${existing.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
            toast("Service updated");
          } else {
            await api("/api/services", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
            toast("Service added");
          }
          close();
          state.reload();
        } catch (err) {
          errEl.textContent = err.message;
          errEl.hidden = false;
        }
      },
    });
  };

  const tableCard = card({
    title: "Monitored Applications",
    subtitle: "HTTP endpoint availability and latency checks",
    iconName: "globe",
    actions: el(
      "button",
      { class: "btn btn-primary btn-sm", type: "button", onClick: () => openServiceModal(null) },
      icon("plus", 14),
      "Add health check",
    ),
    body: dataTable({
      columns: [
        { label: "Name", sortable: true, sortValue: (s) => s.name, render: (s) => s.name },
        { label: "URL", sortable: true, sortValue: (s) => s.url, render: (s) => s.url, className: "mono" },
        { label: "Status", sortable: true, sortValue: (s) => s.status, render: (s) => statusBadge(s.enabled ? s.status || "unknown" : "disabled", s.enabled ? s.status || "pending" : "disabled") },
        { label: "HTTP", sortable: true, sortValue: (s) => s.status_code, render: (s) => s.status_code ?? "—", className: "mono tnum" },
        { label: "Response", sortable: true, sortValue: (s) => s.response_time_ms, render: (s) => (s.response_time_ms == null ? "—" : `${s.response_time_ms.toFixed(0)} ms`), className: "tnum" },
        { label: "Failures", sortable: true, sortValue: (s) => s.consecutive_failures, render: (s) => s.consecutive_failures ?? 0, className: "tnum" },
        {
          label: "Actions",
          render: (s) =>
            el(
              "div",
              { class: "table-actions" },
              el("button", { class: "icon-btn", type: "button", title: "Check history", "aria-label": "Check history", onClick: () => showServiceHistory(s) }, icon("history", 15)),
              el("button", { class: "icon-btn", type: "button", title: "Edit service", "aria-label": "Edit service", onClick: () => openServiceModal(s) }, icon("pencil", 15)),
              el(
                "button",
                {
                  class: "icon-btn",
                  type: "button",
                  title: s.enabled ? "Disable" : "Enable",
                  "aria-label": s.enabled ? "Disable service" : "Enable service",
                  onClick: async () => {
                    await api(`/api/services/${s.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled: !s.enabled }) });
                    toast(s.enabled ? "Service disabled" : "Service enabled");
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
                  title: "Delete service",
                  "aria-label": "Delete service",
                  onClick: () =>
                    openModal({
                      title: "Delete Health Check",
                      body: el("p", { text: `Remove "${s.name}" and its check history?` }),
                      confirmLabel: "Delete",
                      danger: true,
                      onConfirm: async (close) => {
                        await api(`/api/services/${s.id}`, { method: "DELETE" });
                        toast("Service deleted");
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
      rows: services,
      searchable: true,
      searchPlaceholder: "Search applications…",
      emptyTitle: "No applications configured",
      emptyText: "Add an HTTP(S) endpoint to start monitoring availability.",
      emptyIcon: "globe",
    }),
  });

  root.replaceChildren(kpis, tableCard);
}

async function showServiceHistory(service) {
  const body = el("div", { class: "form-stack" }, el("p", { class: "muted-text", text: "Loading check history…" }));
  openModal({ title: `${service.name} · Recent Checks`, body, wide: true });
  try {
    const { checks = [] } = await api(`/api/services/${service.id}/history?limit=100`);
    body.replaceChildren(
      dataTable({
        columns: [
          { label: "Checked", render: (c) => formatDateTime(c.checked_at), className: "tnum" },
          { label: "Status", render: (c) => statusBadge(c.status) },
          { label: "HTTP", render: (c) => c.status_code ?? "—", className: "mono tnum" },
          { label: "Response", render: (c) => (c.response_time_ms == null ? "—" : `${c.response_time_ms.toFixed(0)} ms`), className: "tnum" },
          { label: "Failure", render: (c) => c.error_message || "—" },
        ],
        rows: [...checks].reverse(),
      }),
    );
  } catch (err) {
    body.replaceChildren(el("p", { class: "form-error", text: err.message }));
  }
}
