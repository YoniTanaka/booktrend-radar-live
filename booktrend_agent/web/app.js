const runSelect = document.getElementById("runSelect");
const segmentSelect = document.getElementById("segmentSelect");
const refreshBtn = document.getElementById("refreshBtn");
const runScanBtn = document.getElementById("runScanBtn");
const triggerAutoScanBtn = document.getElementById("triggerAutoScanBtn");
const runStatus = document.getElementById("runStatus");
const autoScanStatus = document.getElementById("autoScanStatus");
const trendBody = document.getElementById("trendBody");
const reportLink = document.getElementById("downloadReport");
const monthlyMonthSelect = document.getElementById("monthlyMonthSelect");
const monthlySegmentSelect = document.getElementById("monthlySegmentSelect");
const monthlySearchInput = document.getElementById("monthlySearchInput");
const monthlyRefreshBtn = document.getElementById("monthlyRefreshBtn");
const monthlyBody = document.getElementById("monthlyBody");

const statBooks = document.getElementById("statBooks");
const statMentions = document.getElementById("statMentions");
const statScore = document.getElementById("statScore");
const statRun = document.getElementById("statRun");

const watchlistForm = document.getElementById("watchlistForm");
const watchlistItems = document.getElementById("watchlistItems");
const channelForm = document.getElementById("channelForm");
const channelItems = document.getElementById("channelItems");
const eventItems = document.getElementById("eventItems");

function fmt(n) {
  return new Intl.NumberFormat().format(n || 0);
}

function setRunStatus(text) {
  runStatus.textContent = text;
}

function setAutoScanStatus(text) {
  autoScanStatus.textContent = text;
}

function runAtForQuery() {
  const val = runSelect.value || "latest";
  return val === "latest" ? "latest" : encodeURIComponent(val);
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  const isJson = (res.headers.get("content-type") || "").includes("application/json");
  const body = isJson ? await res.json() : await res.text();

  if (!res.ok) {
    const msg = (isJson && body && body.error) ? body.error : `Request failed (${res.status})`;
    throw new Error(msg);
  }
  return body;
}

async function loadRuns() {
  const data = await apiFetch("/api/runs", { method: "GET", headers: {} });
  runSelect.innerHTML = "";

  const latestOpt = document.createElement("option");
  latestOpt.value = "latest";
  latestOpt.textContent = "Latest Run";
  runSelect.appendChild(latestOpt);

  for (const run of data.runs || []) {
    const opt = document.createElement("option");
    opt.value = run;
    opt.textContent = run;
    runSelect.appendChild(opt);
  }
}

function renderTrends(payload) {
  const trends = payload.trends || [];
  trendBody.innerHTML = "";

  statBooks.textContent = fmt(payload.summary.total_books);
  statMentions.textContent = fmt(payload.summary.total_mentions);
  statScore.textContent = String(payload.summary.avg_score || 0);
  statRun.textContent = payload.run_at || "-";

  reportLink.href = `/api/report.md?run_at=${runAtForQuery()}`;

  if (!trends.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 8;
    cell.textContent = "No trends yet. Run a scan to populate data.";
    row.appendChild(cell);
    trendBody.appendChild(row);
    return;
  }

  trends.forEach((item, idx) => {
    const tr = document.createElement("tr");
    const delta = Number(item.delta_mentions || 0);
    const deltaClass = delta >= 0 ? "delta-up" : "delta-down";

    tr.innerHTML = `
      <td>${idx + 1}</td>
      <td><strong>${item.title}</strong></td>
      <td>${item.author}</td>
      <td>${item.genre}</td>
      <td class="mono">${Number(item.score).toFixed(2)}</td>
      <td>${fmt(item.mention_count)}</td>
      <td class="${deltaClass}">${delta >= 0 ? "+" : ""}${delta}</td>
      <td>${item.platform_count}</td>
    `;
    trendBody.appendChild(tr);
  });
}

async function loadTrends() {
  const segment = encodeURIComponent(segmentSelect.value || "all");
  const runAt = runAtForQuery();
  const data = await apiFetch(`/api/trends?run_at=${runAt}&segment=${segment}&limit=100`, { method: "GET", headers: {} });
  renderTrends(data);
}

function renderWatchlists(items) {
  watchlistItems.innerHTML = "";
  if (!items.length) {
    watchlistItems.innerHTML = "<p class='muted tiny'>No watchlists yet.</p>";
    return;
  }

  for (const item of items) {
    const row = document.createElement("div");
    row.className = "chip";
    row.innerHTML = `
      <div>
        <strong>${item.name}</strong>
        <span>${item.segment} | keyword: ${item.keyword || "-"} | min score: ${item.min_score}</span>
      </div>
      <button class="btn btn-ghost btn-small" data-watchlist-id="${item.id}">Remove</button>
    `;
    watchlistItems.appendChild(row);
  }
}

