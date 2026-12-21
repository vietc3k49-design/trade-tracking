// Chỉ đọc ô tìm kiếm, gợi ý và thông tin tàu hiển thị công khai trên MarineTraffic.
function readPublicSearch(action, value, blockMarkers) {
  const body = document.body?.innerText || "";
  const header = (document.title + "\n" + body.slice(0, 1500)).toLowerCase();
  if (blockMarkers.some(marker => header.includes(marker))) return {error: "blocked"};

  const visible = node => node.getClientRects().length > 0 && !node.closest('[aria-hidden="true"]');
  if (action === "type") {
    const input = document.getElementById("searchMT");
    if (!input || !visible(input)) {
      document.getElementById("searchMarineTraffic")?.click();
      return {};
    }
    input.focus();
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, value);
    input.dispatchEvent(new InputEvent("input", {bubbles: true, inputType: "insertText", data: value}));
    return {typed: true};
  }

  const results = new Map();
  const nodes = document.querySelectorAll('a[href*="shipid:"], [data-shipid], [data-ship-id]');
  for (const node of nodes) {
    if (!visible(node) || node.closest("#map_canvas")) continue;
    const sid = node.getAttribute("href")?.match(/\/shipid:(\d+)(?:\/|$)/i)?.[1] ||
      node.getAttribute("data-shipid") || node.getAttribute("data-ship-id");
    if (!sid || !/^\d+$/.test(sid) || results.has(sid)) continue;
    const row = node.closest('[role="option"],li,[role="row"],[role="listitem"]') || node.parentElement || node;
    const text = row.innerText.trim();
    const name = text.split("\n")[0].trim();
    const mmsi = text.match(/\bMMSI\s*:?\s*(\d{9})\b/i)?.[1] ||
      text.match(/\b(\d{9})\s*\(\s*MMSI\s*\)/i)?.[1] || null;
    if (!name || (/^\d{9}$/.test(value) ? mmsi !== value :
      !text.toLowerCase().includes(String(value).toLowerCase()))) continue;
    results.set(sid, {shipid: sid, name, mmsi});
  }
  return {candidates: [...results.values()].slice(0, 10)};
}

// lane (tùy chọn): làn tab của người gọi ("scheduled"/"priority"); bỏ trống giữ cách cũ.
async function searchPublicCandidates(query, lane) {
  async function read(tabId, action, value, deadline) {
    const [{result} = {}] = await withTimeout(chrome.scripting.executeScript({
      target: {tabId}, world: "MAIN", func: readPublicSearch, args: [action, value, BLOCK_MARKERS],
    }), Math.max(1, deadline - Date.now()), "search");
    if (result?.error === "blocked") {
      blockDetected = true;
      await closeOpenTabs();
    }
    return result || {};
  }

  const base = "https://www.marinetraffic.com/en/ais/home/";
  const tabId = await openMapTab(base, lane);
  let candidates = [];
  try {
    await waitTabLoaded(tabId);
    const deadline = Date.now() + SCRIPT_TIMEOUT_MS;
    let typed = false;
    while (Date.now() < deadline && !stopReason()) {
      const result = await read(tabId, typed ? "results" : "type", query, deadline);
      if (result.typed) typed = true;
      if (result.candidates?.length) {
        candidates = result.candidates;
        break;
      }
      await sleep(350);
    }
  } finally {
    await closeTab(tabId);
  }
  return candidates;
}

function normalizedVesselName(name) {
  return name.normalize("NFKC").trim().replace(/\s+/g, " ").toUpperCase();
}

// options.lane: làn tab của người gọi. options.deadline: hạn chung (ms) kiểm tra giữa các bước;
// mỗi bước (tìm kiếm, hồ sơ) vẫn có hạn cứng riêng và luôn đóng tab.
async function lookupByNameAndMmsi(name, mmsi, options = {}) {
  const {lane, deadline} = options || {};
  const expired = () => Number.isFinite(deadline) && Date.now() >= deadline;
  const halt = () => stopReason() || (expired() ? "het thoi gian tra shipid" : "");
  const expectedName = normalizedVesselName(name);
  const inspected = new Map();
  const matches = new Map();
  let incomplete = false;

  for (const byName of [true, false]) {
    if (halt()) return {error: halt()};
    const found = await searchPublicCandidates(byName ? name : mmsi, lane);
    const candidates = byName ? found.filter(candidate => normalizedVesselName(candidate.name) === expectedName) : found;
    for (const candidate of candidates) {
      if (halt()) return {error: halt()};
      if (!inspected.has(candidate.shipid) && inspected.size < 5) {
        let details = null;
        try { details = await fetchPublicDetails(candidate.shipid, false, true, false, lane); }
        catch (error) { console.warn(`Không đọc được hồ sơ tàu ${candidate.shipid}:`, String(error)); }
        inspected.set(candidate.shipid, details);
      }
      const details = inspected.get(candidate.shipid);
      if (!details?.mmsi || !details.name) incomplete = true;
      else if (details.mmsi === mmsi && normalizedVesselName(details.name) === expectedName)
        matches.set(candidate.shipid, {shipid: candidate.shipid, name: details.name, mmsi});
    }
    if (stopReason()) return {error: stopReason()};
    if (matches.size > 1) return {error: "Có nhiều hồ sơ khớp cả tên và MMSI."};
    if (matches.size === 1 && !incomplete) return {candidates: [...matches.values()]};
  }
  return {error: incomplete ? "Chưa đọc đủ hồ sơ để xác minh duy nhất theo tên và MMSI." :
    "Chưa tìm thấy hồ sơ công khai khớp cả tên và MMSI."};
}

