// Fallback Flightradar24 cho máy bay mất dấu ở nguồn ADS-B chính.
// Chỉ đọc panel công khai (LATITUDE/LONGITUDE/GROUND SPEED/BAROMETRIC
// ALTITUDE/TRACK), không đăng nhập, không trường trả phí.
importScripts("fr24-parser.js");

const DEFAULT_SERVER = "http://127.0.0.1:8772";
const POLL_ALARM = "poll-aircraft-missing";
const MAX_PARALLEL = 1;
const LOAD_TIMEOUT_MS = 20000;
const READ_TIMEOUT_MS = 15000;
const SKIP_COOLDOWN_MS = 300000;
const BLOCK_MARKERS = ["attention required", "sorry, you have been blocked",
  "just a moment", "verify you are human", "checking your browser",
  "are you a robot"];

let running = false;
let polling = false;
let cancelRequested = false;
let blockDetected = false;
const openTabs = new Set();
const openWindowIds = new Set();
const skipUntil = new Map();
let state = {running: false, last_run_at: null, last_poll_at: null, idle_note: null,
  ok: null, error: null, samples: [], delivered: null, blocked: false,
  cancelled: false, last_error: null, occluded_hint: false};
let stateLoadedPromise = null;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function isoVN(d = new Date()) {
  const p = (n) => String(n).padStart(2, "0");
  const vn = new Date(d.getTime() + (7 * 60 + d.getTimezoneOffset()) * 60000);
  return `${vn.getFullYear()}-${p(vn.getMonth() + 1)}-${p(vn.getDate())}T${p(vn.getHours())}:${p(vn.getMinutes())}:${p(vn.getSeconds())}+07:00`;
}
function withTimeout(promise, ms, label) {
  let timer;
  const limit = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error("timeout " + label + " " + ms + "ms")), ms);
  });
  return Promise.race([promise, limit]).finally(() => clearTimeout(timer));
}
function ensureStateLoaded() {
  if (!stateLoadedPromise) {
    stateLoadedPromise = chrome.storage.local.get("state")
      .then((saved) => {
        if (saved && saved.state) state = {...state, ...saved.state, running};
      })
      .catch(() => {});
  }
  return stateLoadedPromise;
}
async function settings() {
  const d = await chrome.storage.local.get(["server_url", "enabled"]).catch(() => ({}));
  return {server: (d.server_url || DEFAULT_SERVER).replace(/\/+$/, ""),
          enabled: d.enabled !== false};
}
function setState(patch) {
  state = {...state, ...patch};
  chrome.storage.local.set({state}).catch(() => {});
}
function stopReason() {
  return cancelRequested ? "da dung boi nguoi dung" : blockDetected ? "dung do bi chan" : "";
}

chrome.runtime.onInstalled.addListener(initialize);
chrome.runtime.onStartup.addListener(initialize);
async function initialize() {
  await ensureStateLoaded();
  await ensureAlarm();
  pollMissing(); // poll ngay khi bật
}
async function ensureAlarm() {
  const {enabled} = await settings();
  const alarm = await chrome.alarms.get(POLL_ALARM).catch(() => null);
  if (enabled && (!alarm || alarm.periodInMinutes !== 0.5))
    await chrome.alarms.create(POLL_ALARM, {periodInMinutes: 0.5}).catch(() => {});
  if (!enabled && alarm) await chrome.alarms.clear(POLL_ALARM).catch(() => {});
}
chrome.alarms.onAlarm.addListener((a) => {
  if (a.name === POLL_ALARM) ensureStateLoaded().then(() => pollMissing());
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === "status") {
    ensureStateLoaded().then(settings).then((s) => sendResponse({...state, running, ...s}));
    return true;
  }
  if (msg.type === "run_now") { // poll server ngay
    ensureStateLoaded().then(() => {
      const was = running || polling;
      if (!was) pollMissing(true);
      sendResponse({started: !was, already_running: was});
    });
    return true;
  }
  if (msg.type === "test_one") {
    ensureStateLoaded().then(() => {
      const was = running || polling;
      if (!was) runCycle([msg.aircraft], {ignoreCooldown: true});
      sendResponse({started: !was, already_running: was});
    });
    return true;
  }
  if (msg.type === "stop") {
    cancelRequested = true;
    closeOpenTabs();
    sendResponse({stopping: running});
  }
  if (msg.type === "save_settings") {
    ensureStateLoaded()
      .then(() => chrome.storage.local.set({server_url: msg.server_url || DEFAULT_SERVER,
        enabled: msg.enabled !== false}))
      .then(ensureAlarm)
      .then(() => sendResponse({ok: true}));
    return true;
  }
});

