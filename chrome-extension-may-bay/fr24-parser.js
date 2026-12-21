// Parser panel Flightradar24 (dữ liệu công khai, không trường trả phí).
// Dùng được cả trong service worker (importScripts) lẫn Node để test.
(function (root) {
  "use strict";
  function num(s) {
    if (s == null) return null;
    const v = Number(String(s).replace(/,/g, "").trim());
    return Number.isFinite(v) ? v : null;
  }
  function afterLabel(text, labels, valueRe) {
    for (const label of labels) {
      const re = new RegExp(label + "[^0-9A-Za-z+\\-]{0,30}(" + valueRe + ")", "i");
      const m = text.match(re);
      if (m) return m[1];
    }
    return null;
  }
  const CALLSIGN_EXCLUDED_PREFIX = new Set([
    "JAN", "FEB", "MAR", "APR", "MAY", "JUN",
    "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
    "UTC", "GMT", "ETA", "STA", "STD", "ATD", "EST",
  ]);
  function extractCallsign(text) {
    const labeled = afterLabel(text, ["CALLSIGN"], "[A-Z]{3}\\d{1,4}[A-Z]?");
    if (labeled) {
      const up = labeled.toUpperCase();
      if (!CALLSIGN_EXCLUDED_PREFIX.has(up.slice(0, 3))) return up;
    }
    const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    const findInChunk = (chunk) => {
      const re = /\b([A-Z]{3})(\d{1,4}[A-Z]?)\b/g;
      let m;
      while ((m = re.exec(chunk)) !== null) {
        if (!CALLSIGN_EXCLUDED_PREFIX.has(m[1])) return (m[1] + m[2]).toUpperCase();
      }
      return null;
    };
    return findInChunk(lines.slice(0, 12).join("\n")) || findInChunk(text);
  }
  function extractRegistration(text) {
    const labeled = afterLabel(text, ["REGISTRATION"], "(?:[A-Z]{1,2}|[0-9][A-Z])-[A-Z0-9]{3,5}|N[1-9]\\d{0,4}[A-Z]{0,2}|(?:JA|HL)\\d{3,4}[A-Z]?");
    if (labeled) {
      const up = labeled.toUpperCase();
      if (!up.startsWith("N") || (up.length >= 4 && up.length <= 6)) return up;
    }
    const hyph = text.match(/\b((?:[A-Z]{1,2}|[0-9][A-Z])-[A-Z0-9]{3,5})\b/);
    if (hyph) return hyph[1].toUpperCase();
    const usRe = /\b(N[1-9]\d{0,4}[A-Z]{0,2})\b/g;
    let m;
    while ((m = usRe.exec(text)) !== null) {
      const cand = m[1];
      if (cand.length >= 4 && cand.length <= 6 && /\d/.test(cand.slice(1))) {
        return cand.toUpperCase();
      }
    }
    return null;
  }
  function parsePanel(text) {
    const t = String(text || "").replace(/\u00a0/g, " ");
    const lat = num(afterLabel(t, ["LATITUDE"], "-?\\d{1,3}\\.\\d+"));
    const lon = num(afterLabel(t, ["LONGITUDE"], "-?\\d{1,3}\\.\\d+"));
    const speed = num(afterLabel(t, ["GROUND SPEED"], "-?[\\d,]+(?:\\.\\d+)?"));
    const alt = num(afterLabel(t, ["BAROMETRIC ALTITUDE", "(?<!GPS\\s+)\\bALTITUDE"], "-?[\\d,]+"));
    const track = num(afterLabel(t, ["TRACK"], "-?\\d+(?:\\.\\d+)?"));
    // Registration dạng VN-A633, N123AB...; ICAO hex 6 ký tự cạnh nhãn ICAO/Mode S.
    const registration = extractRegistration(t);
    let icao = null;
    const icaoM = t.match(/(?:ICAO(?:\s*24-bit)?|Mode\s*S)[^0-9A-Fa-f]{0,20}([0-9A-Fa-f]{6})\b/i);
    if (icaoM) icao = icaoM[1].toUpperCase();
    const callsign = extractCallsign(t);
    return {
      lat: lat != null && Math.abs(lat) <= 90 ? lat : null,
      lon: lon != null && Math.abs(lon) <= 180 ? lon : null,
      ground_speed_kt: speed,
      altitude_ft: alt,
      track_deg: track != null ? ((track % 360) + 360) % 360 : null,
      registration, icao_hex: icao, callsign,
    };
  }
  function normId(v) { return v ? String(v).trim().toUpperCase().replace(/[\s-]/g, "") : null; }
  // Khớp định danh: không trường nào mâu thuẫn và ít nhất một trường khớp.
  function identityMatches(expected, parsed) {
    const pairs = [
      [expected.registration, parsed.registration],
      [expected.icao_hex, parsed.icao_hex],
      [expected.callsign, parsed.callsign],
    ];
    let matched = false;
    for (const [exp, got] of pairs) {
      if (exp && got) {
        if (normId(exp) !== normId(got)) return false;
        matched = true;
      }
    }
    return matched;
  }
  const HISTORY_CALLSIGN_EXCLUDED = new Set([
    ...CALLSIGN_EXCLUDED_PREFIX,
    "AM", "PM", "FL", "KT", "FT", "NM", "KM", "NO",
  ]);
  const NON_AIRPORT_IATA = new Set([
    "UTC", "GMT", "STD", "STA", "ATD", "ATA", "ETA", "ETD",
    "TBA", "TBD", "PRO", "VIP",
    "EST", "PDT", "PST", "EDT", "CDT", "MDT", "CET", "BST",
    "JAN", "FEB", "MAR", "APR", "MAY", "JUN",
    "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
  ]);
  const EXCLUDED_7LETTER_WORDS = new Set([
    "AIRLINE", "AIRPORT", "HISTORY", "FLIGHTS", "LANDING", "ARRIVAL",
    "UNKNOWN", "TRACKED", "MINUTES", "SECONDS", "VIETJET", "VIETNAM",
    "PACIFIC", "AIRWAYS", "CHARTER", "PRIVATE", "CARRIER", "GENERAL",
  ]);
  const ROW_BOUNDARY_RE = /\b(?:LANDED|LIVE|ESTIMATED|DIVERTED|SCHEDULED|CANCELED|CANCELLED)\b/i;
  const TABLE_HEADER_RE = /^(?:STATUS|FLIGHT HISTORY)$/i;
  function extractIataCodes(chunk) {
    const out = [];
    const re = /\(([A-Z]{3})\)|\b([A-Z]{3})[\s/|·\-]+([A-Z]{4})\b|\b([A-Z]{3})([A-Z]{4})\b/g;
    let m;
    while ((m = re.exec(chunk)) !== null) {
      if (m[4] && EXCLUDED_7LETTER_WORDS.has(m[4] + m[5])) continue;
      const code = m[1] || m[2] || m[4];
      if (code && !NON_AIRPORT_IATA.has(code)) out.push(code);
    }
    return out;
  }
  function extractHistoryCallsign(chunk) {
    const re = /(?<![A-Z0-9-])([A-Z]{2,3})(\d{1,4}[A-Z]?)(?![A-Z0-9-])/g;
    let m;
    while ((m = re.exec(chunk)) !== null) {
      if (!HISTORY_CALLSIGN_EXCLUDED.has(m[1])) return m[1] + m[2];
    }
    return null;
  }
  function extractLandedAt(line, nextLine) {
    const m = line.match(/\bLANDED\b[\s:\-\u2013\u2014]*([^\r\n\t|]{1,40})/i);
    if (m) {
      const cleaned = m[1].replace(/\s+/g, " ").trim().slice(0, 40);
      if (cleaned) return cleaned;
    }
    if (nextLine && /^(?:[A-Za-z]{3}\s+\d{1,2}\s+)?\d{1,2}:\d{2}(?:\s*(?:AM|PM|UTC))?$|^\d{1,2}\s+[A-Za-z]{3}(?:\s+\d{1,2}:\d{2})?$/i.test(nextLine)) {
      return nextLine.replace(/\s+/g, " ").trim().slice(0, 40);
    }
    return null;
  }
  function buildHistoryRow(lines, idx) {
    const line = lines[idx];
    const inlineCodes = extractIataCodes(line);
    if (inlineCodes.length > 0) {
      return {chunk: line, codes: inlineCodes, callsign: extractHistoryCallsign(line)};
    }
    let start = idx;
    for (let j = idx - 1; j >= Math.max(0, idx - 24); j--) {
      if (ROW_BOUNDARY_RE.test(lines[j]) || TABLE_HEADER_RE.test(lines[j])) break;
      start = j;
    }
    const chunk = lines.slice(start, idx + 1).join(" ");
    return {chunk, codes: extractIataCodes(chunk), callsign: extractHistoryCallsign(chunk)};
  }
  function parseAircraftHistory(text) {
    const t = String(text || "").replace(/\u00a0/g, " ");
    const lines = t.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    let liveMatch = null;
    let landedMatch = null;
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      if (/\bSCHEDULED\b/i.test(line) && !/\b(?:LIVE|LANDED)\b/i.test(line)) {
        continue;
      }
      if (!liveMatch && /\b(?:LIVE|ESTIMATED)\b/i.test(line) && !/\b(?:LANDED|SCHEDULED)\b/i.test(line)) {
        const row = buildHistoryRow(lines, i);
        if (row.codes.length > 0 || row.callsign) {
          liveMatch = {
            flight_status: "live",
            callsign: row.callsign,
            origin: row.codes[0] || null,
            destination: row.codes[1] || null,
            landed_at: null,
          };
        }
      }
      if (/\bLANDED\b/i.test(line)) {
        const row = buildHistoryRow(lines, i);
        const candidate = {
          flight_status: "landed",
          callsign: row.callsign,
          origin: row.codes[0] || null,
          destination: row.codes[1] || null,
          landed_at: extractLandedAt(line, lines[i + 1] || ""),
        };
        if (!landedMatch || (!landedMatch.origin && !landedMatch.callsign && (candidate.origin || candidate.callsign))) {
          landedMatch = candidate;
        }
      }
      if (liveMatch) break;
    }
    if (liveMatch) return liveMatch;
    if (landedMatch) return landedMatch;
    return {
      flight_status: "unknown",
      callsign: null,
      origin: null,
      destination: null,
      landed_at: null,
    };
  }
  const ICAO_TO_IATA = {
    HVN: "VN", VJC: "VJ", BAV: "QH", VAG: "VU", PIC: "BL", SPQ: "9G",
    CPA: "CX", CAL: "CI", EVA: "BR", KAL: "KE", AAR: "OZ", ANA: "NH",
    JAL: "JL", SIA: "SQ", THA: "TG", MAS: "MH", PAL: "PR", CEB: "5J",
    GIA: "GA", QFA: "QF",
  };
  function normCallsign(cs) {
    if (!cs) return "";
    const clean = String(cs).toUpperCase().replace(/[^A-Z0-9]/g, "");
    if (!clean) return "";
    const m = clean.match(/^([A-Z]{3})(\d.*)$/);
    if (m && ICAO_TO_IATA[m[1]]) return ICAO_TO_IATA[m[1]] + m[2];
    return clean;
  }
  function flightsConflict(activeCallsign, historyCallsign) {
    const a = normCallsign(activeCallsign);
    const h = normCallsign(historyCallsign);
    if (!a || !h) return false;
    if (a === h) return false;
    const numA = a.match(/(\d+[A-Z]?)$/);
    const numH = h.match(/(\d+[A-Z]?)$/);
    if (numA && numH && numA[1] !== numH[1]) return true;
    return false;
  }
  const api = {parsePanel, identityMatches, parseAircraftHistory, flightsConflict};
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.FR24Parser = api;
})(typeof self !== "undefined" ? self : globalThis);
