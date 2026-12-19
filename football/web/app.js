const listEl = document.getElementById("matchList");
const detailEl = document.getElementById("matchDetail");
const statusLine = document.getElementById("statusLine");
const refreshBtn = document.getElementById("refreshBtn");

let selectedId = null;

function stateLabel(match) {
  if (match.state === "in") return "进行中 " + (match.clock || "");
  if (match.state === "post" && match.completed) return "已结束";
  if (match.state === "post") return match.status || "未完成";
  return "未开赛";
}

function ourLean(match) {
  return (match.review && match.review.locked_lean) || (match.conclusion && match.conclusion.lean) || "";
}

function scoreText(match, side) {
  if (match.state === "pre" || (match.state === "post" && !match.completed)) return "-";
  const value = side && side.score;
  return value === undefined || value === null || value === "" ? "-" : value;
}

function renderList(matches) {
  if (!matches.length) {
    listEl.innerHTML = '<p class="empty" style="padding:16px">当前窗口没有取到比赛。</p>';
    return;
  }
  listEl.innerHTML = matches.map((match) => {
    const home = match.home || {};
    const away = match.away || {};
    const active = match.id === selectedId ? " active" : "";
    return `<button class="match${active}" data-id="${match.id}">
      <strong>${home.name || ""} ${scoreText(match, home)} : ${scoreText(match, away)} ${away.name || ""}</strong>
      <span>${match.league_name || ""} · ${stateLabel(match)} · ${match.completed ? "赛果已出" : ("我们：" + ourLean(match))}</span>
    </button>`;
  }).join("");
}

function renderDetail(match) {
  const home = match.home || {};
  const away = match.away || {};
  const steps = (match.steps || []).map((step) => `
    <article class="step">
      <h2>第${step.n}步 ${step.title}</h2>
      <p>${escapeHtml(step.text)}</p>
      <small>来源：${escapeHtml(step.source)}</small>
    </article>
  `).join("");
  const missing = (match.missing || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  detailEl.innerHTML = `
    <p class="muted">${escapeHtml(match.league_name || "")} · ${escapeHtml(stateLabel(match))}</p>
    <div class="score">${escapeHtml(home.name || "")} ${scoreText(match, home)} : ${scoreText(match, away)} ${escapeHtml(away.name || "")}</div>
    <p>${escapeHtml((match.conclusion && match.conclusion.text) || "")}</p>
    <p class="muted">缺失：</p>
    <ul>${missing}</ul>
    <div class="steps">${steps}</div>
  `;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

async function loadStatus() {
  const res = await fetch("/api/status");
  const data = await res.json();
  const acc = data.accuracy || {};
  const rate = acc.rate == null ? "尚无赛后样本" : `${acc.hits}/${acc.scored}，${Math.round(acc.rate * 100)}%`;
  statusLine.textContent = `${data.status} · ${data.match_count} 场 · 已锁定 ${acc.locked || 0} · 准确率 ${rate} · 更新 ${data.analyzed_at || "尚未完成"}`;
  renderList(data.matches || []);
  if (!selectedId && data.matches && data.matches[0]) {
    selectedId = data.matches[0].id;
  }
  if (selectedId) {
    await loadDetail(selectedId);
  }
}

async function loadDetail(id) {
  const res = await fetch("/api/matches/" + id);
  if (!res.ok) return;
  const match = await res.json();
  if (String(id) !== String(selectedId)) return;
  renderDetail(match);
  const status = await (await fetch("/api/status")).json();
  if (String(id) !== String(selectedId)) return;
  renderList(status.matches || []);
}

listEl.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-id]");
  if (!button) return;
  selectedId = button.dataset.id;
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
