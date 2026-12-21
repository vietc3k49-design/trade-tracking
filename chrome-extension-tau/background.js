// Chỉ lấy vị trí của dấu tàu đang hiển thị trên bản đồ.
// Giữ nguyên dữ liệu định danh từ danh sách, không đọc các trường trả phí.
importScripts("danh-sach-fallback.js", "vessel-type.js", "panel-fields.js", "map-marker.js", "public-search.js");

const SERVER = "http://127.0.0.1:8770";
const LOCAL_ORIGIN = "http://127.0.0.1:8770/";
const LEGACY_CRAWL_ALARM = "crawl-tau-moi-gio";
const POLL_ALARM = "poll-github-trigger";
const QUEUE_ALARM = "poll-local-jobs";
const TRIGGER_URL = "https://api.github.com/repos/vietc3k49-design/trade-tracking/contents/data/trigger.json";
const BLOCK_MARKERS = ["attention required", "sorry, you have been blocked",
  "sorry you have been blocked", "just a moment", "verify you are human",
  "checking your browser"];
const SOURCE_MISSING_ERRORS = new Set([
  "khong co dau tau tren ban do",
  "co nhieu dau tau trung shipid",
  "dau tau bi an",
  "dau tau ngoai vung ban do",
  "sai shipid tren ban do",
  "sai MMSI tren ban do",
]);
const MAX_PARALLEL = 3;
const LOAD_TIMEOUT_MS = 30000;
const SCRIPT_TIMEOUT_MS = 10000;
// Dấu tàu trên bản đồ có thể hiện trễ sau khi trang tải xong (gồm cả tối đa 3 giây chờ bảng tàu).
const MAP_MARKER_TIMEOUT_MS = 15000;
const POPUP_STORAGE_TIMEOUT_MS = 1500;
const DOWNLOAD_TIMEOUT_MS = 10000;
const MAX_RECENT_ERRORS = 5;
const MAX_ERROR_LEN = 160;
// Bảng tàu công khai: sau khi tọa độ ổn định, chờ bảng hiện đủ thêm tối đa 5 giây
// (vẫn nằm trong hạn MAP_MARKER_TIMEOUT_MS). Nhãn loại tàu: mỗi tàu chỉ mở trang hồ sơ
// dự phòng một lần trong 6 giờ nếu vẫn chưa đọc được nhãn.
const PANEL_WAIT_MS = 5000;
const MARKER_PROBE_TIMEOUT_MS = 4000;
const TYPE_DETAILS_RETRY_MS = 6 * 3600 * 1000;
const typeDetailsTried = new Map();
// Tầng 2 (v2.6.1): tàu chỉ có MMSI + tên thật thì tra shipid công khai một lần
// (lookupByNameAndMmsi: chỉ nhận khi đúng một hồ sơ khớp cả tên và MMSI).
// - Kết quả tốt giữ trong bộ nhớ suốt đời service worker; server lưu shipid từ bản ghi.
// - Tra lỗi thì chờ 6 giờ mới tra lại (lưu cả vào storage để không mất khi worker ngủ).
// - Mỗi lượt tra tối đa MAX_SHIPID_LOOKUPS_PER_CYCLE tàu, mỗi tàu tối đa
//   SHIPID_LOOKUP_BUDGET_MS (mỗi bước mở tab vẫn có hạn cứng riêng, tab đóng kể cả lỗi).
const SHIPID_LOOKUP_RETRY_MS = 6 * 3600 * 1000;
const SHIPID_LOOKUP_BUDGET_MS = 90000;
const MAX_SHIPID_LOOKUPS_PER_CYCLE = 10;
const MAX_SHIPID_FAILURES_SAVED = 500;
const resolvedShipids = new Map();
const shipidLookupFailed = new Map();
const shipidLookupsInFlight = new Map();
let shipidLookupsThisCycle = 0;
let shipidFailuresLoad = null;
let running = false;
let cancelRequested = false;
let blockDetected = false;
let pollingQueue = false;
let pendingWake = false;
let priorityRunning = false;
let priorityPromise = null;
let scheduledActive = false;
let waitController = null;
let waitingForJob = false;
let waitRetryTimer = null;
let popupState = {};
let popupStateLoad;
let popupStateDirty = false;
let popupStateWriting = false;
const openTabs = new Set();
const laneTabs = {scheduled: new Set(), priority: new Set()};
const laneCreating = {scheduled: 0, priority: 0};
const detailsLanes = new Map();

// Server giữ lịch định kỳ. Chrome hỏi hàng đợi và hỗ trợ trigger Muse khi được chọn.
chrome.runtime.onInstalled.addListener(initialize);
chrome.runtime.onStartup.addListener(initialize);
async function storageGet(keys, label, fallback = {}) {
  try {
    return (await withTimeout(Promise.resolve().then(() => chrome.storage.local.get(keys)),
      POPUP_STORAGE_TIMEOUT_MS, label)) || fallback;
  } catch (error) {
    console.warn(`[tau] Loi ${label}:`, String(error));
    return fallback;
  }
}
async function storageSet(data, label) {
  try {
    await withTimeout(Promise.resolve().then(() => chrome.storage.local.set(data)),
      POPUP_STORAGE_TIMEOUT_MS, label);
    return true;
  } catch (error) {
    console.warn(`[tau] Loi ${label}:`, String(error));
    return false;
  }
}
async function alarmCall(fn, label, fallback = undefined) {
  try {
    return await withTimeout(Promise.resolve().then(fn), POPUP_STORAGE_TIMEOUT_MS, label);
  } catch (error) {
    console.warn(`[tau] Loi ${label}:`, String(error));
    return fallback;
  }
}
function compactError(err) {
  const text = String(err || "").replace(/\s+/g, " ").trim();
  return text.length > MAX_ERROR_LEN ? text.slice(0, MAX_ERROR_LEN - 1) + "…" : text;
}
function classifyErrorReason(err) {
  const s = String(err || "").toLowerCase();
  if (!s) return null;
  if (s.includes("blocked") || s.includes("bi chan")) return "blocked";
  if (s.includes("da dung boi nguoi dung") || s.includes("cancelled")) return "cancelled";
  if (s.includes("tab lo truoc chua dong")) return "cleanup_error";
  if (s.includes("timeout download")) return "download_timeout";
  if (s.includes("timeout") && (s.includes("storage") || s.includes("token") || s.includes("settings") || s.includes("claim"))) return "storage_timeout";
  if (s.includes("timeout create") || s.includes("timeout load") || s.includes("timeout marker") || s.includes("timeout close")) return "tab_timeout";
  return null;
}

