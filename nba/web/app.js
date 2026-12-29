const listEl = document.getElementById("gameList");
const detailEl = document.getElementById("gameDetail");
const statusLine = document.getElementById("statusLine");
const refreshBtn = document.getElementById("refreshBtn");
const searchEl = document.getElementById("gameSearch");
let selectedId = null;
let selectionLost = false;
let lostId = null;
let pollTimer = null;
let latestGames = [];
let searchQuery = "";
let detailSeq = 0;
let overrideDirty = false;
let overrideDirtyForId = null;

function clearOverrideEditing() {
  overrideDirty = false;
  overrideDirtyForId = null;
}

function shouldPreserveOverrideEditor(id) {
  if (!overrideDirty || String(id) !== String(overrideDirtyForId) || String(id) !== String(selectedId)) {
    return false;
  }
  const active = document.activeElement;
  return Boolean(active && active.classList.contains("override"));
}

function teamLabel(side) {
  return (side && (side.name_zh || side.name)) || "";
}

function teamKeys(side) {
  if (side && Array.isArray(side.search_keys) && side.search_keys.length) {
    return side.search_keys.map((item) => String(item).toLowerCase());
  }
  return [side && side.search, side && side.name, side && side.name_zh, side && side.abbr]
    .filter(Boolean)
    .join(" ")
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean);
}

const ABBR_CODES = new Set([
  "atl", "bos", "bkn", "cha", "chi", "cle", "dal", "den", "det", "gs", "gsw",
  "hou", "ind", "lac", "lal", "mem", "mia", "mil", "min", "no", "nop", "ny",
  "nyk", "okc", "orl", "phi", "phx", "por", "sac", "sa", "sas", "tor", "utah",
  "uta", "wsh", "was",
]);

function teamMatches(side, needle) {
  const keys = teamKeys(side || {});
  if (keys.includes(needle)) return true;
  if (ABBR_CODES.has(needle)) return false;
  return keys.some((key) => key.startsWith(needle));
}

function gameMatches(game, query) {
  const needle = String(query || "").trim().toLowerCase();
  if (!needle) return true;
  return teamMatches(game.away, needle) || teamMatches(game.home, needle);
}

function visibleGames(games) {
  return (games || []).filter((game) => gameMatches(game, searchQuery));
}

const STATS = [
  ["fieldGoalPct", "投篮命中率"],
  ["threePointFieldGoalPct", "三分命中率"],
  ["freeThrowPct", "罚球命中率"],
  ["totalRebounds", "篮板"],
  ["assists", "助攻"],
  ["turnovers", "失误"],
  ["fouls", "犯规"],
];

function periodLabel(period) {
  const value = Number(period);
  if (!Number.isFinite(value) || value <= 0) return "节次缺失";
  if (value <= 4) return `第${value}节`;
  return `加时${value - 4}`;
}

function stateLabel(game) {
  if (game.state === "in") {
    const detail = String(game.detail || "");
    if (/halftime|中场/i.test(detail)) return "中场休息";
    return `${periodLabel(game.period)} ${game.clock || ""}`.trim();
  }
  if (game.completed) return "已结束";
  if (game.state === "post") return game.status || "未完成";
  return "未开赛";
}

function scoreText(game, side) {
  if (game.state === "pre") return "-";
  const value = side && side.score;
  return value === undefined || value === null || value === "" ? "-" : value;
}

function renderList(games, status) {
  const shown = visibleGames(games);
  if (!games.length) {
    const waiting = status === "starting" || status === "refreshing";
    listEl.innerHTML = waiting
      ? '<p class="empty" style="padding:16px">正在读取比赛…</p>'
      : '<p class="empty" style="padding:16px">当前窗口没有取到比赛。</p>';
    return;
  }
  if (!shown.length) {
    listEl.innerHTML = '<p class="empty" style="padding:16px">没有匹配的球队。可搜中文、英文或缩写。</p>';
    return;
  }
  listEl.innerHTML = shown.map((game) => {
    const home = game.home || {};
    const away = game.away || {};
    const active = game.id === selectedId ? " active" : "";
    return `<button class="game${active}" data-id="${game.id}">
      <strong>${teamLabel(away)} ${scoreText(game, away)} : ${scoreText(game, home)} ${teamLabel(home)}</strong>
      <span>${stateLabel(game)} · ${formatTime(game.tipoff)}${gameHint(game)}</span>
    </button>`;
  }).join("");
}

