const listEl = document.getElementById("gameList");
const detailEl = document.getElementById("gameDetail");
const statusLine = document.getElementById("statusLine");
const refreshBtn = document.getElementById("refreshBtn");
let selectedId = null;

const STATS = [
  ["fieldGoalPct", "投篮命中率"],
  ["threePointFieldGoalPct", "三分命中率"],
  ["freeThrowPct", "罚球命中率"],
  ["totalRebounds", "篮板"],
  ["assists", "助攻"],
  ["turnovers", "失误"],
  ["fouls", "犯规"],
];

function stateLabel(game) {
  if (game.state === "in") return `第${game.period || "-"}节 ${game.clock || ""}`.trim();
  if (game.completed) return "已结束";
  if (game.state === "post") return game.status || "未完成";
  return "未开赛";
}

function scoreText(game, side) {
  if (game.state === "pre") return "-";
  const value = side && side.score;
  return value === undefined || value === null || value === "" ? "-" : value;
}

function renderList(games) {
  if (!games.length) {
    listEl.innerHTML = '<p class="empty" style="padding:16px">当前窗口没有取到比赛。</p>';
    return;
  }
  listEl.innerHTML = games.map((game) => {
    const home = game.home || {};
    const away = game.away || {};
    const active = game.id === selectedId ? " active" : "";
    return `<button class="game${active}" data-id="${game.id}">
      <strong>${away.name || ""} ${scoreText(game, away)} : ${scoreText(game, home)} ${home.name || ""}</strong>
      <span>${stateLabel(game)} · ${formatTime(game.tipoff)}</span>
    </button>`;
  }).join("");
}

function renderDetail(game) {
  const home = game.home || {};
  const away = game.away || {};
  const box = game.box || {};
  const rows = STATS.map(([key, label]) => {
    const left = game.state === "pre" ? "待开赛" : formatStat(key, (box.away || {})[key]);
    const right = game.state === "pre" ? "待开赛" : formatStat(key, (box.home || {})[key]);
    return `<tr><td>${label}</td><td>${left}</td><td>${right}</td></tr>`;
  }).join("");
  const quarterRows = Math.max((away.periods || []).length, (home.periods || []).length);
  const quarters = game.state === "pre"
    ? `<tr><td colspan="3">待开赛</td></tr>`
    : Array.from({ length: quarterRows }, (_, index) =>
      `<tr><td>第${index + 1}节</td><td>${escapeHtml((away.periods || [])[index] || "-")}</td><td>${escapeHtml((home.periods || [])[index] || "-")}</td></tr>`
    ).join("") || `<tr><td colspan="3">节次得分缺失</td></tr>`;
  const injuries = (game.injuries || []).map((item) =>
    `<li>${escapeHtml(item.team)} · ${escapeHtml(item.player)} · ${escapeHtml(item.status)} · ${escapeHtml(item.reason)} · ${escapeHtml(formatTime(item.updated))}</li>`
  ).join("") || "<li>伤病名单缺失或为空</li>";
  const missing = (game.missing || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  detailEl.innerHTML = `
    <p class="muted">${escapeHtml(stateLabel(game))} · 来源 ESPN</p>
    <div class="score">${escapeHtml(away.name || "")} ${scoreText(game, away)} : ${scoreText(game, home)} ${escapeHtml(home.name || "")}</div>
    <h2>节次得分</h2>
    <table>
      <thead><tr><th>节次</th><th>${escapeHtml(away.name || "客队")}</th><th>${escapeHtml(home.name || "主队")}</th></tr></thead>
      <tbody>${quarters}</tbody>
    </table>
    <h2>技术统计</h2>
    <table>
      <thead><tr><th>项目</th><th>${escapeHtml(away.name || "客队")}</th><th>${escapeHtml(home.name || "主队")}</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <h2>伤病</h2>
    <ul>${injuries}</ul>
    <h2>缺失</h2>
    <ul>${missing}</ul>
  `;
}

function formatTime(value) {
  if (!value) return "时间缺失";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

function formatStat(key, value) {
  if (value === undefined || value === null || value === "") return "缺失";
  if (key.endsWith("Pct")) return `${value}%`;
  return String(value);
}

function escapeHtml(value) {
  return String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

async function loadStatus() {
  const data = await (await fetch("/api/status")).json();
  const statusText = data.status === "ready" ? "已更新" : data.status === "refreshing" ? "正在刷新" : data.status;
  statusLine.textContent = `${statusText} · ${data.game_count} 场 · 更新 ${formatTime(data.fetched_at)}`;
  if (!selectedId && data.games && data.games[0]) selectedId = data.games[0].id;
  renderList(data.games || []);
  if (selectedId) await loadDetail(selectedId);
}

async function loadDetail(id) {
  const res = await fetch("/api/games/" + id);
  if (!res.ok) return;
  const game = await res.json();
  if (String(id) !== String(selectedId)) return;
  renderDetail(game);
}

listEl.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-id]");
  if (!button) return;
  selectedId = button.dataset.id;
  renderList((await (await fetch("/api/status")).json()).games || []);
  await loadDetail(selectedId);
});

refreshBtn.addEventListener("click", async () => {
  refreshBtn.disabled = true;
  statusLine.textContent = "正在刷新…";
  await fetch("/api/refresh", { method: "POST" });
  await loadStatus();
  refreshBtn.disabled = false;
});

loadStatus();
setInterval(loadStatus, 30000);