async function initialize() {
  const init = await storageGet("mvp_initialized", "storage init");
  if (!init.mvp_initialized) {
    await storageSet({mvp_initialized: true, muse_trigger_mode: false}, "storage init set");
  }
  await ensureAlarms();
  await pollLocalJobs();
}
async function ensureAlarms() {
  const settings = await storageGet(["muse_trigger_mode", "source_blocked"], "alarm settings");
  await alarmCall(() => chrome.alarms.clear(LEGACY_CRAWL_ALARM), "clear legacy alarm");
  const queueAlarm = await alarmCall(() => chrome.alarms.get(QUEUE_ALARM), "get queue alarm");
  if (!queueAlarm || queueAlarm.periodInMinutes !== 0.5)
    await alarmCall(() => chrome.alarms.create(QUEUE_ALARM, {periodInMinutes: 0.5}), "create queue alarm");
  if (settings.muse_trigger_mode && !settings.source_blocked) {
    if (!(await alarmCall(() => chrome.alarms.get(POLL_ALARM), "get poll alarm")))
      await alarmCall(() => chrome.alarms.create(POLL_ALARM, {periodInMinutes: 1}), "create poll alarm");
  } else {
    await alarmCall(() => chrome.alarms.clear(POLL_ALARM), "clear poll alarm");
  }
}
chrome.alarms.onAlarm.addListener((a) => {
  if (a.name === QUEUE_ALARM) pollLocalJobs();
  if (a.name === POLL_ALARM) pollTrigger();
});
async function pollTrigger() {
  const d = await storageGet(
    ["github_token", "muse_trigger_mode", "last_trigger_run_id"], "read trigger settings");
  if (!d.muse_trigger_mode || !d.github_token || running || pollingQueue || blockDetected) return;
  let trig;
  try {
    const r = await fetch(TRIGGER_URL, {
      headers: {Authorization: `Bearer ${d.github_token}`,
                Accept: "application/vnd.github.raw+json"},
      cache: "no-store",
      signal: AbortSignal.timeout(15000),
    });
    if (!r.ok) return; // chua co file/token sai: im lang cho lan poll sau
    trig = await r.json();
  } catch (e) { return; }
  if (!trig || !trig.run_id || trig.run_id === d.last_trigger_run_id) return;
  // Luu run_id TRUOC khi chay de khong lap lai o lan poll sau.
  await storageSet({last_trigger_run_id: trig.run_id}, "save trigger run_id");
  await setState({last_trigger_run_id: trig.run_id,
                  last_trigger_at: trig.requested_at || isoVN()});
  runCycle(Number(trig.limit) || 0);
}
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg?.type === "poll_now") {
    const allowed = !sender?.tab ||
      (typeof sender?.url === "string" && sender.url.startsWith(LOCAL_ORIGIN));
    if (!allowed) {
      sendResponse({ok: false, reason: "forbidden_sender"});
      return;
    }
    if (blockDetected) {
      sendResponse({ok: false, reason: "blocked"});
      return;
    }
    if (running || pollingQueue) {
      pendingWake = true;
      if (running && scheduledActive && !stopReason()) {
        void runParallelPriorityLane();
        sendResponse({ok: true, busy: true, parallel: true, queued: true});
        return;
      }
      sendResponse({ok: true, busy: true, queued: true});
      return;
    }
    abortWait();
    void pollLocalJobs();
    sendResponse({ok: true, busy: false, queued: false});
    return;
  }
  if (msg.type === "run") {
    const wasRunning = running || pollingQueue;
    if (!wasRunning) {
      abortWait();
      runCycle(msg.limit || 0);
    }
    sendResponse({started: !wasRunning, already_running: wasRunning});
  }
  if (msg.type === "stop") {
    cancelRequested = true;
    abortWait();
    closeOpenTabs();
    sendResponse({stopping: running || pollingQueue});
  }
  if (msg.type === "setMode") {
    abortWait();
    storageSet({muse_trigger_mode: !!msg.museMode}, "set mode")
      .then(ensureAlarms).then(() => {
        sendResponse({ok: true});
        if (!msg.museMode) void pollLocalJobs();
      }).catch((error) => {
        console.warn("[tau] Loi doi che do:", String(error));
        sendResponse({ok: false, error: compactError(error)});
      });
    return true;
  }
  if (msg.type === "status") {
    const settings = withTimeout(Promise.resolve().then(() => chrome.storage.local.get(
      ["muse_trigger_mode", "last_trigger_run_id", "github_token", "source_blocked"],
    )), POPUP_STORAGE_TIMEOUT_MS, "popup settings").catch(() => ({}));
    Promise.all([loadPopupState(), settings]).then(([, d]) => sendResponse({...popupState, running: running || pollingQueue,
      muse_trigger_mode: !!d.muse_trigger_mode,
      source_blocked: !!d.source_blocked,
      last_trigger_run_id: d.last_trigger_run_id || null,
      has_github_token: !!d.github_token}));
    return true;
  }
});

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const jitter = () => sleep(1000 + Math.random() * 1000); // nghi 1-2s
function isoVN(d = new Date()) { // ISO gio Viet Nam +07:00
  const p = (n) => String(n).padStart(2, "0");
  const vn = new Date(d.getTime() + (7 * 60 + d.getTimezoneOffset()) * 60000);
  return `${vn.getFullYear()}-${p(vn.getMonth()+1)}-${p(vn.getDate())}T${p(vn.getHours())}:${p(vn.getMinutes())}:${p(vn.getSeconds())}+07:00`;
}
function loadPopupState() {
  if (!popupStateLoad) {
    popupStateLoad = withTimeout(Promise.resolve().then(() => chrome.storage.local.get("state")),
      POPUP_STORAGE_TIMEOUT_MS, "popup state").then(({state}) => {
      popupState = {...(state || {}), ...popupState};
    }).catch(() => {});
  }
  return popupStateLoad;
}

function setState(patch) {
  popupState = {...popupState, ...patch};
  popupStateDirty = true;
  void persistPopupState();
}

async function persistPopupState() {
  if (popupStateWriting) return;
  popupStateWriting = true;
  try {
    await loadPopupState();
    let canRetry = true;
    // One outstanding write keeps an older snapshot from replacing a newer one.
    // The crawler and popup reads continue even if that write never settles.
    while (popupStateDirty) {
      popupStateDirty = false;
      try {
        await chrome.storage.local.set({state: popupState});
        canRetry = true;
      } catch (error) {
        if (canRetry) {
          canRetry = false;
          popupStateDirty = true;
        } else {
          console.warn("Không lưu được trạng thái popup:", String(error));
        }
      }
    }
  } finally {
    popupStateWriting = false;
  }
}

// ------------------------------------------------------------ danh sach tau
async function loadVessels() {
  try {
    const r = await fetch(`${SERVER}/api/danh-sach`, {signal: AbortSignal.timeout(5000)});
    if (r.ok) {
      const data = await r.json();
      const list = Array.isArray(data) ? data : data.vessels;
      if (Array.isArray(list)) return list.map((v) => ({
        mmsi: String(v.mmsi), name: v.name || "",
        shipid: v.shipid ? Number(v.shipid) : null,
        // Chỉ server mới biết tàu nào còn thiếu nhãn; thiếu khóa thì không đọc nhãn.
        ...(Object.hasOwn(v, "vessel_type") ? {vessel_type: v.vessel_type || null} : {})}));
    }
  } catch (e) { /* dung fallback nhung san */ }
  return FALLBACK_VESSELS;
}

// -------------------------------------------------------------- Đọc 1 tàu
function withTimeout(promise, ms, label) {
  let timer;
  const limit = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error("timeout " + label + " " + ms + "ms")), ms);
  });
  return Promise.race([promise, limit]).finally(() => clearTimeout(timer));
}

