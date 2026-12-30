let onAuthRequired = () => {};

export function setAuthHandler(handler) {
  onAuthRequired = handler;
}

export async function api(path, options = {}) {
  const response = await fetch(path, options);
  if (response.status === 401) {
    onAuthRequired();
    throw new Error("Authentication required");
  }
  if (!response.ok) {
    let message = "Request failed";
    try {
      const payload = await response.json();
      if (payload?.detail) {
        if (Array.isArray(payload.detail)) {
          message = payload.detail.map((d) => (d.msg || "").replace(/^Value error,\s*/i, "") || JSON.stringify(d)).join("; ");
        } else {
          message = typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload.detail);
        }
      }
    } catch {
      // Ignore non-JSON error bodies
    }
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response.json();
}

export function formatBytes(bytes) {
  if (!Number.isFinite(bytes)) return "—";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit++;
  }
  return `${value.toFixed(unit ? 1 : 0)} ${units[unit]}`;
}

export function formatRate(bytesPerSec) {
  if (!Number.isFinite(bytesPerSec)) return "—";
  return `${formatBytes(bytesPerSec)}/s`;
}

export function formatPercent(value) {
  return Number.isFinite(value) ? `${value.toFixed(1)}%` : "—";
}

export function formatUptime(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "—";
  const d = Math.floor(seconds / 86400);
  const h = Math.floor((seconds % 86400) / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (d > 0) return `${d}d ${h}h ${m}m`;
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

export function formatDateTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
}

export function formatTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleTimeString();
}

export function thresholdTone(percent, warn = 75, crit = 90) {
  if (!Number.isFinite(percent)) return "";
  if (percent >= crit) return "crit";
  if (percent >= warn) return "warn";
  return "ok";
}
