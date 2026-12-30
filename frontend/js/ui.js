import Chart from "chart.js/auto";
import { icon } from "./icons.js";

const chartRegistry = new Set();

export function destroyAllCharts() {
  chartRegistry.forEach((c) => c.destroy());
  chartRegistry.clear();
}

export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value == null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = String(value);
    else if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else if (value === true) node.setAttribute(key, "");
    else node.setAttribute(key, String(value));
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

export function card({ title, subtitle, iconName, actions, body }) {
  const headerLeft = el(
    "div",
    { class: "card-title-group" },
    iconName ? icon(iconName, 17) : null,
    el("div", {}, title ? el("h2", { text: title }) : null, subtitle ? el("p", { class: "card-subtitle", text: subtitle }) : null),
  );
  const header = title || actions ? el("div", { class: "card-header" }, headerLeft, actions || null) : null;
  return el("section", { class: "card" }, header, body);
}

export function infoTip(text) {
  if (!text) return null;
  return el("span", { class: "help-tip", title: text, "aria-label": text, tabindex: "0" }, icon("info", 13));
}

export function kpiCard({ label, value, subtext, iconName, progress, tone = "", tip = "" }) {
  const bar =
    progress != null
      ? el(
          "div",
          { class: "progress-track" },
          el("div", { class: `progress-fill ${tone}`, style: `width: ${Math.max(0, Math.min(100, progress))}%` }),
        )
      : null;

  return el(
    "article",
    { class: "kpi-card" },
    el(
      "div",
      { class: "kpi-top" },
      el("span", { class: "kpi-label" }, label, infoTip(tip)),
      iconName ? el("span", { class: "kpi-icon" }, icon(iconName, 15)) : null,
    ),
    el("strong", { class: "kpi-value tnum", text: value ?? "—" }),
    bar,
    el("span", { class: "kpi-sub", text: subtext ?? "" }),
  );
}

export function statusBadge(status, customLabel) {
  const normalized = String(status || "unknown").toLowerCase();
  let cls = "badge";
  let iconName = "info";
  if (["up", "running", "healthy", "online", "ok", "resolved", "yes", "enabled"].includes(normalized)) {
    cls += " badge-ok";
    iconName = "check-circle";
  } else if (["warning", "degraded", "restarting", "paused", "warming up"].includes(normalized)) {
    cls += " badge-warn";
    iconName = "alert-triangle";
  } else if (["down", "critical", "unhealthy", "active", "error", "exited", "dead"].includes(normalized)) {
    cls += " badge-crit";
    iconName = "x-circle";
  } else if (["info"].includes(normalized)) {
    cls += " badge-info";
  }
  return el("span", { class: cls }, icon(iconName, 12), customLabel ?? (status || "unknown"));
}

export function rangeSelect(value, includeExtended, onChange) {
  const ranges = [
    ["15m", "Last 15m"],
    ["1h", "Last 1h"],
    ["6h", "Last 6h"],
    ["24h", "Last 24h"],
    ["7d", "Last 7d"],
  ];
  if (includeExtended) ranges.push(["30d", "Last 30d"], ["90d", "Last 90d"]);
  const valid = ranges.some(([v]) => v === value) ? value : "7d";
  const select = el(
    "select",
    { class: "select", "aria-label": "Time range", onChange: (e) => onChange(e.target.value) },
    ranges.map(([val, label]) => {
      const opt = el("option", { value: val, text: label });
      if (val === valid) opt.selected = true;
      return opt;
    }),
  );
  return select;
}

const CHART_COLORS = ["#e95420", "#0369a1", "#15803d", "#b45309", "#7c3aed", "#0f766e"];

export function renderChart(container, { labels, datasets, percent = false, tall = false, emptyText = "No historical samples yet." }) {
  container.replaceChildren();
  const hasData = labels.length > 0 && datasets.some((d) => d.data.some((v) => v != null));
  if (!hasData) {
    container.append(el("div", { class: "chart-empty" }, icon("activity", 22), el("span", { text: emptyText })));
    return null;
  }
  const wrap = el("div", { class: tall ? "chart-wrap tall" : "chart-wrap" });
  const canvas = el("canvas", { "aria-label": "Metric history chart" });
  wrap.append(canvas);
  container.append(wrap);

  const chart = new Chart(canvas, {
    type: "line",
    data: {
      labels,
      datasets: datasets.map((ds, i) => ({
        fill: datasets.length === 1,
        backgroundColor: datasets.length === 1 ? "rgba(233, 84, 32, 0.08)" : "transparent",
        borderColor: CHART_COLORS[i % CHART_COLORS.length],
        borderWidth: 2,
        pointRadius: 0,
        pointHoverRadius: 4,
        tension: 0.22,
        ...ds,
      })),
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { grid: { display: false }, ticks: { maxTicksLimit: 8, color: "#78716c", font: { size: 11 } } },
        y: {
          min: percent ? 0 : undefined,
          max: percent ? 100 : undefined,
          grid: { color: "#ecebe9" },
          ticks: { color: "#78716c", font: { size: 11 } },
        },
      },
      plugins: {
        legend: { display: datasets.length > 1, position: "top", align: "end", labels: { boxWidth: 10, usePointStyle: true, font: { size: 12 } } },
        tooltip: { backgroundColor: "#1c1917", padding: 10, cornerRadius: 6 },
      },
    },
  });
  chartRegistry.add(chart);
  return chart;
}