const closing = new Map();
let tabsCreating = 0;
function resolveTabLane(url, lane) {
  if (lane === "scheduled" || lane === "priority") return lane;
  if (typeof url === "string") {
    const detailsMatch = url.match(/\/details\/ships\/shipid:(\d+)/i);
    if (detailsMatch) {
      const active = detailsLanes.get(detailsMatch[1]);
      if (active && active.length) return active[active.length - 1];
    }
    if (/\/en\/ais\/home\/?$/i.test(url)) return "priority";
  }
  return priorityRunning ? "priority" : "scheduled";
}
async function withDetailsLane(shipid, lane, fn) {
  const key = String(shipid);
  let stack = detailsLanes.get(key);
  if (!stack) {
    stack = [];
    detailsLanes.set(key, stack);
  }
  stack.push(lane);
  try {
    return await fn();
  } finally {
    const idx = stack.lastIndexOf(lane);
    if (idx >= 0) stack.splice(idx, 1);
    if (!stack.length) detailsLanes.delete(key);
  }
}
function closeTab(id) {
  if (closing.has(id)) return closing.get(id);
  if (!openTabs.has(id)) {
    laneTabs.scheduled.delete(id);
    laneTabs.priority.delete(id);
    return Promise.resolve();
  }
  const job = (async () => {
    try {
      // Không chờ tabs.get trước khi đóng. Thử lại một lần nếu Chrome đang bận.
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          await withTimeout(chrome.tabs.remove(id), 1500, "close");
          openTabs.delete(id);
          laneTabs.scheduled.delete(id);
          laneTabs.priority.delete(id);
          return;
        } catch (e) {
          if (/No tab with id/i.test(String(e))) {
            openTabs.delete(id);
            laneTabs.scheduled.delete(id);
            laneTabs.priority.delete(id);
            return;
          }
          if (attempt) console.warn("[tau] Khong dong duoc tab", id, String(e));
          else await sleep(150);
        }
      }
    } finally {
      closing.delete(id);
    }
  })();
  closing.set(id, job);
  return job;
}
function closeLaneTabs(lane) {
  const bucket = laneTabs[lane];
  if (!bucket || !bucket.size) return Promise.resolve();
  return Promise.all([...bucket].map(closeTab));
}
function closeOpenTabs() {
  return Promise.all([...openTabs].map(closeTab));
}
async function waitForTabSlot(timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  while (!stopReason()) {
    if (openTabs.size + tabsCreating < MAX_PARALLEL) return true;
    if (Date.now() >= deadline) return false;
    await sleep(120);
  }
  return false;
}
function waitTabLoaded(tabId) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => finish(new Error("timeout load " + LOAD_TIMEOUT_MS + "ms")), LOAD_TIMEOUT_MS);
    function finish(error) {
      clearTimeout(timer);
      chrome.tabs.onUpdated.removeListener(updated);
      chrome.tabs.onRemoved.removeListener(removed);
      if (error) reject(error);
      else resolve();
    }
    function updated(id, info) {
      if (id === tabId && info.status === "complete") finish();
    }
    function removed(id) {
      if (id === tabId) finish(new Error("tab da dong"));
    }
    chrome.tabs.onUpdated.addListener(updated);
    chrome.tabs.onRemoved.addListener(removed);
    chrome.tabs.get(tabId).then(tab => updated(tabId, tab), finish);
  });
}
async function openMapTab(url, lane) {
  const resolvedLane = resolveTabLane(url, lane);
  if (resolvedLane === "priority" && openTabs.size + tabsCreating >= MAX_PARALLEL) {
    const gotSlot = await waitForTabSlot(15000);
    if (!gotSlot) throw new Error(stopReason() || "cho slot tab");
  }
  if (openTabs.size + tabsCreating >= MAX_PARALLEL) throw new Error(`Da du ${MAX_PARALLEL} tab thu thap`);
  tabsCreating++;
  laneCreating[resolvedLane]++;
  let released = false;
  let timedOut = false;
  const release = () => {
    if (!released) {
      released = true;
      tabsCreating = Math.max(0, tabsCreating - 1);
      laneCreating[resolvedLane] = Math.max(0, laneCreating[resolvedLane] - 1);
    }
  };
  const pending = Promise.resolve().then(() => chrome.tabs.create({url, active: false})).then(tab => {
    release();
    if (timedOut) {
      if (tab?.id != null) {
        Promise.resolve().then(() => chrome.tabs.remove(tab.id)).catch(() => {});
      }
      return null;
    }
    openTabs.add(tab.id);
    laneTabs[resolvedLane].add(tab.id);
    return tab.id;
  }).catch((err) => {
    release();
    throw err;
  });
  try {
    return await withTimeout(pending, 5000, "create");
  } catch (e) {
    timedOut = true;
    release();
    // Nếu Chrome trả tab sau hạn, nhánh .then ở trên sẽ đóng ngay tab mồ côi.
    pending.catch(() => {});
    throw e;
  }
}
function stopReason() {
  return cancelRequested ? "da dung boi nguoi dung" : blockDetected ? "dung do bi chan" : "";
}

// Gộp các trường công khai của bảng tàu (chỉ khi MMSI khớp) vào kết quả tọa độ.
// Tọa độ vẫn là của dấu tàu; không dùng dòng Lat/Long của bảng.
function withPanelFields(stable, panelText, v, wantType) {
  const out = {...stable, ...parsePanelFields(panelText, v.mmsi)};
  if (out.ais_age_seconds_at_read === null) {
    // Bản đồ không hiện tuổi AIS ngoài bảng: dùng dòng "AIS Roaming/Terrestrial/Satellite ... ago"
    // của đúng tàu trong bảng, tránh mở thêm trang hồ sơ.
    const age = parsePublicAge(panelAgeLabel(panelText, v.mmsi));
    if (age !== null) out.ais_age_seconds_at_read = age;
  }
  if (wantType) {
    const vesselType = parsePanelVesselType(panelText, v.mmsi);
    if (vesselType) out.vessel_type = vesselType;
  }
  return out;
}