// ------------------------------------------------------------ poll server
async function pollMissing(manual = false) {
  await ensureStateLoaded();
  if (running || polling) return;
  polling = true;
  let list = [];
  try {
    const {server, enabled} = await settings();
    if (!enabled && !manual) return;
    const r = await fetch(`${server}/api/aircraft/missing`,
      {cache: "no-store", signal: AbortSignal.timeout(8000)});
    if (!r.ok) return; // server chưa có endpoint: bỏ qua chu kỳ
    const data = await r.json();
    list = Array.isArray(data) ? data : data.aircraft;
  } catch (e) {
    return; // server tắt: im lặng chờ chu kỳ sau
  } finally {
    polling = false;
  }
  if (!Array.isArray(list)) return;
  if (!list.length) {
    setState({
      idle_note: "Không có máy bay đang bay nào mất sóng adsb.fi",
      last_poll_at: isoVN(),
    });
    return;
  }
  runCycle(list);
}

// -------------------------------------------------------------- đọc 1 máy
function closeTab(id) {
  openTabs.delete(id);
  return withTimeout(Promise.resolve().then(() => chrome.tabs.remove(id)), 2000, "close")
    .catch(() => {});
}
function closeWorkerWindow(winId) {
  if (winId == null) return Promise.resolve();
  openWindowIds.delete(winId);
  return withTimeout(Promise.resolve().then(() => chrome.windows.remove(winId)), 2000, "close window")
    .catch(() => {});
}
function closeOpenTabs() {
  return Promise.all([
    ...[...openTabs].map(closeTab),
    ...[...openWindowIds].map(closeWorkerWindow),
  ]);
}
async function openWorkerWindow(url) {
  let timedOut = false;
  const createPromise = Promise.resolve()
    .then(() => chrome.windows.create({
      url,
      focused: false,
      type: "popup",
      width: 1280,
      height: 800,
    }))
    .then((win) => {
      if (timedOut && win?.id != null) {
        chrome.windows.remove(win.id).catch(() => {});
      }
      return win;
    });
  const win = await withTimeout(createPromise, 5000, "create window").catch((err) => {
    timedOut = true;
    throw err;
  });
  if (!win || win.id == null) throw new Error("khong tao duoc cua so worker");
  openWindowIds.add(win.id);
  const tab = Array.isArray(win.tabs) && win.tabs[0];
  if (!tab || tab.id == null) {
    await closeWorkerWindow(win.id);
    throw new Error("khong co tab trong cua so worker");
  }
  openTabs.add(tab.id);
  return {windowId: win.id, tabId: tab.id};
}

function waitTabLoaded(tabId, expectedUrlPrefix = null) {
  const prefix = expectedUrlPrefix ? expectedUrlPrefix.toLowerCase() : null;
  return new Promise((resolve, reject) => {
    let seenLoading = false;
    let seenExpectedUrl = !prefix;
    const timer = setTimeout(() => finish(new Error("timeout load " + LOAD_TIMEOUT_MS + "ms")), LOAD_TIMEOUT_MS);
    function finish(error) {
      clearTimeout(timer);
      chrome.tabs.onUpdated.removeListener(updated);
      chrome.tabs.onRemoved.removeListener(removed);
      if (error) reject(error); else resolve();
    }
    function checkUrl(url) {
      if (prefix && typeof url === "string" && url.toLowerCase().startsWith(prefix)) {
        seenExpectedUrl = true;
      }
    }
    function updated(id, info, tab) {
      if (id !== tabId) return;
      checkUrl(info.url || (tab && tab.url));
      if (info.status === "loading") seenLoading = true;
      if (info.status === "complete" && (seenLoading || seenExpectedUrl)) finish();
    }
    function removed(id) { if (id === tabId) finish(new Error("tab da dong")); }
    chrome.tabs.onUpdated.addListener(updated);
    chrome.tabs.onRemoved.addListener(removed);
    chrome.tabs.get(tabId).then((tab) => {
      if (!tab) return;
      checkUrl(tab.url);
      if (tab.status === "loading") seenLoading = true;
      if (tab.status === "complete" && (seenLoading || seenExpectedUrl)) finish();
    }, finish);
  });
}

