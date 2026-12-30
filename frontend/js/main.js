import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "../css/style.css";
import { setAuthHandler } from "./api.js";
import { hydrateIcons, icon } from "./icons.js";
import { renderCpu, renderMemory, renderNetwork, renderStorage } from "./pages/metrics.js";
import { renderAlerts, renderEvents, renderSettings } from "./pages/operations.js";
import { renderOverview } from "./pages/overview.js";
import { renderApplications, renderDocker, renderProcesses } from "./pages/workloads.js";
import { destroyAllCharts, errorPanel, loadingSkeleton } from "./ui.js";

const ROUTES = {
  overview: { title: "Overview", subtitle: "System health and live resource telemetry", render: renderOverview },
  cpu: { title: "CPU", subtitle: "Processor utilization and per-core breakdown", render: renderCpu },
  memory: { title: "Memory", subtitle: "RAM, cache, and swap allocation", render: renderMemory },
  storage: { title: "Storage", subtitle: "Mounted filesystems and disk usage", render: renderStorage },
  network: { title: "Network", subtitle: "Interface throughput and error counters", render: renderNetwork },
  docker: { title: "Docker", subtitle: "Container runtime status and resource usage", render: renderDocker },
  processes: { title: "Processes", subtitle: "Top processes by resident memory", render: renderProcesses },
  applications: { title: "Applications", subtitle: "HTTP(S) endpoint health checks", render: renderApplications },
  alerts: { title: "Alerts", subtitle: "Threshold rules and incident history", render: renderAlerts },
  events: { title: "Events", subtitle: "System and collector event log", render: renderEvents },
  settings: { title: "Settings", subtitle: "Host details and collector diagnostics", render: renderSettings },
};

const appShell = document.querySelector("#app-shell");
const sidebar = document.querySelector("#sidebar");
const sidebarBackdrop = document.querySelector("#sidebar-backdrop");
const sidebarToggle = document.querySelector("#sidebar-toggle");
const mobileMenuBtn = document.querySelector("#mobile-menu-btn");
const pageRoot = document.querySelector("#page-root");
const pageTitle = document.querySelector("#page-title");
const pageSubtitle = document.querySelector("#page-subtitle");
const hostPill = document.querySelector("#host-pill");
const hostPillName = document.querySelector("#host-pill-name");
const connPill = document.querySelector("#connection");
const connText = document.querySelector("#connection-text");
const loginPanel = document.querySelector("#login-panel");
const loginError = document.querySelector("#login-error");
const logoutBtn = document.querySelector("#logout");
const refreshBtn = document.querySelector("#refresh-btn");
const modalRoot = document.querySelector("#modal-root");

const state = {
  route: "overview",
  range: "1h",
  overviewRange: "15m",
  reload: () => navigate(state.route, { silent: false }),
};

let stream;

setAuthHandler(() => {
  loginPanel.hidden = false;
  logoutBtn.hidden = true;
});

function setSidebarCollapsed(collapsed) {
  appShell.classList.toggle("sidebar-collapsed", collapsed);
  localStorage.setItem("ctug.sidebarCollapsed", collapsed ? "1" : "0");
  sidebarToggle.replaceChildren(icon(collapsed ? "panel-left-open" : "panel-left-close", 16));
}

function setMobileDrawer(open) {
  sidebar.classList.toggle("open", open);
  sidebarBackdrop.hidden = !open;
}

sidebarToggle.addEventListener("click", () => {
  setSidebarCollapsed(!appShell.classList.contains("sidebar-collapsed"));
});
mobileMenuBtn.addEventListener("click", () => setMobileDrawer(true));
sidebarBackdrop.addEventListener("click", () => setMobileDrawer(false));

function setConnection(online, text) {
  connPill.classList.toggle("online", online);
  connPill.classList.toggle("offline", !online);
  connText.textContent = text;
}

async function checkBackend() {
  try {
    const res = await fetch("/api/health");
    if (!res.ok) throw new Error();
    const health = await res.json();
    setConnection(true, `Live · schema ${health.schema_version ?? "ok"}`);
  } catch {
    setConnection(false, "Backend unavailable");
  }
}

function connectStream() {
  if (stream) return;
  stream = new EventSource("/api/stream");
  stream.onopen = () => setConnection(true, "Live stream");
  stream.onmessage = () => {
    if (["overview", "network"].includes(state.route) && modalRoot.hidden && loginPanel.hidden) {
      navigate(state.route, { silent: true });
    }
  };
  stream.addEventListener("error", () => setConnection(false, "Reconnecting…"));
}

async function navigate(rawRoute, { silent = false } = {}) {
  const route = ROUTES[rawRoute] ? rawRoute : "overview";
  const def = ROUTES[route];
  state.route = route;

  pageTitle.textContent = def.title;
  pageSubtitle.textContent = def.subtitle;
  document.querySelectorAll(".nav-link").forEach((link) => {
    link.classList.toggle("active", link.dataset.route === route);
  });

  if (!silent) {
    destroyAllCharts();
    pageRoot.replaceChildren(loadingSkeleton(5));
  }

  try {
    await def.render(pageRoot, state, (hostname) => {
      if (hostname) {
        hostPillName.textContent = hostname;
        hostPill.hidden = false;
      }
    });
    logoutBtn.hidden = false;
    connectStream();
  } catch (err) {
    if (err.message === "Authentication required") return;
    if (!silent) {
      pageRoot.replaceChildren(errorPanel(err.message || "Unable to load monitoring data.", () => navigate(route)));
    }
  }
}

document.querySelector("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  loginError.hidden = true;
  const form = new FormData(e.currentTarget);
  const res = await fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: form.get("username"), password: form.get("password") }),
  });
  if (!res.ok) {
    loginError.textContent = res.status === 429 ? "Too many attempts. Try again later." : "Invalid username or password.";
    loginError.hidden = false;
    return;
  }
  loginPanel.hidden = true;
  e.currentTarget.reset();
  await navigate(state.route);
});

logoutBtn.addEventListener("click", async () => {
  await fetch("/api/logout", { method: "POST" });
  stream?.close();
  stream = undefined;
  loginPanel.hidden = false;
  logoutBtn.hidden = true;
});

refreshBtn.addEventListener("click", () => navigate(state.route));

document.querySelectorAll(".nav-link").forEach((link) => {
  link.addEventListener("click", (e) => {
    e.preventDefault();
    setMobileDrawer(false);
    location.hash = link.getAttribute("href");
  });
});

window.addEventListener("hashchange", () => {
  navigate(location.hash.slice(1) || "overview");
});

hydrateIcons();
document.querySelector("#app-version").textContent = `v${__APP_VERSION__}`;
setSidebarCollapsed(localStorage.getItem("ctug.sidebarCollapsed") === "1");
checkBackend();
navigate(location.hash.slice(1) || "overview");