function renderDetail(game) {
  const home = game.home || {};
  const away = game.away || {};
  const box = game.box || {};
  const pregame = game.pregame || null;
  const live = game.live || null;
  const review = game.review || null;
  const rows = STATS.map(([key, label]) => {
    const left = game.state === "pre" ? "待开赛" : formatStat(key, (box.away || {})[key]);
    const right = game.state === "pre" ? "待开赛" : formatStat(key, (box.home || {})[key]);
    return `<tr><td>${label}</td><td>${left}</td><td>${right}</td></tr>`;
  }).join("");
  const quarterRows = Math.max((away.periods || []).length, (home.periods || []).length);
  const quarters = game.state === "pre"
    ? `<tr><td colspan="3">待开赛</td></tr>`
    : Array.from({ length: quarterRows }, (_, index) =>
      `<tr><td>${periodLabel(index + 1)}</td><td>${escapeHtml((away.periods || [])[index] || "-")}</td><td>${escapeHtml((home.periods || [])[index] || "-")}</td></tr>`
    ).join("") || `<tr><td colspan="3">节次得分缺失</td></tr>`;
  const injuries = (game.injuries || []).map((item) => {
    const official = item.source === "NBA official injury report";
    const stamp = item.updated
      ? formatTime(item.updated)
      : (official ? ((game.official_injuries || {}).report_time || "官方报告未给更新时间") : "时间缺失");
    return `<li>${escapeHtml(item.team)} · ${escapeHtml(item.player)} · ${escapeHtml(item.status)} · ${escapeHtml(item.reason)} · ${escapeHtml(stamp)}</li>`;
  }).join("") || "<li>伤病名单缺失或为空</li>";
  const missing = (game.missing || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  const pregameHtml = game.state === "pre" ? renderPregame(pregame, game) : "";
  const liveHtml = game.state === "in" ? renderLive(live) : "";
  const reviewHtml = game.completed ? renderReview(review) : "";
  detailEl.innerHTML = `
    <p class="muted">${escapeHtml(stateLabel(game))} · 来源 ESPN</p>
    <div class="score">${escapeHtml(teamLabel(away))} ${scoreText(game, away)} : ${scoreText(game, home)} ${escapeHtml(teamLabel(home))}</div>
    ${pregameHtml}
    ${liveHtml}
    ${reviewHtml}
    <h2>节次得分</h2>
    <table>
      <thead><tr><th>节次</th><th>${escapeHtml(teamLabel(away) || "客队")}</th><th>${escapeHtml(teamLabel(home) || "主队")}</th></tr></thead>
      <tbody>${quarters}</tbody>
    </table>
    <h2>技术统计</h2>
    <table>
      <thead><tr><th>项目</th><th>${escapeHtml(teamLabel(away) || "客队")}</th><th>${escapeHtml(teamLabel(home) || "主队")}</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <h2>伤病</h2>
    <ul>${injuries}</ul>
    <h2>缺失</h2>
    <ul>${missing}</ul>
  `;
}

function gameHint(game) {
  if (game.state === "pre" && game.pregame) {
    const rec = game.pregame.recommendation || {};
    const state = rec.decision_state || game.pregame.decision_state || game.pregame.main_direction;
    const pick = rec.best_pick ? ` · ${rec.best_pick} @${formatNumber(rec.pick_odds)}` : "";
    const lean = rec.subjective_lean || game.pregame.subjective_lean;
    const leanShort = lean ? ` · ${String(lean).slice(0, 36)}${String(lean).length > 36 ? "…" : ""}` : "";
    if (state || pick) return ` · ${state || "赛前"}${pick}${leanShort}`;
    const model = game.pregame.model || {};
    const edge = model.total_edge;
    const edgeText = edge === null || edge === undefined ? "" : ` ${edge > 0 ? "+" : ""}${Number(edge).toFixed(1)}`;
    const modelText = model.model_total == null ? "模型缺失" : `模型 ${Number(model.model_total).toFixed(1)}`;
    const market = model.market_total ?? ((game.pregame.odds || {}).total_close);
    const marketText = market == null ? "盘口缺失" : `盘口 ${Number(market).toFixed(1)}`;
    return ` · ${game.pregame.main_direction || "观望"}${edgeText} · ${modelText} / ${marketText}`;
  }
  if (game.state === "in" && game.live && game.live.action) return ` · ${game.live.action}`;
  if (game.completed && game.review && game.review.result) return ` · 复盘 ${game.review.result}`;
  return "";
}

function scenarioHtml(pregame) {
  const scenarios = pregame.scenarios || {};
  if (!scenarios.frozen) return "";
  const play = scenarios.if_play || {};
  const out = scenarios.if_out || {};
  return `<div class="muted">
    <p>出战成疑：${escapeHtml((scenarios.players || []).join("、") || "未列名")}</p>
    <p>若确认出战：${escapeHtml(play.main_direction || "观望")} · 模型 ${formatLine(play.model_total)} · 差值 ${formatLine(play.total_edge)}</p>
    <p>若确认缺阵：${escapeHtml(out.main_direction || "观望")} · 模型 ${formatLine(out.model_total)} · 差值 ${formatLine(out.total_edge)}</p>
  </div>`;
}

function playerTable(board, title) {
  const rows = ((board && board.rotation) || []).map((item) => `
    <tr>
      <td>${escapeHtml(item.name || "")}</td>
      <td>${escapeHtml((item.role_tags || []).join("、"))}</td>
      <td>${escapeHtml(item.status || "Available")}</td>
      <td>${formatNumber(item.overall)}</td>
      <td>${formatNumber(item.form)}</td>
      <td>${formatNumber(item.replacement_drop)}</td>
      <td>${formatNumber(item.available_score)}</td>
      <td>
        <input class="override" data-player-id="${escapeHtml(item.id || "")}" type="number" step="0.5" value="${Number(item.manual_override || 0)}" />
      </td>
    </tr>`).join("") || `<tr><td colspan="8">球员评分缺失</td></tr>`;
  const bench = board && board.bench_count ? `边缘替补 ${board.bench_count} 人，默认基准分 ${formatNumber(board.bench_baseline)}` : "边缘替补未统计";
  return `
    <h3>${escapeHtml(title)} · 核心可用分 ${formatNumber(board && board.available_strength)} · 缺阵替代落差 ${formatNumber(board && board.missing_strength)}</h3>
    <p class="muted">${escapeHtml(bench)}。核心轮换可人工加减分，保存后下次刷新重算。</p>
    <table>
      <thead><tr><th>核心</th><th>角色</th><th>状态</th><th>综合分</th><th>近况分</th><th>替代落差</th><th>可用分</th><th>人工分</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>`;
}

function playerHtml(pregame) {
  const view = pregame && pregame.players;
  if (!view) return "<h2>球员体系</h2><p class=\"empty\">球员评分未生成。</p>";
  return `
    <h2>球员体系</h2>
    <p class="muted">${escapeHtml(view.lean || "球员评分缺失")} · 客队减主队可用分差 ${formatLine(view.strength_gap_away)}</p>
    ${playerTable(view.away, (view.away && (view.away.team_zh || view.away.team)) || "客队")}
    ${playerTable(view.home, (view.home && (view.home.team_zh || view.home.team)) || "主队")}
  `;
}

function redLightsHtml(pregame) {
  const lights = (pregame && (pregame.red_lights || (pregame.recommendation || {}).red_lights)) || [];
  if (!lights.length) return "";
  const chips = lights.map((item) => {
    const cls = item.active ? "red-light on" : "red-light";
    return `<span class="${cls}" title="${escapeHtml(item.detail || "")}">${escapeHtml(item.label || "")}</span>`;
  }).join("");
  return `<motion-div class="red-lights">${chips}</motion-div>`.replace("motion-div", "div");
}

function recommendationHtml(pregame) {
  const rec = (pregame && pregame.recommendation) || {};
  const state = rec.decision_state || pregame.decision_state || "暂不推荐";
  const stateClass = state === "明确推荐" ? "state-clear" : state === "条件单" ? "state-cond" : "state-pass";
  const pickLine = rec.best_pick
    ? `<p><strong>单场选项</strong> ${escapeHtml(rec.pick_market || "")} · ${escapeHtml(rec.best_pick)} · 赔率 ${formatNumber(rec.pick_odds)}</p>`
    : `<p class="muted">单场选项：暂无满足 ≥1.5 赔率的信心项</p>`;
  const scenario = rec.scenario_split ? `<p class="muted">条件分支：${escapeHtml(rec.scenario_split)}</p>` : "";
  return `
    <h2>主观赛前输出</h2>
    <div class="verdict ${stateClass}">
      <strong>${escapeHtml(state)}</strong>
      <span>${escapeHtml(rec.decision_reason || "")}</span>
    </div>
    ${redLightsHtml(pregame)}
    <p class="lean">${escapeHtml(rec.subjective_lean || pregame.subjective_lean || "主观推测生成中")}</p>
    ${pickLine}
    ${scenario}
  `;
}

function renderPregame(pregame, game) {
  if (!pregame) {
    const reason = game.pregame_error ? `赛前判断未生成：${game.pregame_error}` : "赛前判断未生成。";
    return `<h2>赛前判断</h2><p class="empty">${escapeHtml(reason)}</p>`;
  }
  const teams = pregame.teams || {};
  const away = teams.away || {};
  const home = teams.home || {};
  const reasons = (pregame.reasons || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("") || "<li>核心理由缺失</li>";
  const risks = (pregame.risks || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("") || "<li>风险缺失</li>";
  const missing = (pregame.missing || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("") || "<li>无</li>";
  const odds = pregame.odds || {};
  const model = pregame.model || {};
  const condition = pregame.condition ? `<p class="muted">触发条件：${escapeHtml(pregame.condition)}</p>` : "";
  return `
    ${recommendationHtml(pregame)}
    <h2>模型赛前判断</h2>
    <div class="verdict">
      <strong>${escapeHtml(pregame.main_direction || "观望")}</strong>
      <span>模型偏向 ${escapeHtml(pregame.model_lean || model.total_view || "观望")} · 置信度 ${escapeHtml(pregame.confidence || "低")} · 建议 ${escapeHtml(pregame.action || "观望")} · 让分倾向 ${escapeHtml(pregame.side_view || model.side_view || "观望")}</span>
    </div>
    ${condition}
    ${scenarioHtml(pregame)}
    ${playerHtml(pregame)}
    <table>
      <thead><tr><th>我们的判断</th><th>模型</th><th>盘口对照</th><th>差值</th></tr></thead>
      <tbody>
        <tr><td>预期总分</td><td>${formatLine(model.model_total)}</td><td>${formatLine(model.market_total)}</td><td>${formatLine(model.total_edge)}</td></tr>
        <tr><td>主队净胜（模型 / 盘口换算）</td><td>${formatLine(model.model_margin_home)}</td><td>${formatLine(model.market_home_margin)}</td><td>${formatLine(model.spread_edge)}</td></tr>
      </tbody>
    </table>
    <table>
      <thead><tr><th>项目</th><th>${escapeHtml(away.name_zh || away.name || "客队")}</th><th>${escapeHtml(home.name_zh || home.name || "主队")}</th></tr></thead>
      <tbody>
        <tr><td>估算节奏</td><td>${formatNumber(away.avg_possessions)}</td><td>${formatNumber(home.avg_possessions)}</td></tr>
        <tr><td>估算 ORtg / DRtg</td><td>${formatPair(away.ortg, away.drtg)}</td><td>${formatPair(home.ortg, home.drtg)}</td></tr>
        <tr><td>净效率</td><td>${formatNumber(away.net_rtg)}</td><td>${formatNumber(home.net_rtg)}</td></tr>
        <tr><td>近10场大球率</td><td>${formatPercent(away.recent_over_rate)}</td><td>${formatPercent(home.recent_over_rate)}</td></tr>
        <tr><td>休息</td><td>${formatRest(away)}</td><td>${formatRest(home)}</td></tr>
      </tbody>
    </table>
    <p class="muted">公开盘口：总分 ${formatLine(odds.total_open)} → ${formatLine(odds.total_close)}，${escapeHtml(pregame.spread_text || "让分盘缺失")}（${escapeHtml(odds.provider || "缺失")}）</p>
    <p class="muted">盘口快照 ${escapeHtml(String((game.odds_move || {}).snapshots || 0))} 次，跟踪变化 ${formatLine((game.odds_move || {}).total_delta)}</p>
    <p class="muted">官方伤病：${escapeHtml(((game.official_injuries || {}).ok ? "已复核 " + ((game.official_injuries || {}).report_time || "") : ((game.official_injuries || {}).error || "未取到")))}</p>
    <h3>大球开关</h3>
    <ul>${(pregame.over_switches || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("") || "<li>未触发</li>"}</ul>
    <h3>小球开关</h3>
    <ul>${(pregame.under_switches || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("") || "<li>未触发</li>"}</ul>
    <h3>核心理由</h3>
    <ul>${reasons}</ul>
    <h3>风险推翻点</h3>
    <ul>${risks}</ul>
    <h3>赛前缺失</h3>
    <ul>${missing}</ul>
  `;
}

function renderLive(live) {
  if (!live) return `<h2>赛中追踪</h2><p class="empty">赛中信号未生成。</p>`;
  const signals = (live.signals || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  const risks = (live.risks || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("") || "<li>暂无</li>";
  return `
    <h2>赛中追踪</h2>
    <div class="verdict">
      <strong>${escapeHtml(live.checkpoint || "赛中")}</strong>
      <span>${escapeHtml(live.action || "继续观察")}${live.invalidated ? " · 赛前逻辑已失效" : ""}</span>
    </div>
    <p class="muted">当前总分 ${formatLine(live.total)} · 半场总分 ${formatLine(live.half_total)} · 锁定方向 ${escapeHtml(live.locked_direction || "未锁定")} · 剩余需得分 ${formatLine(live.remaining_needed)}</p>
    <h3>赛中信号</h3>
    <ul>${signals}</ul>
    <h3>赛中风险</h3>
    <ul>${risks}</ul>
  `;
}

function renderReview(review) {
  if (!review) return `<h2>赛后复盘</h2><p class="empty">复盘未生成。</p>`;
  const locked = review.locked || {};
  return `
    <h2>赛后复盘</h2>
    <div class="verdict">
      <strong>${escapeHtml(review.result || "无方向")}</strong>
      <span>${escapeHtml(review.attribution || "待归因")}</span>
    </div>
    <p class="muted">锁定方向 ${escapeHtml(locked.main_direction || "未锁定")} · 终场总分 ${formatLine(review.final_total)} · 盘口 ${formatLine(review.line)}</p>
    <p class="muted">出判断时总分 ${formatLine((review.lines_at_lock || {}).total_close)} → 收盘 ${formatLine((review.lines_at_close || {}).total_close)} · ${escapeHtml(((review.market_review || {}).clv_note) || "盘口复盘缺失")}</p>
    <p class="muted">单场选项锁定：${escapeHtml((review.lines_at_lock || {}).best_pick || "无")} @${formatNumber((review.lines_at_lock || {}).pick_odds)}</p>
  `;
}

function formatNumber(value) {
  return value === undefined || value === null || Number.isNaN(Number(value)) ? "缺失" : Number(value).toFixed(1);
}

function formatPair(first, second) {
  if (first === undefined || first === null || second === undefined || second === null) return "缺失";
  return `${Number(first).toFixed(1)} / ${Number(second).toFixed(1)}`;
}

function formatPercent(value) {
  return value === undefined || value === null ? "缺失" : `${Math.round(Number(value) * 100)}%`;
}

function formatRest(team) {
  if (team.rest_days === undefined || team.rest_days === null) return "缺失";
  const tags = [];
  if (team.b2b) tags.push("背靠背");
  if (team.three_in_four) tags.push("四天三赛");
  return `${team.rest_days}天${tags.length ? " · " + tags.join(" · ") : ""}`;
}

function formatLine(value) {
  return value === undefined || value === null ? "缺失" : Number(value).toFixed(1);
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

function statusText(data) {
  const label = data.status === "ready" ? "已更新" : data.status === "refreshing" || data.status === "starting" ? "正在读取" : data.status === "error" ? "读取失败" : data.status;
  const parts = [`${label} · ${data.game_count || 0} 场 · 更新 ${formatTime(data.fetched_at)}`];
  const errors = data.errors || [];
  if (data.status === "starting" || data.status === "refreshing") {
    return parts.join(" · ");
  }
  if (data.status === "error") {
    const detail = errors.map((item) => item.error).filter(Boolean).join("、");
    if (!data.fetched_at) {
      parts.push(detail ? `本次刷新失败，尚未取到比赛：${detail}` : "本次刷新失败，尚未取到比赛");
    } else if (data.game_count) {
      parts.push(detail ? `本次刷新失败，仍显示上次取到的比赛：${detail}` : "本次刷新失败，仍显示上次取到的比赛");
    } else {
      parts.push(detail ? `本次刷新失败，仍显示上次取到的空赛程：${detail}` : "本次刷新失败，仍显示上次取到的空赛程");
    }
  } else if (errors.length) {
    const days = errors.map((item) => item.day).filter(Boolean);
    const persistErrors = errors.map((item) => item.persist).filter(Boolean);
    if (days.length && !(data.game_count || 0)) {
      parts.push(`赛程未取到：${days.join("、")}`);
    } else if (days.length) {
      parts.push(`部分赛程未取到：${days.join("、")}`);
    }
    if (persistErrors.length) {
      parts.push(`赛程已更新，本地快照未写入：${persistErrors.join("、")}`);
    } else if (!days.length) {
      const detail = errors.map((item) => item.error).filter(Boolean).join("、");
      parts.push(detail ? `赛程读取不完整：${detail}` : "赛程读取不完整");
    }
  }
  return parts.join(" · ");
}

function schedulePoll(status) {
  if (pollTimer) {
    clearTimeout(pollTimer);
    pollTimer = null;
  }
  const delay = status === "starting" || status === "refreshing" ? 1500 : 30000;
  pollTimer = setTimeout(loadStatus, delay);
}

function clearSelection(message) {
  lostId = selectedId;
  selectedId = null;
  selectionLost = true;
  detailEl.innerHTML = `<p class="empty">${escapeHtml(message)}</p>`;
}

async function loadStatus() {
  try {
    const data = await (await fetch("/api/status")).json();
    const games = data.games || [];
    latestGames = games;
    statusLine.textContent = statusText(data);
    const shown = visibleGames(games);
    if (selectionLost && lostId && shown.some((game) => String(game.id) === String(lostId))) {
      selectedId = lostId;
      lostId = null;
      selectionLost = false;
    }
    if (selectedId && !shown.some((game) => String(game.id) === String(selectedId))) {
      if (games.some((game) => String(game.id) === String(selectedId))) {
        clearOverrideEditing();
        selectedId = shown[0] ? shown[0].id : null;
        if (!selectedId) {
          detailEl.innerHTML = '<p class="empty">没有匹配的球队。可搜中文、英文或缩写。</p>';
        }
      } else {
        clearOverrideEditing();
        clearSelection("这场比赛已不在当前窗口。");
      }
    }
    if (!selectedId && !selectionLost) {
      const upcoming = shown.find((game) => game.state === "pre") || shown[0];
      if (upcoming) selectedId = upcoming.id;
    }
    renderList(games, data.status);
    if (selectedId && !shouldPreserveOverrideEditor(selectedId)) await loadDetail(selectedId);
    else if (searchQuery && !shown.length) {
      detailEl.innerHTML = '<p class="empty">没有匹配的球队。可搜中文、英文或缩写。</p>';
    }
    schedulePoll(data.status);
  } catch (error) {
    statusLine.textContent = "读取失败，稍后重试";
    schedulePoll("error");
  }
}

async function loadDetail(id, options = {}) {
  const force = Boolean(options.force);
  const seq = ++detailSeq;
  const res = await fetch("/api/games/" + id);
  if (seq !== detailSeq) return;
  if (!res.ok) {
    if (String(id) === String(selectedId)) {
      clearSelection("这场比赛已不在当前窗口。");
      const latest = await (await fetch("/api/status")).json();
      latestGames = latest.games || [];
      renderList(latestGames);
    }
    return;
  }
  const game = await res.json();
  if (seq !== detailSeq || String(id) !== String(selectedId)) return;
  if (!force && shouldPreserveOverrideEditor(id)) return;
  renderDetail(game);
}

listEl.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-id]");
  if (!button) return;
  if (String(button.dataset.id) !== String(selectedId)) clearOverrideEditing();
  selectedId = button.dataset.id;
  selectionLost = false;
  lostId = null;
  const latest = await (await fetch("/api/status")).json();
  latestGames = latest.games || [];
  renderList(latestGames);
  await loadDetail(selectedId);
});

searchEl.addEventListener("input", () => {
  searchQuery = searchEl.value || "";
  selectionLost = false;
  lostId = null;
  const shown = visibleGames(latestGames);
  if (!shown.length) {
    selectedId = null;
    renderList(latestGames);
    detailEl.innerHTML = '<p class="empty">没有匹配的球队。可搜中文、英文或缩写。</p>';
    return;
  }
  if (!selectedId || !shown.some((game) => String(game.id) === String(selectedId))) {
    clearOverrideEditing();
    selectedId = shown[0].id;
  }
  renderList(latestGames);
  loadDetail(selectedId);
});

detailEl.addEventListener("input", (event) => {
  if (event.target.closest("input.override")) {
    overrideDirty = true;
    overrideDirtyForId = selectedId;
  }
});

detailEl.addEventListener("focusout", (event) => {
  if (!event.target.closest("input.override")) return;
  setTimeout(() => {
    if (document.activeElement && document.activeElement.classList.contains("override")) return;
    clearOverrideEditing();
    if (selectedId) loadDetail(selectedId);
  }, 0);
});

detailEl.addEventListener("change", async (event) => {
  const input = event.target.closest("input.override");
  if (!input) return;
  const res = await fetch("/api/ratings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      player_id: input.dataset.playerId,
      manual_override: Number(input.value || 0),
    }),
  });
  if (!res.ok) {
    statusLine.textContent = "人工分保存失败";
    return;
  }
  clearOverrideEditing();
  input.blur();
  statusLine.textContent = "人工分已保存，正在重算";
  const refreshed = await fetch("/api/refresh", { method: "POST" });
  if (!refreshed.ok) {
    statusLine.textContent = "人工分已保存，但重算失败，请再点立即刷新";
    if (selectedId) await loadDetail(selectedId, { force: true });
    return;
  }
  if (selectedId) await loadDetail(selectedId, { force: true });
});

refreshBtn.addEventListener("click", async () => {
  refreshBtn.disabled = true;
  statusLine.textContent = "正在刷新…";
  await fetch("/api/refresh", { method: "POST" });
  await loadStatus();
  refreshBtn.disabled = false;
});

loadStatus();