async function readPanelText(tabId) {
  const [{result} = {}] = await withTimeout(chrome.scripting.executeScript({
    target: {tabId},
    func: (markers) => {
      const inner = document.body ? (document.body.innerText || "") : "";
      const low = inner.toLowerCase();
      const blocked = markers.some((m) => low.includes(m));
      let text = inner.slice(0, 40000);
      if (document.body && location.pathname.startsWith("/data/")) {
        const rows = [];
        for (const tr of document.querySelectorAll("table tr")) {
          const w = document.createTreeWalker(tr, NodeFilter.SHOW_TEXT);
          const parts = [];
          let n;
          while ((n = w.nextNode())) {
            const s = (n.nodeValue || "").trim();
            if (s) parts.push(s);
          }
          if (parts.length) rows.push(parts.join(" "));
        }
        if (rows.length) {
          const tableText = rows.join("\n").slice(0, 20000);
          text = (tableText + "\n" + text).slice(0, 40000);
        }
      }
      if (document.body && !/latitude/i.test(text)) {
        const raw = document.body.textContent || "";
        const m = raw.match(/latitude[^0-9a-z+\-]{0,30}-?\d{1,3}\.\d+/i) || raw.match(/latitude/i);
        if (m && m.index != null) {
          const start = Math.max(0, m.index - 1500);
          const slice = raw.slice(start, m.index + 4500).replace(/\s+/g, " ").trim().slice(0, 4000);
          if (slice) text = text ? `${text}\n${slice}` : slice;
        }
      }
      const snippet = text.replace(/\s+/g, " ").trim().slice(0, 180);
      return {
        text,
        snippet,
        url: location.href,
        path: location.pathname,
        hasLat: /latitude/i.test(text),
        hasLon: /longitude/i.test(text),
        textLen: text.length,
        blocked,
      };
    },
    args: [BLOCK_MARKERS],
  }), 10000, "read panel");
  return result || {text: "", snippet: "", url: "", path: "", hasLat: false, hasLon: false, textLen: 0, blocked: false};
}

