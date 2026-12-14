const power = document.getElementById("power");
const stateLabel = document.getElementById("stateLabel");
const message = document.getElementById("message");
const deviceName = document.getElementById("deviceName");
const tunnelAddress = document.getElementById("tunnelAddress");
const endpoint = document.getElementById("endpoint");
const exitIP = document.getElementById("exitIP");
const errorEl = document.getElementById("error");
const fullTunnel = document.getElementById("fullTunnel");
const modeLabel = document.getElementById("modeLabel");

const labels = {
  disconnected: "已断开",
  connecting: "连接中",
  connected: "已连接",
  error: "出错",
};

let sessionToken = "";

async function api(path, options) {
  const headers = Object.assign({}, options && options.headers);
  if (sessionToken) {
    headers["X-Pathline-Token"] = sessionToken;
  }
  const res = await fetch(path, Object.assign({}, options, { headers }));
  const data = await res.json().catch(() => ({}));
  if (!res.ok && !data.state) {
    throw new Error(data.error || res.statusText);
  }
  return data;
}

function render(status) {
  const on = status.state === "connected" || status.state === "connecting";
  power.setAttribute("aria-checked", on ? "true" : "false");
  power.disabled = status.state === "connecting";
  stateLabel.textContent = labels[status.state] || status.state;
  message.textContent = status.message || "";
  deviceName.textContent = status.deviceName || "—";
  tunnelAddress.textContent = status.tunnelAddress || "—";
  endpoint.textContent = status.endpoint || "—";
  exitIP.textContent = status.exitIP || (on ? "由你的 VPS 决定" : "未连接");
  fullTunnel.checked = !!status.fullTunnel;
  document.body.classList.toggle("demo", !!status.demo);
  modeLabel.textContent = status.demo ? "演示模式（不转发流量）" : "本机开关";
  if (status.error) {
    errorEl.hidden = false;
    errorEl.textContent = status.error;
  } else {
    errorEl.hidden = true;
    errorEl.textContent = "";
  }
}

async function refresh() {
  const status = await api("/api/v1/status");
  render(status);
}

power.addEventListener("click", async () => {
  const on = power.getAttribute("aria-checked") === "true";
  const path = on ? "/api/v1/disconnect" : "/api/v1/connect";
  const status = await api(path, { method: "POST" });
  render(status);
});

fullTunnel.addEventListener("change", async () => {
  const status = await api("/api/v1/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fullTunnel: fullTunnel.checked }),
  });
  render(status);
});

async function boot() {
  const session = await api("/api/v1/session");
  sessionToken = session.token || "";
  await refresh();
  setInterval(refresh, 2000);
}

boot();
