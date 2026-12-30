import { formatRate } from "./api.js";
import { icon } from "./icons.js";
import { card, el, statusBadge } from "./ui.js";

function formatPps(pps) {
  if (!Number.isFinite(pps)) return "Measuring…";
  if (pps >= 1000) return `${(pps / 1000).toFixed(1)}k pkt/s`;
  return `${pps.toFixed(pps >= 10 ? 0 : 1)} pkt/s`;
}

function packetDots(direction, pps) {
  if (!Number.isFinite(pps) || pps <= 0.05) return [];
  // Scale active packet dots (1..5) and animation speed (0.7s..2.6s) from real pkt/s
  const count = Math.min(5, Math.max(1, Math.ceil(Math.log10(pps + 1) * 2)));
  const dur = Math.max(0.7, Math.min(2.6, 2.6 - Math.log10(pps + 1) * 0.55));
  return Array.from({ length: count }, (_, i) =>
    el("span", {
      class: `flow-packet ${direction}`,
      style: `--dur: ${dur.toFixed(2)}s; animation-delay: -${((dur / count) * i).toFixed(2)}s;`,
    }),
  );
}

export function renderPacketDiagram({ hostname, interfaces, selectedIface, onSelectIface, containersRunning = 0, appsUp = 0 }) {
  const activePool = interfaces.filter((i) => i.iface !== "lo");
  const pool = activePool.length ? activePool : interfaces;
  const current = pool.find((i) => i.iface === selectedIface) || pool[0] || {};

  const rxPps = current.rx_packets_per_second;
  const txPps = current.tx_packets_per_second;
  const rxBps = current.rx_bytes_per_second;
  const txBps = current.tx_bytes_per_second;
  const totalErrors = (current.rx_errors ?? 0) + (current.tx_errors ?? 0);

  const select = pool.length
    ? el(
        "select",
        {
          class: "select",
          "aria-label": "Select network interface",
          onChange: (e) => onSelectIface?.(e.target.value),
        },
        pool.map((item) => {
          const opt = el("option", { value: item.iface, text: item.iface });
          if (item.iface === current.iface) opt.selected = true;
          return opt;
        }),
      )
    : null;

  const rxIdle = !Number.isFinite(rxPps) || rxPps <= 0.05;
  const txIdle = !Number.isFinite(txPps) || txPps <= 0.05;

  const flow = el(
    "div",
    { class: "packet-flow" },
    el(
      "div",
      { class: "flow-node" },
      el("div", { class: "flow-node-icon" }, icon("globe", 20)),
      el("div", {}, el("strong", { text: "Internet" }), el("small", { class: "mono", text: current.iface ? `via ${current.iface}` : "External network" })),
    ),
    el(
      "div",
      { class: "flow-lanes" },
      el(
        "div",
        { class: "flow-lane" },
        el(
          "div",
          { class: "flow-lane-meta" },
          el("span", { class: "flow-lane-label" }, icon("arrow-down", 13), "Download (RX)"),
          el("span", { class: "tnum mono", text: `${formatPps(rxPps)} · ${formatRate(rxBps)}` }),
        ),
        el("div", { class: `flow-track${rxIdle ? " idle" : ""}` }, ...packetDots("rx", rxPps)),
      ),
      el(
        "div",
        { class: "flow-lane" },
        el(
          "div",
          { class: "flow-lane-meta" },
          el("span", { class: "flow-lane-label" }, icon("arrow-up", 13), "Upload (TX)"),
          el("span", { class: "tnum mono", text: `${formatPps(txPps)} · ${formatRate(txBps)}` }),
        ),
        el("div", { class: `flow-track${txIdle ? " idle" : ""}` }, ...packetDots("tx", txPps)),
      ),
    ),
    el(
      "div",
      { class: "flow-node" },
      el("div", { class: "flow-node-icon server" }, icon("server", 20)),
      el(
        "div",
        {},
        el("strong", { class: "mono", text: hostname || "Ubuntu Server" }),
        el("small", { text: `${containersRunning} containers · ${appsUp} apps up` }),
      ),
    ),
  );

  const actions = el(
    "div",
    { class: "toolbar-group" },
    statusBadge(totalErrors > 0 ? "warning" : "ok", totalErrors > 0 ? `${totalErrors} packet errors` : "0 packet errors"),
    select,
  );

  return card({
    title: "Live Network Packet Flow",
    subtitle: "Real-time packet & byte rates between Internet and server (updates every 5s)",
    iconName: "activity",
    actions,
    body: flow,
  });
}