async function findLiveLink(tabId) {
  const [{result} = {}] = await withTimeout(chrome.scripting.executeScript({
    target: {tabId},
    func: () => {
      const reserved = new Set([
        "data", "airport", "airports", "aircraft", "flights", "blog",
        "apps", "premium", "about", "contact", "faq", "privacy", "terms",
        "static", "multiview", "playback", "share", "simple",
      ]);
      const hrefs = [...document.querySelectorAll("a[href]")].map((a) => a.href);
      // Link chuyến live dạng /VJC507/43107df4, /VNA633/43107df4, /N123AB/43107df4, /VN-A633/43107df4
      return hrefs.find((h) => {
        const m = h.match(/^https:\/\/www\.flightradar24\.com\/([A-Z0-9][A-Z0-9-]{1,11})\/([0-9a-f]{6,})(?:[/?#]|$)/i);
        return Boolean(m && !reserved.has(m[1].toLowerCase()));
      }) || null;
    },
  }), 10000, "find live link");
  return result || null;
}

const GENERIC_MAP_URL_RE = /^https:\/\/(?:www\.)?flightradar24\.com\/-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?\/\d+(?:[/?#]|$)/i;
const LIVE_FLIGHT_URL_RE = /^https:\/\/(?:www\.)?flightradar24\.com\/(?!data\/)[^/?#]+\/[0-9a-f]{6,}(?:[/?#]|$)/i;

function isGenericMapUrl(url) {
  return typeof url === "string" && GENERIC_MAP_URL_RE.test(url);
}

function isOccludedShell(read) {
  return Boolean(
    read &&
    read.textLen < 300 &&
    !read.hasLat &&
    /unlock 60\+ premium/i.test(read.snippet || "")
  );
}

function noCoordsError(lastRead, hist = null) {
  const histPart = hist ? ` hist=${hist.flight_status}` : "";
  if (!lastRead) return `khong doc duoc toa do [path= lat=0 lon=0 len=0${histPart}]`;
  const occluded = isOccludedShell(lastRead);
  if (occluded) setState({occluded_hint: true});
  const prefix = occluded ? "panel bi an (Chrome bi che) — khong doc duoc toa do" : "khong doc duoc toa do";
  const snip = lastRead.snippet ? ` txt="${lastRead.snippet}"` : "";
  return `${prefix} [path=${lastRead.path || ""} lat=${lastRead.hasLat ? 1 : 0} lon=${lastRead.hasLon ? 1 : 0} len=${lastRead.textLen || 0}${histPart}${snip}]`;
}

function formatSample(r) {
  const label = r.callsign || r.registration || r.icao_hex || "?";
  if (r.status === "ok") return `${label} · ${r.lat}, ${r.lon}`;
  if (r.status === "landed") {
    const route = r.origin || r.destination ? ` ${r.origin || "?"}->${r.destination || "?"}` : "";
    const at = r.landed_at ? ` (${r.landed_at})` : "";
    return `${label} · landed${route}${at}`;
  }
  return `${label} · ${r.error}`;
}

function normAircraft(a) {
  const src = a || {};
  const callsign = src.callsign ? String(src.callsign).trim().toUpperCase() : null;
  const registration = src.registration ? String(src.registration).trim().toUpperCase() : null;
  const rawHex = src.icao_hex ? String(src.icao_hex).trim().toUpperCase().replace(/[^0-9A-F]/g, "") : "";
  const icao_hex = rawHex || null;
  return {registration, callsign, icao_hex};
}

function aircraftKey(a) {
  return a.icao_hex || a.registration || a.callsign || "";
}

function emptyRecord(a) {
  const n = normAircraft(a);
  return {registration: n.registration, callsign: n.callsign,
    icao_hex: n.icao_hex, lat: null, lon: null, altitude_ft: null,
    ground_speed_kt: null, track_deg: null, status: "error", error: null};
}

async function openOrNavigate(workerRef, url) {
  if (workerRef.windowId != null) {
    try {
      let timedOut = false;
      const createPromise = Promise.resolve()
        .then(() => chrome.tabs.create({windowId: workerRef.windowId, url, active: true}))
        .then((tab) => {
          if (timedOut && tab?.id != null) {
            chrome.tabs.remove(tab.id).catch(() => {});
          }
          return tab;
        });
      const newTab = await withTimeout(createPromise, 5000, "create tab").catch((err) => {
        timedOut = true;
        throw err;
      });
      if (!newTab || newTab.id == null) throw new Error("khong tao duoc tab moi");
      openTabs.add(newTab.id);
      const oldTabId = workerRef.tabId;
      workerRef.tabId = newTab.id;
      if (oldTabId != null) await closeTab(oldTabId);
      if (stopReason()) return;
      await waitTabLoaded(newTab.id);
      return;
    } catch (err) {
      if (stopReason()) throw err;
      const deadTabId = workerRef.tabId;
      const deadWindowId = workerRef.windowId;
      workerRef.tabId = null;
      workerRef.windowId = null;
      if (deadTabId != null) await closeTab(deadTabId);
      if (deadWindowId != null) await closeWorkerWindow(deadWindowId);
    }
  }
  const {windowId, tabId} = await openWorkerWindow(url);
  workerRef.windowId = windowId;
  workerRef.tabId = tabId;
  if (stopReason()) return;
  await waitTabLoaded(tabId);
}

async function pollPanel(tabId) {
  const deadline = Date.now() + READ_TIMEOUT_MS;
  let lastRead = null;
  while (Date.now() < deadline && !stopReason()) {
    const read = await readPanelText(tabId);
    lastRead = read;
    if (read.blocked) {
      blockDetected = true;
      closeOpenTabs();
      return {blocked: true, lastRead};
    }
    if (isGenericMapUrl(read.url)) {
      return {genericMap: true, lastRead};
    }
    const parsed = FR24Parser.parsePanel(read.text);
    if (parsed.lat != null && parsed.lon != null) {
      return {parsed, lastRead};
    }
    await sleep(1000);
  }
  return {parsed: null, lastRead};
}

async function tryNavigateAndPoll(workerRef, url, {alwaysFindLive = false} = {}) {
  await openOrNavigate(workerRef, url);
  if (stopReason()) return {error: stopReason(), lastRead: null, hist: null};
  let tabId = workerRef.tabId;
  const loadedTab = await withTimeout(chrome.tabs.get(tabId), 2000, "get tab").catch(() => null);
  if (isGenericMapUrl(loadedTab?.url)) {
    return {genericMap: true, lastRead: null, hist: null};
  }
  let lastRead = null;
  let hist = null;
  let foundLiveLink = false;
  const needLiveLink = alwaysFindLive || !LIVE_FLIGHT_URL_RE.test(loadedTab?.url || "");
  if (needLiveLink) {
    const historyRead = await readPanelText(tabId);
    lastRead = historyRead;
    if (historyRead.blocked) {
      blockDetected = true;
      closeOpenTabs();
      return {blocked: true, lastRead, hist: null};
    }
    if (isGenericMapUrl(historyRead.url)) {
      return {genericMap: true, lastRead, hist: null};
    }
    if (alwaysFindLive) {
      hist = FR24Parser.parseAircraftHistory(historyRead.text);
    }
    const live = await findLiveLink(tabId);
    if (live) {
      foundLiveLink = true;
      await openOrNavigate(workerRef, live);
      tabId = workerRef.tabId;
      if (stopReason()) return {error: stopReason(), lastRead, hist, foundLiveLink};
      const liveTab = await withTimeout(chrome.tabs.get(tabId), 2000, "get tab").catch(() => null);
      if (isGenericMapUrl(liveTab?.url)) {
        return {genericMap: true, lastRead, hist, foundLiveLink};
      }
    } else if (alwaysFindLive) {
      return {noLiveLink: true, foundLiveLink: false, lastRead, hist};
    }
  }
  const polled = await pollPanel(tabId);
  return {...polled, lastRead: polled.lastRead || lastRead, hist, foundLiveLink};
}

async function crawlOne(raw, sharedWorkerRef = null) {
  const a = normAircraft(raw);
  const rec = emptyRecord(a);
  if (stopReason()) return {...rec, error: stopReason()};
  if (!a.callsign && !a.registration && !a.icao_hex)
    return {...rec, error: "thieu callsign/registration/icao_hex"};
  const ownsWorker = !sharedWorkerRef;
  const workerRef = sharedWorkerRef || {windowId: null, tabId: null};
  try {
    let parsed = null;
    let lastAttempt = null;
    let lastNoCoordsRead = null;
    let lastHist = null;

    // Tra cứu kép cho máy đang bay mất sóng adsb.fi:
    // Attempt 1: theo callsign
    if (a.callsign) {
      const callsignUrl = "https://www.flightradar24.com/" + encodeURIComponent(a.callsign);
      const res1 = await tryNavigateAndPoll(workerRef, callsignUrl, {alwaysFindLive: false});
      if (res1.blocked) return {...rec, error: "blocked"};
      if (res1.parsed) {
        parsed = res1.parsed;
      } else {
        lastAttempt = res1;
        if (!res1.genericMap && !res1.error && res1.lastRead) lastNoCoordsRead = res1.lastRead;
      }
    }

    // Attempt 2: theo registration / icao_hex trên cùng tab nếu Attempt 1 chưa ra tọa độ
    if (!parsed && !stopReason() && (a.registration || a.icao_hex)) {
      const regUrl = "https://www.flightradar24.com/data/aircraft/" +
        encodeURIComponent((a.registration || a.icao_hex).toLowerCase());
      const res2 = await tryNavigateAndPoll(workerRef, regUrl, {alwaysFindLive: true});
      if (res2.blocked) return {...rec, error: "blocked"};
      if (res2.hist) lastHist = res2.hist;
      if (res2.parsed) {
        parsed = res2.parsed;
      } else {
        if (!stopReason() && res2.noLiveLink === true && !res2.foundLiveLink && res2.hist && res2.hist.flight_status === "landed") {
          if (a.callsign && res2.hist.callsign && FR24Parser.flightsConflict(a.callsign, res2.hist.callsign)) {
            lastAttempt = {...res2, error: `khong thay chuyen live (lich su la chuyen khac: ${res2.hist.callsign})`};
          } else {
            return {
              ...rec,
              callsign: rec.callsign || res2.hist.callsign,
              hist_callsign: res2.hist.callsign || null,
              status: "landed",
              flight_status: "landed",
              origin: res2.hist.origin,
              destination: res2.hist.destination,
              landed_at: res2.hist.landed_at,
              error: null,
            };
          }
        } else {
          lastAttempt = res2;
        }
        if (!lastAttempt?.error && !res2.genericMap && !res2.noLiveLink && !res2.error && res2.lastRead) {
          lastNoCoordsRead = res2.lastRead;
        }
      }
    }

    if (!parsed || parsed.lat == null || parsed.lon == null) {
      if (stopReason()) return {...rec, error: stopReason()};
      const histSuffix = lastHist ? ` [hist=${lastHist.flight_status}]` : "";
      if (lastAttempt?.error) return {...rec, error: lastAttempt.error + histSuffix};
      if (lastNoCoordsRead) return {...rec, error: noCoordsError(lastNoCoordsRead, lastHist)};
      if (lastAttempt?.genericMap)
        return {...rec, status: "error", error: "chuyen ve ban do chung (khong co chuyen bay dang bay)" + histSuffix};
      if (lastAttempt?.noLiveLink)
        return {...rec, error: "khong thay chuyen live" + histSuffix};
      return {...rec, error: noCoordsError(lastAttempt?.lastRead, lastHist)};
    }

    // Đọc lần hai sau 2 giây, lấy lần mới nhất (máy đang bay, tọa độ đổi là thường).
    await sleep(2000);
    if (!stopReason()) {
      try {
        const secondRead = await readPanelText(workerRef.tabId);
        if (secondRead.blocked) {
          blockDetected = true;
          closeOpenTabs();
          return {...rec, error: "blocked"};
        }
        const second = FR24Parser.parsePanel(secondRead.text);
        if (second.lat != null && second.lon != null) parsed = second;
      } catch (e) { /* giữ lần đọc đầu */ }
    }
    if (!FR24Parser.identityMatches(a, parsed))
      return {...rec, error: "khong khop dinh danh tren panel"};
    if (state.occluded_hint) setState({occluded_hint: false});
    const routeFields = lastHist
      ? {origin: lastHist.origin, destination: lastHist.destination}
      : {};
    return {...rec,
      registration: rec.registration || parsed.registration,
      callsign: rec.callsign || parsed.callsign || (lastHist && lastHist.callsign) || null,
      icao_hex: rec.icao_hex || parsed.icao_hex,
      lat: parsed.lat, lon: parsed.lon, altitude_ft: parsed.altitude_ft,
      ground_speed_kt: parsed.ground_speed_kt, track_deg: parsed.track_deg,
      ...routeFields,
      status: "ok", error: null};
  } catch (e) {
    return {...rec, error: stopReason() || String(e && e.message || e)};
  } finally {
    if (ownsWorker) {
      if (workerRef.windowId != null) await closeWorkerWindow(workerRef.windowId);
      if (workerRef.tabId != null) await closeTab(workerRef.tabId);
    }
  }
}

// ---------------------------------------------------------------- 1 chu kỳ
async function runCycle(list, {ignoreCooldown = false} = {}) {
  if (running) return;
  running = true;
  cancelRequested = false;
  blockDetected = false;
  await ensureStateLoaded();
  const aircraft = list.map(normAircraft);
  setState({running: true, started_at: isoVN(), idle_note: null, total: aircraft.length, done: 0,
    ok: 0, error: 0, samples: [], delivered: null,
    blocked: false, cancelled: false, last_error: null});
  const results = new Array(aircraft.length);
  const workerRef = {windowId: null, tabId: null};
  let done = 0, ok = 0;
  let delivered = null, deliveryError = null;
  try {
    const now = Date.now();
    const toCrawl = [];
    for (let i = 0; i < aircraft.length; i++) {
      const a = aircraft[i];
      const key = aircraftKey(a);
      const checkCooldown = !ignoreCooldown && key;
      const until = checkCooldown ? skipUntil.get(key) : null;
      if (until && until > now) {
        results[i] = {...emptyRecord(a), error: "tam bo qua (cooldown 5p)"};
        continue;
      }
      if (until) skipUntil.delete(key);
      toCrawl.push({a, index: i});
    }
    for (let start = 0; start < toCrawl.length && !stopReason(); start += MAX_PARALLEL) {
      const slice = toCrawl.slice(start, start + MAX_PARALLEL);
      const batchResults = await Promise.all(slice.map(async ({a, index}) => {
        const rec = await crawlOne(a, workerRef);
        const key = aircraftKey(a);
        if (key) {
          if (rec.status === "ok" || rec.status === "landed") skipUntil.delete(key);
          else if (typeof rec.error === "string" && rec.error.startsWith("khong thay chuyen live")) {
            skipUntil.set(key, Date.now() + SKIP_COOLDOWN_MS);
          }
        }
        results[index] = rec;
        done++;
        if (rec.status === "ok" || rec.status === "landed") ok++;
        setState({done, ok, error: done - ok, ...(rec.status === "ok" ? {occluded_hint: false} : {})});
        return rec;
      }));
      const batchPayload = {
        collected_at: isoVN(),
        source: "flightradar24-extension",
        aircraft: batchResults,
      };
      try {
        const batchDelivered = await sendResult(batchPayload);
        if (batchDelivered) delivered = batchDelivered;
        deliveryError = null;
      } catch (e) {
        deliveryError = String(e && e.message || e);
      }
      setState({
        done,
        ok,
        error: done - ok,
        delivered,
        last_error: deliveryError,
        samples: results.filter(Boolean).map(formatSample),
      });
    }
    const filled = aircraft.map((a, i) =>
      results[i] || {...emptyRecord(a), error: stopReason() || "chua chay"});
    setState({running: false, last_run_at: isoVN(),
      total: aircraft.length, done, ok, error: done - ok,
      blocked: blockDetected, cancelled: cancelRequested, delivered,
      last_error: deliveryError,
      samples: filled.map(formatSample)});
  } finally {
    if (workerRef.windowId != null) await closeWorkerWindow(workerRef.windowId);
    await closeOpenTabs();
    running = false;
    setState({running: false});
  }
}

async function sendResult(payload) {
  const {server} = await settings();
  let postError = null;
  try {
    const r = await fetch(`${server}/api/aircraft/fallback`, {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload), signal: AbortSignal.timeout(10000),
    });
    if (r.ok) return "server";
    postError = new Error(`HTTP ${r.status}`);
  } catch (e) {
    postError = e;
  }
  const hasLiveOk = Array.isArray(payload?.aircraft) &&
    payload.aircraft.some((item) => item && item.status === "ok");
  const hasLanded = Array.isArray(payload?.aircraft) &&
    payload.aircraft.some((item) => item && item.status === "landed");
  if (!hasLiveOk) {
    if (hasLanded) return "landed_local";
    throw postError || new Error("khong gui duoc ve server");
  }
  const stamp = payload.collected_at.replace(/[:+]/g, "-");
  const url = "data:application/json;charset=utf-8," +
    encodeURIComponent(JSON.stringify(payload, null, 2));
  await withTimeout(Promise.resolve().then(() =>
    chrome.downloads.download({url, filename: `flightradar24-fallback-${stamp}.json`})),
    10000, "download");
  return "downloads";
}