async function stablePosition(tabId, v, wantType = false) {
  // Một hạn chung kể cả khi executeScript bị treo hoặc dấu tàu xuất hiện trễ.
  const deadline = Date.now() + MAP_MARKER_TIMEOUT_MS;
  let prev = null, error = "dau tau chua on dinh";
  let stable = null, panelWaitUntil = 0, panel = null, panelRepeats = 0, hungProbes = 0;
  // Hết chờ bảng: có bảng đúng MMSI (dù thiếu hành trình) thì chờ PANEL_WAIT_MS sau khi tọa độ ổn định;
  // CHƯA thấy bảng nào thì chờ tới hạn chung (đo thật 21/12: RAP GHE 38 có tọa độ nhưng mất hết trường
  // 2 lượt liền khi máy lag, dù web vẫn hiện đủ bảng và bộ tách đọc đúng).
  const panelWaitOver = () => Date.now() >= (panel ? panelWaitUntil : deadline);
  const finish = () => {
    const out = withPanelFields(stable, panel, v, wantType);
    // Chẩn đoán chỉ ghi ra console service worker; không thêm khóa vào bản ghi (giữ hợp đồng ingest).
    const note = !panel ? "khong thay bang tau" :
      !/\bCurrent voyage\b[\s\S]*\bETA\b/.test(panel) ? "bang thieu hanh trinh" : "";
    if (note) console.warn("[tau]", v.mmsi, note, hungProbes ? `(doc treo ${hungProbes} lan)` : "");
    return out;
  };
  while (Date.now() < deadline && !stopReason()) {
    // Mỗi lần đọc có hạn riêng (đo thật 21/12: RAP GHE 38 có 1 lần executeScript treo tới hết hạn
    // 15 s nên mất cả tàu). Lần đọc treo thì đọc lại; tọa độ đã ổn định và hết chờ bảng thì trả với
    // bảng đọc được gần nhất; hết hạn chung mà chưa ổn định mới báo lỗi "timeout marker" như cũ.
    let pos;
    try {
      [{result: pos} = {}] = await withTimeout(chrome.scripting.executeScript({
        target: {tabId}, world: "MAIN", func: readVisibleMarker, args: [v.shipid, BLOCK_MARKERS, true],
      }), Math.max(1, Math.min(MARKER_PROBE_TIMEOUT_MS, deadline - Date.now())), "marker");
    } catch (err) {
      if (!String(err?.message || "").startsWith("timeout marker")) throw err;
      hungProbes++;
      if (stable && !stopReason() && (panelWaitOver() || Date.now() >= deadline)) return finish();
      if (Date.now() >= deadline || stopReason()) throw err;
      prev = null;
      continue;
    }

    if (pos?.error === "blocked") {
      blockDetected = true;
      closeOpenTabs();
      return {error: "blocked"};
    }
    if (stopReason()) break;
    if (v.mmsi && pos?.mmsi && String(pos.mmsi) !== String(v.mmsi)) return {error: "sai MMSI tren ban do"};
    // Giữ bảng tàu gần nhất có MMSI khớp; bảng của tàu khác bị bỏ qua.
    const panelMatched = Boolean(pos?.panelText) && panelMatchesMmsi(pos.panelText, v.mmsi);
    if (panelMatched) {
      panelRepeats = pos.panelText === panel ? panelRepeats + 1 : 1;
      panel = pos.panelText;
    }

    if (pos?.shipid === v.shipid && Number.isFinite(pos.lat) && Number.isFinite(pos.lon) &&
        Math.abs(pos.lat) <= 90 && Math.abs(pos.lon) <= 180) {
      if (prev && pos.lat === prev.lat && pos.lon === prev.lon) {
        stable = {lat: Math.round(pos.lat * 1e4) / 1e4, lon: Math.round(pos.lon * 1e4) / 1e4,
          position_read_at: new Date().toISOString(),
          ais_age_seconds_at_read: parsePublicAge(pos.ageLabel ?? prev.ageLabel)};
        // Tọa độ đã ổn định; chờ thêm một lúc ngắn cho bảng tàu đúng MMSI hiện đủ.
        // Phần hành trình hiện SAU phần đầu (đo thật 21/12: THUAN TRUNG 16 mất cảng đi/ATD/cảng đến vì
        // bảng thiếu hành trình vẫn "không đổi qua 3 lần đọc"). Bảng thật luôn có mục "Current voyage"
        // (kể cả tàu cá), nên chỉ trả sớm khi đã có hành trình tới dòng ETA và không đổi qua 2 lần đọc;
        // còn lại chờ theo panelWaitOver() rồi dùng bảng đọc được gần nhất.
        const voyageDone = /\bCurrent voyage\b[\s\S]*\bETA\b/.test(pos.panelText || "");
        if (panelMatched && /\bLatest AIS information\b/.test(pos.panelText) &&
            panelRepeats >= 2 && voyageDone) return finish();
        panelWaitUntil ||= Date.now() + PANEL_WAIT_MS;
        if (panelWaitOver()) return finish();
      }
      prev = pos;
      error = "dau tau chua on dinh";
    } else {
      prev = null;
      error = typeof pos?.error === "string" ? pos.error.slice(0, 90) : "toa do khong hop le";
    }
    const remaining = deadline - Date.now();
    if (remaining > 0) await sleep(Math.min(450, remaining));
  }
  if (stable && !stopReason()) return finish();
  return {error: stopReason() || (SOURCE_MISSING_ERRORS.has(error) ? error : "timeout: " + error)};
}


function hasRealVesselName(name, mmsi) {
  if (typeof name !== "string") return false;
  const trimmed = name.trim();
  if (!trimmed) return false;
  if (mmsi != null && mmsi !== "" && trimmed === String(mmsi)) return false;
  if (/^\d{9}$/.test(trimmed)) return false;
  if (/^(?:t[aà]u|vessel)(?:\s*[·\-:]\s*\d*|\s+\d{9})?$/i.test(trimmed)) return false;
  return true;
}

// shipid hợp lệ là số nguyên dương (nhận cả chuỗi chỉ gồm chữ số), ngược lại null.
function positiveShipid(value) {
  const n = typeof value === "string" && /^\d+$/.test(value.trim()) ? Number(value) : value;
  return Number.isSafeInteger(n) && n > 0 ? n : null;
}

function emptyRecord(v) {
  return {mmsi: v.mmsi, name: v.name, shipid: positiveShipid(v.shipid), status: "error",
    ais_received_at: null, lat: null, lon: null,
    coordinate_source: "marinetraffic_map", speed_kn: null, course_deg: null,
    heading_deg: null, nav_status: null, draught_m: null, origin_port: null,
    atd: null, destination_port: null, eta: null,
    // Từ v2.6.0: trường công khai của bảng tàu (panel-fields.js).
    imo: null, callsign: null, flag: null, origin_locode: null, destination_locode: null,
    ais_source: null};
}
// Tóm tắt ngắn trường bảng tàu cho popup khi test 4 tàu (không có thì trả rỗng).
function panelSummary(r) {
  const parts = [r.speed_kn != null ? r.speed_kn + " kn" : null, r.nav_status,
    r.origin_port || r.destination_port ? (r.origin_port || "?") + " → " + (r.destination_port || "?") : null,
    r.eta ? "ETA " + r.eta : null].filter(Boolean);
  const panelRead = r.imo || r.callsign || r.flag || r.ais_source;
  return parts.length ? " · " + parts.join(" · ") : (panelRead ? " · bang tau: khong tach duoc truong" : " · chua doc duoc bang tau");
}