async function lookupVessel(query, mmsi) {
  if (mmsi) return lookupByNameAndMmsi(query, mmsi);
  let candidates = await searchPublicCandidates(query);

  for (const candidate of candidates.slice(0, 5)) {
    if (stopReason()) break;
    const numericTitle = /^\d{9}\b/.test(candidate.name);
    if (candidate.mmsi && !numericTitle) continue;
    if (numericTitle) candidate.name = "";
    try {
      const details = await fetchPublicDetails(candidate.shipid, false, true);
      if (details?.mmsi) {
        candidate.mmsi = details.mmsi;
        if (details.name && !/^\d{9}\b/.test(details.name)) candidate.name = details.name;
      }
    } catch (error) {
      console.warn(`Không đọc được hồ sơ tàu ${candidate.shipid}:`, String(error));
    }
  }
  if (stopReason()) return {error: stopReason()};
  if (/^\d{9}$/.test(query)) candidates = candidates.filter(candidate => candidate.mmsi === query);
  return candidates.length ? {candidates} : {error: "Chưa xác minh được kết quả tìm kiếm công khai."};
}

function readPublicVesselDetails(shipid, blockMarkers) {
  const body = document.body?.innerText || "";
  const header = (document.title + "\n" + body.slice(0, 1500)).toLowerCase();
  if (blockMarkers.some(marker => header.includes(marker))) return {error: "blocked"};
  const path = location.pathname.match(/\/details\/ships\/shipid:(\d+)(?:\/|$)/i);
  if (path?.[1] !== String(shipid)) return {};
  const mmsi = body.match(/\bMMSI\s*:?\s*(\d{9})\b/i)?.[1] ||
    document.title.match(/\bMMSI\s*:?\s*(\d{9})\b/i)?.[1];
  if (!mmsi) return {};
  const cleanName = raw => {
    const text = String(raw || "").trim();
    if (!text || /^\d{9}\b/.test(text) || /^marinetraffic$/i.test(text)) return null;
    return text;
  };
  const h1Name = [...document.querySelectorAll("h1")].find(el => el.getClientRects().length)?.innerText;
  const name = cleanName(document.title.match(/^(.+?)\s*\((?:MMSI|IMO)\s*:?\s*\d+\)/i)?.[1]) ||
    cleanName(body.match(/^Name[\t ]*(?::[\t ]*|\r?\n)[\t ]*([^\r\n]+)/im)?.[1]) ||
    cleanName(h1Name) ||
    cleanName(document.title.match(/^(.+?)\s*[-–|]\s*(?:IMO|MMSI|Ship\b|MarineTraffic)/i)?.[1]) ||
    null;
  const row = [...document.querySelectorAll("tr")].find(tr =>
    tr.getClientRects().length && /^position received$/i.test(tr.cells[0]?.innerText.trim()));
  const ageLabel = row?.cells[1]?.innerText.trim() ||
    body.match(/\bposition received\s*:?\s*([^\n]+?\bago\b|just now)/i)?.[1] || null;
  const vesselType = body.match(/^Vessel type[\t ]*(?::[\t ]*|\r?\n)[\t ]*([^\r\n]+)/im)?.[1]?.trim() || null;
  return {mmsi, ageLabel, name, vesselType};
}

function parsePublicAge(label) {
  if (!label) return null;
  if (/\bjust now\b/i.test(label)) return 0;
  if (!/\bago\b/i.test(label)) return null;
  const parts = [...label.matchAll(/(\d+)\s*(days?|d|hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b/gi)];
  return parts.length ? parts.reduce((sum, [, value, unit]) =>
    sum + Number(value) * {d: 86400, h: 3600, m: 60, s: 1}[unit[0].toLowerCase()], 0) : null;
}

async function fetchPublicDetails(shipid, requireAge, requireName = false, requireType = false, lane) {
  let tabId;
  try {
    tabId = await openMapTab(`https://www.marinetraffic.com/en/ais/details/ships/shipid:${shipid}`, lane);
    await waitTabLoaded(tabId);
    const deadline = Date.now() + 8000;
    let identity = null;
    while (Date.now() < deadline && !stopReason()) {
      const [{result} = {}] = await withTimeout(chrome.scripting.executeScript({
        target: {tabId}, world: "MAIN", func: readPublicVesselDetails, args: [shipid, BLOCK_MARKERS],
      }), Math.max(1, deadline - Date.now()), "public vessel details");
      if (result?.error === "blocked") {
        blockDetected = true;
        await closeOpenTabs();
        return null;
      }
      if (result?.mmsi) {
        const age = parsePublicAge(result.ageLabel);
        const vesselType = requireType ? cleanVesselType(result.vesselType) : null;
        identity = {mmsi: result.mmsi, name: result.name, age, readAt: new Date().toISOString(), vesselType};
        if ((!requireName || result.name) && (age !== null || !requireAge) &&
            (!requireType || vesselType)) return identity;
      }
      await sleep(350);
    }
    return identity;
  } finally {
    if (tabId !== undefined) await closeTab(tabId);
  }
}
