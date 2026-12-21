// Đọc các trường công khai trong bảng tàu (shadow DOM mở) trên bản đồ MarineTraffic.
// - Chỉ nhận khi MMSI trong bảng khớp đúng tàu đang đọc.
// - Không bao giờ lấy giá trị của trường khóa ("Upgrade to unlock"): giá trị khóa luôn là null.
// - Không đọc dòng Lat/Long của bảng. Tọa độ chỉ lấy từ dấu tàu Leaflet (map-marker.js).
// Hàm thuần, chạy được trong service worker (importScripts) và trong Node (vm). Không ném lỗi.

const PANEL_TEXT_MAX = 3000;
const PANEL_MONTHS = {jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6,
  jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12};

// Nhãn mục trong bảng (phân biệt hoa thường để không trùng chữ trong giá trị,
// ví dụ trạng thái "Constrained by her draught"). Giá trị của một nhãn là đoạn chữ
// từ sau nhãn đến nhãn kế tiếp, nên chịu được cả bố cục mỗi dòng một trường,
// nhãn và giá trị tách dòng, hay tất cả trên một dòng.
const PANEL_LABELS = [
  ["latest", /Latest AIS information/g],
  ["ais", /\bAIS\s+(Roaming|Terrestrial|Satellite|roaming|terrestrial|satellite)\b/g],
  ["nav", /\bNavigational\s+status\b/g],
  ["load", /\bLoad\s+status\b/g],
  ["draught", /\bDraught\b/g],
  ["speed", /\bSpeed\b/g],
  ["wind", /\bWind\b/g],
  ["headingCourse", /\bHeading\s*[|\/]?\s*Course\b/g],
  ["courseHeading", /\bCourse\s*[|\/]?\s*Heading\b/g],
  ["heading", /\bHeading\b/g],
  ["course", /\bCourse\b/g],
  ["latlon", /\bLat\s*\/\s*Long?\b/g],
  ["localTime", /\bVessel\s+LT\b/g],
  ["voyage", /\bCurrent\s+voyage\b/g],
  ["atd", /\bATD\b/g],
  ["ata", /\bATA\b/g],
  ["repEta", /\bRep(?:\.|orted)?\s*ETA\b/g],
  ["calcEta", /\bCalc(?:\.|ulated)?\s*ETA\b/g],
  ["eta", /\bETA\b/g],
  ["pastTrack", /\bPast\s+Track\b/g],
  ["routeForecast", /\bRoute\s+Forecast\b/g],
  ["upgradeBlock", /\bAVAILABLE\s+WITH\s+UPGRADE\b/gi],
];
// Khối định danh ở đầu bảng: "IMO 9312597 · MMSI 413153000 · Call Sign BPBY".
const PANEL_ID_RE = /\bIMO\s*:?\s*(?:\d{1,7}\b|[-–—](?!\S))|\bMMSI\s*:?\s*\d{9}\b|\bCall\s+[Ss]ign\b\s*:?\s*(?:[A-Z0-9]{3,10}(?![A-Za-z0-9])|[-–—](?!\S))?/g;

function emptyPanelFields() {
  return {speed_kn: null, course_deg: null, heading_deg: null, nav_status: null,
    draught_m: null, origin_port: null, atd: null, destination_port: null, eta: null,
    imo: null, callsign: null, flag: null, origin_locode: null, destination_locode: null,
    ais_source: null};
}

// Gộp khoảng trắng trong từng dòng, bỏ dòng trống, cắt tối đa 3000 ký tự.
// Chữ bảng chỉ dùng nội bộ để tách trường; từ v2.6.1 không đưa vào bản ghi.
function normalizePanelText(text) {
  if (typeof text !== "string") return "";
  return text.split(/\r?\n/).map(line => line.replace(/\s+/g, " ").trim())
    .filter(Boolean).join("\n").slice(0, PANEL_TEXT_MAX);
}

function panelLocked(value) {
  return /\b(?:upgrade|unlock)/i.test(value);
}

// Giá trị công khai đã gộp khoảng trắng; "-", rỗng hoặc trường khóa => null.
function panelValue(raw) {
  if (typeof raw !== "string") return null;
  const value = raw.replace(/\s+/g, " ").replace(/^[\s:·•|]+|[\s:·•|]+$/g, "").trim();
  if (!value || /^[-–—]+$/.test(value) || panelLocked(value)) return null;
  return value;
}

function panelNumber(raw, unitRe, max) {
  const value = panelValue(raw);
  if (!value) return null;
  const m = value.match(new RegExp("^(\\d{1,3}(?:[.,]\\d+)?)\\s*(?:" + unitRe + ")?$", "i"));
  if (!m) return null;
  const n = Number(m[1].replace(",", "."));
  return Number.isFinite(n) && n >= 0 && n <= max ? n : null;
}

function panelAngle(raw, integerOnly) {
  const n = panelNumber(raw, "°|deg", 359.99);
  if (n === null || (integerOnly && !Number.isInteger(n))) return null;
  return n;
}