// ---------------------------------------------------- Tra shipid còn thiếu (tầng 2)
// Lý do lỗi ASCII, ngắn, cùng kiểu các lỗi khác ("Có nhiều hồ sơ..." => "co nhieu ho so...").
function asciiReason(text) {
  const plain = String(text || "loi khong ro").normalize("NFD").replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d").replace(/Đ/g, "D").replace(/[^\x20-\x7e]/g, " ")
    .replace(/\s+/g, " ").trim().replace(/[.\s]+$/, "");
  const lowered = /^[A-Z][a-z]/.test(plain) ? plain[0].toLowerCase() + plain.slice(1) : plain;
  return compactError(lowered || "loi khong ro");
}
function shipidLookupKey(v) {
  const mmsi = String(v?.mmsi ?? "").trim();
  if (!/^\d{9}$/.test(mmsi) || !hasRealVesselName(v?.name, mmsi)) return null;
  return mmsi + "|" + normalizedVesselName(v.name);
}
function loadShipidFailures() {
  if (!shipidFailuresLoad) {
    shipidFailuresLoad = storageGet("shipid_lookup_failed", "read shipid failures").then((d) => {
      const saved = d?.shipid_lookup_failed;
      if (!saved || typeof saved !== "object") return;
      for (const [key, entry] of Object.entries(saved)) {
        if (shipidLookupFailed.has(key) || !Number.isFinite(entry?.at) ||
            Date.now() - entry.at >= SHIPID_LOOKUP_RETRY_MS) continue;
        shipidLookupFailed.set(key, {at: entry.at, reason: asciiReason(entry.reason)});
      }
    }).catch(() => {});
  }
  return shipidFailuresLoad;
}
function saveShipidFailures() {
  const now = Date.now();
  for (const [key, entry] of shipidLookupFailed)
    if (now - entry.at >= SHIPID_LOOKUP_RETRY_MS) shipidLookupFailed.delete(key);
  const kept = [...shipidLookupFailed].slice(-MAX_SHIPID_FAILURES_SAVED);
  return storageSet({shipid_lookup_failed: Object.fromEntries(kept)}, "save shipid failures");
}
// Lỗi tạm do tab/đang dừng thì không giữ 6 giờ.
function transientLookupError(reason) {
  return /da du \d+ tab|cho slot tab|da dung boi nguoi dung|dung do bi chan/i.test(reason);
}
// Trả {shipid} khi đúng một hồ sơ công khai khớp cả tên và MMSI, ngược lại {error}.
async function resolveMissingShipid(v, lane) {
  const key = shipidLookupKey(v);
  if (!key) return {error: "chua co shipid"};
  if (resolvedShipids.has(key)) return {shipid: resolvedShipids.get(key)};
  await loadShipidFailures();
  const failed = shipidLookupFailed.get(key);
  if (failed && Date.now() - failed.at < SHIPID_LOOKUP_RETRY_MS)
    return {error: "khong tra duoc shipid: " + failed.reason};
  if (shipidLookupsInFlight.has(key)) return shipidLookupsInFlight.get(key);
  if (stopReason()) return {error: stopReason()};
  if (shipidLookupsThisCycle >= MAX_SHIPID_LOOKUPS_PER_CYCLE)
    return {error: `khong tra duoc shipid: da tra du ${MAX_SHIPID_LOOKUPS_PER_CYCLE} tau trong luot nay`};
  shipidLookupsThisCycle++;
  const mmsi = key.slice(0, 9);
  const job = (async () => {
    let reason;
    try {
      const res = await lookupByNameAndMmsi(v.name.trim(), mmsi,
        {lane, deadline: Date.now() + SHIPID_LOOKUP_BUDGET_MS});
      const only = Array.isArray(res?.candidates) && res.candidates.length === 1 ? res.candidates[0] : null;
      const shipid = positiveShipid(only?.shipid);
      if (shipid && (only.mmsi == null || String(only.mmsi) === mmsi)) {
        resolvedShipids.set(key, shipid);
        if (shipidLookupFailed.delete(key)) await saveShipidFailures();
        return {shipid};
      }
      reason = res?.error || (Array.isArray(res?.candidates) && res.candidates.length > 1
        ? "nhieu ket qua" : only ? "shipid khong hop le" : "khong co ket qua");
    } catch (error) {
      reason = error?.message || error;
    }
    if (stopReason()) return {error: stopReason()};
    reason = asciiReason(reason);
    if (!transientLookupError(reason)) {
      shipidLookupFailed.delete(key);
      shipidLookupFailed.set(key, {at: Date.now(), reason});
      await saveShipidFailures();
    }
    return {error: "khong tra duoc shipid: " + reason};
  })();
  shipidLookupsInFlight.set(key, job);
  try {
    return await job;
  } finally {
    shipidLookupsInFlight.delete(key);
  }
}

async function crawlOne(v, lane = "scheduled") {
  if (stopReason()) return {...emptyRecord(v), error: stopReason()};
  let shipid = positiveShipid(v.shipid);
  if (!shipid) {
    // Tra trước khi mở tab bản đồ; tab tra cứu đóng xong mới mở tab bản đồ (mỗi tàu tối đa 1 tab).
    const resolved = await resolveMissingShipid(v, lane);
    if (!resolved.shipid) return {...emptyRecord(v), error: resolved.error || "chua co shipid"};
    shipid = resolved.shipid;
  }
  v = {...v, shipid};
  const rec = emptyRecord(v);
  if (stopReason()) return {...rec, error: stopReason()};
  const url = "https://www.marinetraffic.com/en/ais/home/zoom:17/shipid:" + v.shipid;
  // Bảng tàu công khai được đọc mỗi lượt (tốc độ, hướng, hành trình...). Loại tàu gần như
  // không đổi: chỉ thêm khóa vessel_type khi server báo tàu này chưa có nhãn.
  const needType = Object.hasOwn(v, "vessel_type") && !v.vessel_type;
  const tabId = await openMapTab(url, lane);
  let pos;
  try {
    if (stopReason()) return {...rec, error: stopReason()};
    await waitTabLoaded(tabId);
    pos = await stablePosition(tabId, v, needType);
  } finally {
    await closeTab(tabId);
  }
  if (pos.error) return {...rec, error: pos.error};
  const needAge = pos.ais_age_seconds_at_read === null;
  const needName = !hasRealVesselName(v.name, v.mmsi);
  // Bảng tàu trên bản đồ chưa cho nhãn thì đọc dòng "Vessel type" ở hồ sơ công khai,
  // nhưng không mở riêng trang hồ sơ cho cùng một tàu quá một lần mỗi 6 giờ.
  const missingType = needType && !pos.vessel_type;
  const typeDetailsDue = missingType &&
    Date.now() - (typeDetailsTried.get(v.shipid) || 0) >= TYPE_DETAILS_RETRY_MS;
  if ((needAge || needName || typeDetailsDue) && !stopReason()) {
    try {
      if (missingType) typeDetailsTried.set(v.shipid, Date.now());
      const details = await withDetailsLane(v.shipid, lane,
        () => fetchPublicDetails(v.shipid, needAge, needName, missingType));
      if (v.mmsi && details && details.mmsi !== String(v.mmsi)) return {...rec, error: "sai MMSI tren ho so tau"};
      if (missingType && details?.vesselType) pos.vessel_type = details.vesselType;
      if (needAge && details?.age != null) {
        pos.ais_age_seconds_at_read = details.age;
        pos.ais_age_read_at = details.readAt;
      }
      if (needName && details?.name && hasRealVesselName(details.name, v.mmsi)) {
        rec.name = details.name;
      }
    } catch (error) {
      console.warn(`Không đọc được hồ sơ công khai của ${v.mmsi}:`, String(error));
    }
  }
  return {...rec, ...pos, status: "ok"};
}