export function dataTable({ columns, rows, emptyTitle = "No data available", emptyText = "Items will appear here once collected.", emptyIcon = "info", searchable = false, searchPlaceholder = "Filter…", extraToolbar = null }) {
  const wrap = el("div");
  let query = "";
  let sortCol = null;
  let sortDir = 1;

  const tbody = el("tbody");
  const tableEl = el("table", { class: "data-table" });
  const thead = el("thead");
  const headRow = el("tr");

  const renderBody = () => {
    tbody.replaceChildren();
    let filtered = rows;
    if (query) {
      const q = query.toLowerCase();
      filtered = rows.filter((row) =>
        columns.some((col, idx) => {
          const raw = col.searchValue ? col.searchValue(row) : row[idx];
          return raw != null && String(raw).toLowerCase().includes(q);
        }),
      );
    }
    if (sortCol !== null) {
      const col = columns[sortCol];
      filtered = [...filtered].sort((a, b) => {
        const va = col.sortValue ? col.sortValue(a) : a[sortCol];
        const vb = col.sortValue ? col.sortValue(b) : b[sortCol];
        if (va == null && vb == null) return 0;
        if (va == null) return 1;
        if (vb == null) return -1;
        if (typeof va === "number" && typeof vb === "number") return (va - vb) * sortDir;
        return String(va).localeCompare(String(vb)) * sortDir;
      });
    }
    if (!filtered.length) {
      tbody.append(
        el(
          "tr",
          {},
          el(
            "td",
            { colspan: columns.length },
            el("div", { class: "empty-state" }, icon(emptyIcon, 22), el("strong", { text: emptyTitle }), el("span", { text: emptyText })),
          ),
        ),
      );
      return;
    }
    for (const row of filtered) {
      const tr = el("tr");
      columns.forEach((col, idx) => {
        const val = col.render ? col.render(row) : row[idx];
        const td = el("td", { class: col.className || "" });
        if (val instanceof Node) td.append(val);
        else td.textContent = val == null || val === "" ? "—" : String(val);
        tr.append(td);
      });
      tbody.append(tr);
    }
  };

  columns.forEach((col, idx) => {
    const th = el("th", { class: col.sortable ? "sortable" : "" });
    const inner = el("span", { class: "th-inner" }, col.label, col.sortable ? icon("arrow-up-down", 12) : null);
    th.append(inner);
    if (col.sortable) {
      th.addEventListener("click", () => {
        if (sortCol === idx) sortDir *= -1;
        else {
          sortCol = idx;
          sortDir = 1;
        }
        renderBody();
      });
    }
    headRow.append(th);
  });

  thead.append(headRow);
  tableEl.append(thead, tbody);

  if (searchable || extraToolbar) {
    const toolbar = el("div", { class: "toolbar" });
    if (searchable) {
      const input = el("input", {
        class: "input",
        type: "search",
        placeholder: searchPlaceholder,
        "aria-label": searchPlaceholder,
        onInput: (e) => {
          query = e.target.value.trim();
          renderBody();
        },
      });
      toolbar.append(el("div", { class: "search-box" }, el("span", { class: "search-icon" }, icon("search", 14)), input));
    }
    if (extraToolbar) toolbar.append(extraToolbar);
    wrap.append(toolbar);
  }

  renderBody();
  wrap.append(el("div", { class: "table-scroll" }, tableEl));
  return wrap;
}

export function loadingSkeleton(lines = 4) {
  return el(
    "section",
    { class: "card form-stack" },
    Array.from({ length: lines }, (_, i) => el("div", { class: "skeleton", style: `width: ${i === 0 ? "40%" : "100%"}` })),
  );
}

export function errorPanel(message, onRetry) {
  return el(
    "section",
    { class: "card empty-state" },
    icon("alert-triangle", 24),
    el("strong", { text: "Unable to load data" }),
    el("span", { text: message }),
    onRetry ? el("button", { class: "btn btn-secondary btn-sm", type: "button", onClick: onRetry }, icon("refresh-cw", 14), "Retry") : null,
  );
}

export function openModal({ title, body, wide = false, confirmLabel, danger = false, onConfirm }) {
  const root = document.querySelector("#modal-root");
  const close = () => {
    root.hidden = true;
    root.replaceChildren();
  };
  const cardEl = el(
    "div",
    { class: wide ? "modal-card wide" : "modal-card" },
    el(
      "div",
      { class: "modal-head" },
      el("h2", { text: title }),
      el("button", { class: "icon-btn", type: "button", "aria-label": "Close modal", onClick: close }, icon("x", 18)),
    ),
    body,
    confirmLabel
      ? el(
          "div",
          { class: "modal-foot" },
          el("button", { class: "btn btn-secondary", type: "button", text: "Cancel", onClick: close }),
          el("button", {
            class: `btn ${danger ? "btn-danger" : "btn-primary"}`,
            type: "button",
            text: confirmLabel,
            onClick: async () => {
              await onConfirm?.(close);
            },
          }),
        )
      : null,
  );
  root.replaceChildren(cardEl);
  root.hidden = false;
  root.onclick = (e) => {
    if (e.target === root) close();
  };
  return close;
}

export function toast(message, type = "ok") {
  const root = document.querySelector("#toast-root");
  const item = el("div", { class: `toast ${type}` }, icon(type === "crit" ? "x-circle" : "check-circle", 15), message);
  root.append(item);
  setTimeout(() => item.remove(), 3500);
}