async function loadWatchlists() {
  const data = await apiFetch("/api/watchlists", { method: "GET", headers: {} });
  renderWatchlists(data.watchlists || []);
}

function renderChannels(items) {
  channelItems.innerHTML = "";
  if (!items.length) {
    channelItems.innerHTML = "<p class='muted tiny'>No channels yet.</p>";
    return;
  }

  for (const item of items) {
    const row = document.createElement("div");
    row.className = "chip";
    row.innerHTML = `
      <div>
        <strong>${item.channel_type.toUpperCase()}</strong>
        <span>${item.target}</span>
      </div>
      <div>
        <button class="btn btn-ghost btn-small" data-test-channel="${item.id}">Test</button>
        <button class="btn btn-ghost btn-small" data-channel-id="${item.id}">Remove</button>
      </div>
    `;
    channelItems.appendChild(row);
  }
}

async function loadChannels() {
  const data = await apiFetch("/api/alerts/channels", { method: "GET", headers: {} });
  renderChannels(data.channels || []);
}

function renderEvents(events) {
  eventItems.innerHTML = "";
  if (!events.length) {
    eventItems.innerHTML = "<p class='muted tiny'>No alert events yet.</p>";
    return;
  }

  for (const event of events) {
    const row = document.createElement("div");
    row.className = "history-item";
    row.innerHTML = `
      <div><strong>${event.watchlist_name}</strong> -> ${event.channel_type} (${event.target})</div>
      <div>${event.run_at}</div>
      <div class="${event.status === "sent" ? "ok" : "fail"}">${event.status}: ${event.message}</div>
    `;
    eventItems.appendChild(row);
  }
}

async function loadEvents() {
  const data = await apiFetch("/api/alerts/events?limit=50", { method: "GET", headers: {} });
  renderEvents(data.events || []);
}

async function loadAutoScanStatus() {
  const data = await apiFetch("/api/autoscan/status", { method: "GET", headers: {} });
  if (!data.enabled) {
    setAutoScanStatus("Auto-scan is disabled.");
    triggerAutoScanBtn.disabled = true;
    return;
  }

  triggerAutoScanBtn.disabled = false;
  const nextRun = data.next_run_at || "-";
  const lastRun = data.last_run_at || "never";
  setAutoScanStatus(
    `Auto-scan every ${Math.round((data.interval_seconds || 0) / 60)} min | last: ${lastRun} | next: ${nextRun} | status: ${data.last_status}`
  );
}