// ------------------------------------------------------------------ 1 chu ky
async function runCycle(limit, selected, scheduledJob) {
  if (running) return;
  running = true;
  cancelRequested = false;
  blockDetected = false;
  shipidLookupsThisCycle = 0;
  let heartbeat;
  try {
    scheduledActive = Boolean(scheduledJob);
    await closeOpenTabs();
    let vessels = selected || await loadVessels();
    const totalBeforeLimit = vessels.length;
    if (limit > 0) vessels = vessels.slice(0, limit); // ton trong limit tuyet doi
    console.log(`[tau] limit=${limit || "all"}: chay ${vessels.length}/${totalBeforeLimit} tau`);
    const started = isoVN();
    void setState({running: true, started_at: started, limit: limit || 0,
                    current_index: null, current_vessel: null, progress: `0/${vessels.length}`,
                    total: vessels.length, done: 0, ok: 0, error: 0,
                    blocked: false, cancelled: false, samples: [], delivered: null,
                    last_error: null, status_reason: null, recent_errors: []});
    const results = new Array(vessels.length);
    let done = 0, ok = 0;
    let currentVessel = null;
    let lastError = null;
    let statusReason = null;
    const recentErrors = [];
    let cleanupError;
    let progressRequest;
    function reportProgress() {
      if (progressRequest) return;
      const reason = cancelRequested ? "cancelled"
        : blockDetected ? "blocked"
        : cleanupError ? "cleanup_error"
        : statusReason;
      const body = {
        done, total: vessels.length, ok, errors: done - ok,
        ...(currentVessel ? {current_vessel: currentVessel} : {}),
        ...(lastError ? {last_error: lastError} : {}),
        ...(reason ? {reason} : {}),
      };
      progressRequest = workerPost("/api/jobs/progress", body, 2000).catch((error) => {
        console.warn("[tau] Khong gui duoc tien do:", compactError(error));
      }).finally(() => { progressRequest = null; });
    }
    reportProgress();
    heartbeat = setInterval(reportProgress, 15000);

    async function collectVessel(vessel, index) {
      const label = `${vessel.name || vessel.mmsi} (${vessel.mmsi})`;
      currentVessel = label;
      void setState({current_index: index + 1, current_vessel: label});
      try { results[index] = await crawlOne(vessel, "scheduled"); }
      catch (error) {
        results[index] = {...emptyRecord(vessel), error: stopReason() || String(error)};
      }
      done++;
      if (results[index].status === "ok") {
        ok++;
      } else {
        const errText = compactError(results[index].error || "loi khong ro");
        lastError = errText;
        statusReason = classifyErrorReason(errText) || statusReason;
        recentErrors.push({
          mmsi: vessel.mmsi,
          name: (vessel.name || "").slice(0, 48),
          error: errText,
        });
        if (recentErrors.length > MAX_RECENT_ERRORS) recentErrors.shift();
      }
      if (done === 1 && done < vessels.length) reportProgress();
      void setState({done, progress: `${done}/${vessels.length}`, ok, error: done - ok,
        blocked: blockDetected, last_error: lastError, status_reason: statusReason,
        recent_errors: recentErrors.slice()});
    }

    // Chờ cả nhóm đóng tab trước khi mở nhóm tiếp theo.
    for (let start = 0; start < vessels.length && !stopReason(); ) {
      const batchCap = (priorityRunning || pendingWake) ? Math.max(1, MAX_PARALLEL - 1) : MAX_PARALLEL;
      const slice = vessels.slice(start, start + batchCap);
      const batchStart = start;
      start += slice.length;
      await Promise.all(slice.map((vessel, index) => collectVessel(vessel, batchStart + index)));
      if (stopReason()) break;
      if (laneTabs.scheduled.size) await closeLaneTabs("scheduled");
      if (laneTabs.scheduled.size || laneCreating.scheduled) {
        if (done < vessels.length) {
          cleanupError = "tab lo truoc chua dong";
          lastError = cleanupError;
          statusReason = "cleanup_error";
        }
        break;
      }
      if (scheduledJob && !priorityRunning && (done < vessels.length || pendingWake) &&
          !stopReason() && !laneTabs.scheduled.size && !laneCreating.scheduled) {
        await runPendingPriorityJobs();
        if (stopReason()) break;
        if (laneTabs.scheduled.size) await closeLaneTabs("scheduled");
        if (laneTabs.scheduled.size || laneCreating.scheduled) {
          if (done < vessels.length) {
            cleanupError = "tab lo truoc chua dong";
            lastError = cleanupError;
            statusReason = "cleanup_error";
          }
          break;
        }
      }
      if (done < vessels.length) {
        reportProgress();
        await jitter();
      }
    }
    scheduledActive = false;
    clearInterval(heartbeat);
    currentVessel = null;
    const collected = isoVN();
    // results là mảng thưa sau khi bấm Dừng hoặc gặp trang chặn.
    const filled = vessels.map((v, i) => results[i] ||
      {...emptyRecord(v), error: stopReason() || cleanupError || "chua chay"});
    // Chi lay toa do: moc thoi gian dung collected_at de database chong
    // trung va UI tinh tuoi du lieu. Tau loi giu ais_received_at null de
    // khong ghi de du lieu ok cu.
    for (const r of filled) if (r.status === "ok") r.ais_received_at = collected;
    const payload = {
      run_id: `run-${collected.slice(0, 10)}-${collected.slice(11, 19).replaceAll(":", "")}-${Date.now() % 1000}`,
      collected_at: collected,
      source: "MarineTraffic Chrome extension (profile chinh)",
      vessels: filled,
      ...(scheduledJob && {scheduled_job_id: scheduledJob.id, scheduled_claimed_at: scheduledJob.claimed_at}),
    };
    await progressRequest;
    if (done) {
      reportProgress();
      await progressRequest;
    }
    let sent = null;
    let deliveryError = null;
    let deliveryReason = null;
    try {
      sent = await sendResult(payload);
    } catch (error) {
      deliveryError = compactError(error);
      deliveryReason = /timeout/i.test(deliveryError) ? "download_timeout" : "download_error";
      console.warn("[tau] Khong gui/tai duoc ket qua:", deliveryError);
    }
    if (priorityPromise) {
      await priorityPromise.catch(() => {});
    }
    const finalLastError = deliveryError || lastError;
    const finalStatusReason = deliveryReason
      || (cancelRequested ? "cancelled" : blockDetected ? "blocked" : cleanupError ? "cleanup_error" : statusReason);
    setState({running: false, current_vessel: null, last_run_at: collected,
      total: vessels.length, done, ok, error: done - ok,
      samples: limit === 4 ? filled.map((r, i) => r.name + " · " +
        (r.status === "ok" ? r.lat.toFixed(4) + ", " + r.lon.toFixed(4) + panelSummary(r) : r.error) +
        (r.shipid && !positiveShipid(vessels[i].shipid) ? " · shipid moi " + r.shipid : "")) : [],
      blocked: blockDetected, cancelled: cancelRequested, delivered: sent,
      last_error: finalLastError, status_reason: finalStatusReason,
      recent_errors: recentErrors.slice()});
    if (limit === 4 && !stopReason() && filled.some(r => r.status === "ok") &&
        (await storageGet("source_blocked", "read source_blocked")).source_blocked) {
      await storageSet({source_blocked: false}, "clear source_blocked");
      await ensureAlarms();
    }
    return sent;
  } finally {
    clearInterval(heartbeat);
    scheduledActive = false;
    if (priorityPromise) {
      await priorityPromise.catch(() => {});
    }
    await closeOpenTabs();
    running = false;
    if (blockDetected) {
      pendingWake = false;
      await storageSet({source_blocked: true}, "set source_blocked");
      await ensureAlarms();
    } else if (!pollingQueue && pendingWake) {
      pendingWake = false;
      Promise.resolve().then(() => {
        if (!running && !pollingQueue && !blockDetected) return pollLocalJobs();
      });
    }
  }
}