function validImo(imo) {
  if (!/^\d{7}$/.test(imo || "") || /^0/.test(imo)) return false;
  const d = [...imo].map(Number);
  const sum = d.slice(0, 6).reduce((s, x, i) => s + x * (7 - i), 0);
  return sum % 10 === d[6];
}

// "13 Dec '26 05:54 (UTC-8)" => "2026-12-13T05:54:00-08:00". Không có múi giờ => null.
function parsePanelDate(raw) {
  const value = panelValue(raw);
  if (!value) return null;
  const m = value.match(/\b(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?\s+['’‘]?(\d{4}|\d{2})\b,?\s*(\d{1,2}):(\d{2})\s*\(\s*(?:UTC|GMT)\s*(?:([+\-−–])\s*(\d{1,2})(?::?(\d{2}))?)?\s*\)/);
  if (!m) return null;
  const month = PANEL_MONTHS[m[2].toLowerCase()];
  const day = Number(m[1]), hour = Number(m[4]), minute = Number(m[5]);
  const year = m[3].length === 2 ? 2000 + Number(m[3]) : Number(m[3]);
  const offH = m[7] ? Number(m[7]) : 0, offM = m[8] ? Number(m[8]) : 0;
  if (!month || hour > 23 || minute > 59 || offH > 14 || offM > 59) return null;
  const check = new Date(Date.UTC(year, month - 1, day));
  if (check.getUTCMonth() !== month - 1 || check.getUTCDate() !== day) return null;
  const pad = n => String(n).padStart(2, "0");
  const sign = (offH || offM) && m[6] && m[6] !== "+" ? "-" : "+";
  return `${year}-${pad(month)}-${pad(day)}T${pad(hour)}:${pad(minute)}:00${sign}${pad(offH)}:${pad(offM)}`;
}

function panelPortName(raw) {
  const value = panelValue(String(raw || "").replace(/^[\s\-–—→>·•|]+|[\s\-–—→>·•|]+$/g, ""));
  if (!value || value.length > 60) return null;
  return /^\p{L}[\p{L}\p{M}0-9 .'’()\/,&-]*$/u.test(value) ? value : null;
}

// Đoạn "Current voyage": "Seattle US SEA" (cảng đi, rồi UN/LOCODE) và
// "CN TXG Tianjin" (LOCODE, rồi cảng đến). Bố cục khác mẫu => null, không đoán.
function parsePanelVoyage(raw) {
  const out = {origin_port: null, origin_locode: null, destination_port: null, destination_locode: null};
  const text = typeof raw === "string" ? raw.replace(/\s+/g, " ").trim() : "";
  if (!text || panelLocked(text)) return out;
  const locs = [...text.matchAll(/(?<![A-Za-z0-9])([A-Z]{2}) ([A-Z0-9]{3})(?![A-Za-z0-9])/g)];
  if (locs.length === 2) {
    const [a, b] = locs;
    const between = text.slice(a.index + a[0].length, b.index);
    if (/[\p{L}\d]/u.test(between)) return out;
    out.origin_locode = a[0];
    out.destination_locode = b[0];
    out.origin_port = panelPortName(text.slice(0, a.index));
    out.destination_port = panelPortName(text.slice(b.index + b[0].length));
  } else if (locs.length === 1) {
    const [a] = locs;
    const before = panelPortName(text.slice(0, a.index));
    const after = panelPortName(text.slice(a.index + a[0].length));
    if (before && !after) { out.origin_port = before; out.origin_locode = a[0]; }
    else if (after && !before) { out.destination_port = after; out.destination_locode = a[0]; }
  }
  return out;
}

// Một cảng đến: "Van Phong VN VPH" hoặc "CN TXG Tianjin". "Unknown" hay bố cục lạ => null.
function parsePanelDestination(raw) {
  const out = {destination_port: null, destination_locode: null};
  const text = typeof raw === "string" ? raw.replace(/\s+/g, " ").trim() : "";
  if (!text || panelLocked(text) || /^unknown$/i.test(text)) return out;
  const locs = [...text.matchAll(/(?<![A-Za-z0-9])([A-Z]{2}) ([A-Z0-9]{3})(?![A-Za-z0-9])/g)];
  if (locs.length !== 1) return out;
  const [a] = locs;
  const before = panelPortName(text.slice(0, a.index));
  const after = panelPortName(text.slice(a.index + a[0].length));
  const name = before && !after ? before : after && !before ? after : null;
  if (name && !/^unknown$/i.test(name)) {
    out.destination_port = name;
    out.destination_locode = a[0];
  }
  return out;
}

function panelSections(text) {
  const hits = [];
  for (const [key, re] of PANEL_LABELS) {
    for (const m of text.matchAll(re)) hits.push({key, m, start: m.index, end: m.index + m[0].length});
  }
  // Nhãn dài thắng nhãn ngắn trùng chỗ (ví dụ "Rep. ETA" và "ETA").
  hits.sort((a, b) => a.start - b.start || b.end - a.end);
  const kept = [];
  let lastEnd = -1;
  for (const hit of hits) if (hit.start >= lastEnd) { kept.push(hit); lastEnd = hit.end; }
  const sections = {};
  kept.forEach((hit, i) => {
    if (sections[hit.key]) return;
    sections[hit.key] = {m: hit.m, value: text.slice(hit.end, kept[i + 1]?.start ?? text.length)};
  });
  return {sections, first: kept[0]?.start ?? text.length};
}

function readPanel(panelText, mmsi) {
  const text = normalizePanelText(panelText);
  if (!text || !mmsi) return null;
  const panelMmsi = text.match(/\bMMSI\s*:?\s*(\d{9})\b/)?.[1];
  if (panelMmsi !== String(mmsi)) return null;

  const fields = emptyPanelFields();

  const ids = [...text.matchAll(PANEL_ID_RE)];
  const idEnd = ids.length ? Math.max(...ids.map(m => m.index + m[0].length)) : 0;
  const header = text.slice(0, idEnd);
  const imo = header.match(/\bIMO\s*:?\s*(\d{7})\b/)?.[1];
  if (validImo(imo)) fields.imo = imo;
  fields.callsign = header.match(/\bCall\s+[Ss]ign\b\s*:?\s*([A-Z0-9]{3,10})(?![A-Za-z0-9])/)?.[1] || null;

  // Phần sau khối định danh. Chỉ tìm nhãn ở đây để tên tàu (ví dụ "ETA STAR") không bị nhầm.
  const body = text.slice(idEnd);
  const {sections: s, first} = panelSections(body);
  const flag = panelValue(body.slice(0, first).split("\n").map(line => line.trim()).find(Boolean) || "");
  if (flag && flag.length <= 50 && /^\p{Lu}[\p{L}\p{M} .'’()&,-]*$/u.test(flag)) fields.flag = flag;

  if (s.ais) {
    const source = s.ais.m[1].toLowerCase();
    fields.ais_source = source[0].toUpperCase() + source.slice(1);
  }
  const ageLabel = s.ais?.value.replace(/\s+/g, " ").match(/^\s*(.*?\bago\b|just now)/i)?.[1] || null;

  const nav = panelValue(s.nav?.value);
  if (nav && nav.length <= 60 && /^[A-Za-z][A-Za-z0-9 ,.()'\/-]*$/.test(nav)) fields.nav_status = nav;
  fields.draught_m = panelNumber(s.draught?.value, "m|meters?|metres?", 30);
  if (fields.draught_m === 0) fields.draught_m = null;
  fields.speed_kn = panelNumber(s.speed?.value, "kn|kts?|knots?", 102.2);

  if (s.headingCourse || s.courseHeading) {
    // "268 ° | 268 °", "268° / 268°", "- | 268 °" hoặc "268 ° 268 °". Không đủ hai phần => null.
    const raw = panelValue((s.headingCourse || s.courseHeading).value);
    const pair = raw?.match(/^(-|\d{1,3}(?:[.,]\d+)?(?:\s*°)?)(?:\s*[|\/]\s*|\s+)(-|\d{1,3}(?:[.,]\d+)?(?:\s*°)?)$/);
    if (pair) {
      const [h, c] = s.headingCourse ? [pair[1], pair[2]] : [pair[2], pair[1]];
      fields.heading_deg = panelAngle(h, true);
      fields.course_deg = panelAngle(c, false);
    }
  } else {
    fields.heading_deg = panelAngle(s.heading?.value, true);
    fields.course_deg = panelAngle(s.course?.value, false);
  }

  if (s.voyage) Object.assign(fields, parsePanelVoyage(s.voyage.value));
  fields.atd = parsePanelDate(s.atd?.value);
  fields.eta = parsePanelDate(s.repEta?.value);
  // Trang thật (đo 21/12/2026): "ATD <ngày> <cảng đến> <LOCODE>": cảng đến nằm sau
  // ngày ATD, trước "Rep. ETA". Chữ "Unknown" nghĩa là tàu không khai cảng đến.
  if (!fields.destination_port && s.atd) {
    const rest = s.atd.value.replace(/\s+/g, " ")
      .replace(/^\s*(?:[-–—]|.*?\(\s*(?:UTC|GMT)[^)]*\))/, "");
    Object.assign(fields, parsePanelDestination(rest));
  }
  return {fields, ageLabel};
}

// Trả về đủ các khóa (null khi thiếu, khóa, hoặc MMSI không khớp).
function parsePanelFields(panelText, mmsi) {
  try {
    return readPanel(panelText, mmsi)?.fields || emptyPanelFields();
  } catch (error) {
    return emptyPanelFields();
  }
}

// Bảng có MMSI khớp đúng tàu đang đọc (dùng để chọn bảng gần nhất khi chờ bảng hiện đủ).
function panelMatchesMmsi(panelText, mmsi) {
  try {
    return readPanel(panelText, mmsi) !== null;
  } catch (error) {
    return false;
  }
}

// Nhãn tuổi AIS trong bảng ("2h 31mins ago", "just now") của đúng tàu, hoặc null.
function panelAgeLabel(panelText, mmsi) {
  try {
    return readPanel(panelText, mmsi)?.ageLabel || null;
  } catch (error) {
    return null;
  }
}