function renderMonthlyRows(trends) {
  const term = (monthlySearchInput.value || "").trim().toLowerCase();
  const filtered = term
    ? trends.filter((item) => {
        const hay = `${item.title} ${item.author}`.toLowerCase();
        return hay.includes(term);
      })
    : trends;

  monthlyBody.innerHTML = "";
  if (!filtered.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 7;
    cell.textContent = "No monthly trends found for this filter.";
    row.appendChild(cell);
    monthlyBody.appendChild(row);
    return;
  }

  filtered.forEach((item, idx) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${idx + 1}</td>
      <td><strong>${item.title}</strong></td>
      <td>${item.author}</td>
      <td>${item.genre}</td>
      <td class="mono">${Number(item.peak_score).toFixed(2)}</td>
      <td>${fmt(item.peak_mentions)}</td>
      <td>${fmt(item.appearances)}</td>
    `;
    monthlyBody.appendChild(tr);
  });
}

let lastMonthlyTrends = [];

async function loadMonthlyHistory() {
  const month = encodeURIComponent(monthlyMonthSelect.value || "");
  const segment = encodeURIComponent(monthlySegmentSelect.value || "all");
  const data = await apiFetch(
    `/api/history/monthly?month=${month}&segment=${segment}&limit=80`,
    { method: "GET", headers: {} }
  );

  const months = data.months || [];
  const currentMonth = data.month || "";
  if (!monthlyMonthSelect.options.length || !months.some((m) => m === monthlyMonthSelect.value)) {
    monthlyMonthSelect.innerHTML = "";
    for (const m of months) {
      const opt = document.createElement("option");
      opt.value = m;
      opt.textContent = m;
      monthlyMonthSelect.appendChild(opt);
    }
  }
  if (currentMonth) {
    monthlyMonthSelect.value = currentMonth;
  }

  lastMonthlyTrends = data.trends || [];
  renderMonthlyRows(lastMonthlyTrends);
}

async function refreshAllData() {
  await loadRuns();
  await loadTrends();
  await loadMonthlyHistory();
  await loadWatchlists();
  await loadChannels();
  await loadEvents();
  await loadAutoScanStatus();
}

async function runScan() {
  runScanBtn.disabled = true;
  setRunStatus("Running scan. This can take a minute...");

  try {
    const data = await apiFetch("/api/run", {
      method: "POST",
      body: JSON.stringify({ lookback_hours: 24, limit_per_source: 120 }),
    });

    const n = data.notifications || { sent: 0, failed: 0, skipped: 0 };
    if (data.skipped) {
      setRunStatus("Scan skipped because another scan is in progress.");
    } else {
      setRunStatus(`Scan complete at ${data.result.run_at}. Alerts sent: ${n.sent}, failed: ${n.failed}, skipped: ${n.skipped}.`);
    }
    runSelect.value = "latest";
    await refreshAllData();
  } catch (err) {
    setRunStatus(`Error: ${err.message}`);
  } finally {
    runScanBtn.disabled = false;
  }
}

runScanBtn.addEventListener("click", runScan);

triggerAutoScanBtn.addEventListener("click", async () => {
  try {
    await apiFetch("/api/autoscan/trigger", {
      method: "POST",
      body: "{}",
    });
    setRunStatus("Auto-scan trigger accepted.");
    await loadAutoScanStatus();
  } catch (err) {
    setRunStatus(`Auto-scan error: ${err.message}`);
  }
});

refreshBtn.addEventListener("click", () => {
  setRunStatus("Refreshing...");
  refreshAllData().then(() => setRunStatus("Ready.")).catch((err) => setRunStatus(err.message));
});

runSelect.addEventListener("change", loadTrends);
segmentSelect.addEventListener("change", loadTrends);
monthlyMonthSelect.addEventListener("change", loadMonthlyHistory);
monthlySegmentSelect.addEventListener("change", loadMonthlyHistory);
monthlySearchInput.addEventListener("input", () => renderMonthlyRows(lastMonthlyTrends));
monthlyRefreshBtn.addEventListener("click", loadMonthlyHistory);

watchlistForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await apiFetch("/api/watchlists", {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("watchlistName").value,
        segment: document.getElementById("watchlistSegment").value,
        keyword: document.getElementById("watchlistKeyword").value,
        min_score: Number(document.getElementById("watchlistMinScore").value || 0),
      }),
    });
    watchlistForm.reset();
    document.getElementById("watchlistMinScore").value = "0";
    await loadWatchlists();
    setRunStatus("Watchlist added.");
  } catch (err) {
    setRunStatus(`Watchlist error: ${err.message}`);
  }
});

watchlistItems.addEventListener("click", async (event) => {
  const btn = event.target.closest("button[data-watchlist-id]");
  if (!btn) return;

  try {
    await apiFetch(`/api/watchlists?id=${encodeURIComponent(btn.dataset.watchlistId)}`, { method: "DELETE", headers: {} });
    await loadWatchlists();
    setRunStatus("Watchlist removed.");
  } catch (err) {
    setRunStatus(`Watchlist error: ${err.message}`);
  }
});

channelForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await apiFetch("/api/alerts/channels", {
      method: "POST",
      body: JSON.stringify({
        channel_type: document.getElementById("channelType").value,
        target: document.getElementById("channelTarget").value,
      }),
    });
    channelForm.reset();
    await loadChannels();
    setRunStatus("Channel added.");
  } catch (err) {
    setRunStatus(`Channel error: ${err.message}`);
  }
});

channelItems.addEventListener("click", async (event) => {
  const removeBtn = event.target.closest("button[data-channel-id]");
  const testBtn = event.target.closest("button[data-test-channel]");

  if (removeBtn) {
    try {
      await apiFetch(`/api/alerts/channels?id=${encodeURIComponent(removeBtn.dataset.channelId)}`, { method: "DELETE", headers: {} });
      await loadChannels();
      setRunStatus("Channel removed.");
    } catch (err) {
      setRunStatus(`Channel error: ${err.message}`);
    }
  }

  if (testBtn) {
    try {
      await apiFetch("/api/alerts/test", {
        method: "POST",
        body: JSON.stringify({ channel_id: Number(testBtn.dataset.testChannel) }),
      });
      setRunStatus("Test alert sent.");
    } catch (err) {
      setRunStatus(`Test alert error: ${err.message}`);
    }
  }
});

(async function init() {
  setRunStatus("Loading dashboard...");
  try {
    await refreshAllData();
    setRunStatus("Ready.");
  } catch (err) {
    setRunStatus(err.message);
  }
})();