function abortWait() {
  if (waitRetryTimer) {
    clearTimeout(waitRetryTimer);
    waitRetryTimer = null;
  }
  const controller = waitController;
  waitController = null;
  waitingForJob = false;
  if (controller) {
    try { controller.abort(); } catch (e) {}
  }
}

async function workerPost(path, payload, timeoutMs = 5000, externalSignal = null) {
  const {ingestToken} = await withTimeout(chrome.storage.local.get(["ingestToken"]), 2000, "read ingest token");
  let signal;
  let timer;
  let onExternalAbort;
  if (typeof AbortController === "function") {
    const controller = new AbortController();
    signal = controller.signal;
    if (externalSignal) {
      if (externalSignal.aborted) {
        controller.abort(externalSignal.reason);
      } else {
        onExternalAbort = () => controller.abort(externalSignal.reason);
        externalSignal.addEventListener("abort", onExternalAbort, {once: true});
      }
    }
    timer = setTimeout(() => controller.abort(new Error(`timeout ${path} ${timeoutMs}ms`)), timeoutMs);
  } else {
    signal = AbortSignal.timeout(timeoutMs);
  }
  try {
    const response = await fetch(SERVER + path, {
      method: "POST", headers: {"Content-Type": "application/json",
        ...(ingestToken ? {"X-Ingest-Token": ingestToken} : {})},
      body: JSON.stringify(payload), signal,
    });
    if (!response.ok) throw Error(`HTTP ${response.status}`);
    return response.json();
  } finally {
    if (timer !== undefined) clearTimeout(timer);
    if (externalSignal && onExternalAbort) externalSignal.removeEventListener("abort", onExternalAbort);
  }
}

async function waitForLocalJob() {
  if (waitingForJob || running || pollingQueue || blockDetected || cancelRequested ||
      typeof AbortController !== "function") return;
  const settings = await storageGet(["muse_trigger_mode", "source_blocked"], "wait settings");
  if (settings.source_blocked || waitingForJob || running || pollingQueue ||
      blockDetected || cancelRequested) return;
  const controller = new AbortController();
  waitingForJob = true;
  waitController = controller;
  const startedAt = Date.now();
  let res = null;
  try {
    res = await workerPost(
      "/api/jobs/wait",
      {scheduled: !settings.muse_trigger_mode, timeout: 25},
      30000,
      controller.signal,
    );
  } catch (error) {
    return;
  } finally {
    if (waitController === controller) {
      waitingForJob = false;
      waitController = null;
    }
  }
  if (controller.signal.aborted || blockDetected || cancelRequested) return;
  if (res?.wake === true) {
    if (!running && !pollingQueue) {
      Promise.resolve().then(() => {
        if (!running && !pollingQueue && !blockDetected && !cancelRequested) return pollLocalJobs();
      });
    }
  } else if (res && res.wake === false && Date.now() - startedAt >= 5000 &&
      !running && !pollingQueue && !waitingForJob) {
    if (waitRetryTimer) clearTimeout(waitRetryTimer);
    waitRetryTimer = setTimeout(() => {
      waitRetryTimer = null;
      void waitForLocalJob();
    }, 200);
  }
}

async function saveScheduledClaim(job) {
  const active_scheduled_claim = job ? {id: job.id, claimed_at: job.claimed_at} : null;
  try {
    await withTimeout(chrome.storage.local.set({active_scheduled_claim}), 2000, "save scheduled claim");
  } catch (error) {
    console.warn("Không lưu được lượt định kỳ:", String(error));
  }
}

async function enrichLookupCandidate(candidate, lane = "priority") {
  const shipid = Number(candidate?.shipid);
  const failed = (err) => ({
    ...candidate,
    lat: null,
    lon: null,
    coordinate_source: null,
    position_read_at: null,
    ais_age_seconds_at_read: null,
    ais_age_read_at: null,
    position_error: compactError(err || "khong doc duoc toa do"),
  });
  if (stopReason()) return failed(stopReason());
  if (lane === "priority") {
    const gotSlot = await waitForTabSlot(15000);
    if (!gotSlot) return failed(stopReason() || "cho slot tab");
  }
  let rec;
  try {
    rec = await crawlOne({mmsi: candidate.mmsi || "", name: candidate.name || "", shipid}, lane);
  } catch (error) {
    return failed(stopReason() || error);
  }
  if (rec?.status === "ok" && Number.isFinite(rec.lat) && Number.isFinite(rec.lon)) {
    return {
      ...candidate,
      lat: rec.lat,
      lon: rec.lon,
      coordinate_source: rec.coordinate_source || "marinetraffic_map",
      position_read_at: rec.position_read_at || null,
      ais_age_seconds_at_read: Number.isFinite(rec.ais_age_seconds_at_read) ? rec.ais_age_seconds_at_read : null,
      ais_age_read_at: rec.ais_age_read_at || rec.position_read_at || null,
      position_error: null,
    };
  }
  return failed(rec?.error || stopReason() || "khong doc duoc toa do");
}

async function enrichLookupCandidates(candidates, lane = "priority") {
  if (!Array.isArray(candidates) || !candidates.length) return candidates;
  const targets = [];
  for (let i = 0; i < candidates.length && targets.length < MAX_PARALLEL; i++) {
    const shipid = Number(candidates[i]?.shipid);
    if (Number.isSafeInteger(shipid) && shipid > 0) targets.push(i);
  }
  if (!targets.length) return candidates;
  const chunkSize = scheduledActive ? 1 : Math.min(targets.length, MAX_PARALLEL);
  const enriched = candidates.slice();
  try {
    for (let start = 0; start < targets.length && !stopReason(); start += chunkSize) {
      const chunk = targets.slice(start, start + chunkSize);
      await Promise.all(chunk.map(async (index) => {
        enriched[index] = await enrichLookupCandidate(candidates[index], lane);
      }));
    }
  } finally {
    if (laneTabs[lane]?.size) await closeLaneTabs(lane);
  }
  return enriched;
}

async function runPriorityLookupJob(job) {
  let result;
  try {
    if (scheduledActive) {
      const gotSlot = await waitForTabSlot(15000);
      if (!gotSlot) result = {error: stopReason() || "cho slot tab"};
    }
    if (!result) {
      result = await lookupVessel(job.target, job.mmsi);
      if (Array.isArray(result?.candidates) && result.candidates.length > 0) {
        result = {...result, candidates: await enrichLookupCandidates(result.candidates, "priority")};
      }
    }
  } catch (error) {
    result = {error: String(error)};
  } finally {
    if (laneTabs.priority.size) await closeLaneTabs("priority");
  }
  await workerPost("/api/jobs/finish", {id: job.id, ...result}, 5000);
}

async function runPriorityPositionJobs(jobs) {
  const vessels = jobs.map(item => ({...item.vessel, shipid: item.vessel?.shipid ? Number(item.vessel.shipid) : null}));
  const batch = vessels.slice(0, MAX_PARALLEL);
  const results = new Array(batch.length);
  const concurrency = scheduledActive ? 1 : batch.length;
  try {
    for (let start = 0; start < batch.length && !stopReason(); start += concurrency) {
      const chunk = batch.slice(start, start + concurrency);
      await Promise.all(chunk.map(async (vessel, offset) => {
        const idx = start + offset;
        if (Number.isSafeInteger(vessel.shipid) && vessel.shipid > 0) {
          const gotSlot = await waitForTabSlot(15000);
          if (!gotSlot) {
            results[idx] = {...emptyRecord(vessel), error: stopReason() || "cho slot tab"};
            return;
          }
        }
        try { results[idx] = await crawlOne(vessel, "priority"); }
        catch (error) { results[idx] = {...emptyRecord(vessel), error: stopReason() || String(error)}; }
      }));
    }
  } finally {
    if (laneTabs.priority.size) await closeLaneTabs("priority");
  }
  const collected = isoVN();
  const filled = batch.map((v, i) => results[i] || {...emptyRecord(v), error: stopReason() || "chua chay"});
  for (const r of filled) if (r.status === "ok") r.ais_received_at = collected;
  const payload = {
    run_id: `run-${collected.slice(0, 10)}-${collected.slice(11, 19).replaceAll(":", "")}-${Date.now() % 1000}`,
    collected_at: collected,
    source: "MarineTraffic Chrome extension (priority)",
    vessels: filled,
  };
  await sendResult(payload);
}

function runParallelPriorityLane() {
  if (priorityRunning || blockDetected || stopReason()) return priorityPromise;
  priorityRunning = true;
  priorityPromise = (async () => {
    try {
      for (let burst = 0; burst < 5 && !stopReason(); burst++) {
        pendingWake = false;
        let jobs;
        try {
          const res = await workerPost("/api/jobs/claim", {scheduled: false, priority_only: true}, 2000);
          jobs = Array.isArray(res?.jobs) ? res.jobs : [];
        } catch (error) {
          pendingWake = true;
          break;
        }
        if (stopReason()) break;
        if (!jobs.length) {
          if (pendingWake) continue;
          break;
        }
        try {
          if (jobs[0].kind === "lookup") {
            await runPriorityLookupJob(jobs[0]);
          } else if (jobs[0].kind === "position") {
            await runPriorityPositionJobs(jobs);
          } else {
            break;
          }
        } catch (error) {
          console.warn("[tau] Loi lan uu tien:", compactError(error));
          break;
        }
      }
    } finally {
      await closeLaneTabs("priority");
      priorityRunning = false;
      priorityPromise = null;
    }
  })();
  return priorityPromise;
}

async function runPendingPriorityJobs() {
  if (priorityRunning || openTabs.size || tabsCreating) return;
  priorityRunning = true;
  try {
    for (let burst = 0; burst < 5 && !stopReason(); burst++) {
      if (openTabs.size || tabsCreating) return;
      let jobs;
      try {
        const res = await workerPost("/api/jobs/claim", {scheduled: false, priority_only: true}, 2000);
        jobs = Array.isArray(res?.jobs) ? res.jobs : [];
      } catch (error) {
        return;
      }
      if (!jobs.length) {
        pendingWake = false;
        return;
      }
      if (jobs[0].kind === "lookup") {
        await runPriorityLookupJob(jobs[0]);
      } else if (jobs[0].kind === "position") {
        await runPriorityPositionJobs(jobs);
      } else {
        return;
      }
    }
  } finally {
    await closeLaneTabs("priority");
    priorityRunning = false;
  }
}

async function pollLocalJobs() {
  if (running || pollingQueue || blockDetected) return;
  abortWait();
  pollingQueue = true;
  let claimedCount = -1;
  let sourceBlocked = false;
  try {
    const settings = await withTimeout(chrome.storage.local.get([
      "source_blocked", "muse_trigger_mode", "active_scheduled_claim",
    ]), 2000, "read queue settings");
    sourceBlocked = !!settings.source_blocked;
    if (sourceBlocked) return;
    const {jobs} = await workerPost("/api/jobs/claim", {
      scheduled: !settings.muse_trigger_mode,
      interrupted: settings.active_scheduled_claim || undefined,
    });
    claimedCount = Array.isArray(jobs) ? jobs.length : 0;
    if (!claimedCount) return;
    const job = jobs[0];
    if (job.kind === "scheduled" || job.kind === "position") {
      const scheduled = job.kind === "scheduled" ? job : undefined;
      const vessels = scheduled ? scheduled.vessels : jobs.map(item => item.vessel);
      if (scheduled) await saveScheduledClaim(scheduled);
      const sent = await runCycle(0, vessels.map(vessel => ({...vessel, shipid: vessel.shipid ? Number(vessel.shipid) : null})),
        scheduled);
      if (scheduled && sent) await saveScheduledClaim(null);
    } else {
      cancelRequested = false;
      let result;
      try {
        result = await lookupVessel(job.target, job.mmsi);
        if (Array.isArray(result?.candidates) && result.candidates.length > 0) {
          result = {...result, candidates: await enrichLookupCandidates(result.candidates)};
        }
      } catch (error) {
        result = {error: String(error)};
      }
      await workerPost("/api/jobs/finish", {id: job.id, ...result});
    }
  } catch (error) {
    const msg = compactError(error);
    console.warn("Hàng đợi AIS Hub:", msg);
    if (/timeout/i.test(msg) && !running) {
      setState({last_error: msg, status_reason: classifyErrorReason(msg) || "storage_timeout"});
    }
  } finally {
    pollingQueue = false;
    if (blockDetected) {
      pendingWake = false;
      await storageSet({source_blocked: true}, "set source_blocked");
      await ensureAlarms();
    } else if (!running && pendingWake) {
      pendingWake = false;
      Promise.resolve().then(() => {
        if (!running && !pollingQueue && !blockDetected) return pollLocalJobs();
      });
    } else if (!running && !pollingQueue && !blockDetected && !cancelRequested &&
        !pendingWake && claimedCount === 0 && !sourceBlocked) {
      Promise.resolve().then(() => {
        if (!running && !pollingQueue && !blockDetected && !cancelRequested) return waitForLocalJob();
      });
    }
  }
}

async function sendResult(payload) {
  // Gui token da luu tu ban cu neu server yeu cau INGEST_TOKEN.
  try {
    const {ingestToken} = await withTimeout(chrome.storage.local.get(["ingestToken"]), 2000, "read ingest token");
    const r = await fetch(`${SERVER}/api/ingest`, {
      method: "POST",
      headers: {"Content-Type": "application/json",
                ...(ingestToken ? {"X-Ingest-Token": ingestToken} : {})},
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(15000),
    });
    if (r.ok) return "server";
  } catch (e) { /* roi xuong tai file */ }
  const url = "data:application/json;charset=utf-8," +
    encodeURIComponent(JSON.stringify(payload, null, 2));
  await withTimeout(
    Promise.resolve().then(() => chrome.downloads.download({url, filename: `${payload.run_id}.json`})),
    DOWNLOAD_TIMEOUT_MS,
    "download",
  );
  return "downloads";
}
