"use strict";

const $ = id => document.getElementById(id);

const FRESHNESS_COLORS = {
  fresh: "#43dfaa",
  aging: "#f9c55c",
  stale: "#ff8480",
  unknown: "#a1b2c8",
};

const SOURCE_MISSING_PATTERNS = [
  "chua co shipid",
  "khong tim thay",
  "no records found",
  "out-of-range",
  "out of range",
  "khong co dau tau tren ban do",
  "khong co dau tau duy nhat",
  "co nhieu dau tau trung shipid",
  "dau tau bi an",
  "dau tau ngoai vung ban do",
  "sai mmsi",
  "sai shipid",
  "toa do khong hop le",
];

const ESRI_STYLE = {
  version: 8,
  glyphs: "mapbox://fonts/mapbox/{fontstack}/{range}.pbf",
  sources: {
    esri: {
      type: "raster",
      tiles: [
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      ],
      tileSize: 256,
      attribution: "Tiles © Esri — Esri, Maxar, Earthstar Geographics",
      maxzoom: 19,
    },
  },
  layers: [
    {
      id: "esri-imagery",
      type: "raster",
      source: "esri",
    },
  ],
};

function buildMapboxRasterStyle(styleId, token) {
  return {
    version: 8,
    glyphs: "mapbox://fonts/mapbox/{fontstack}/{range}.pbf",
    sources: {
      basemap: {
        type: "raster",
        tiles: [
          "https://api.mapbox.com/styles/v1/mapbox/" +
            styleId +
            "/tiles/512/{z}/{x}/{y}@2x?access_token=" +
            encodeURIComponent(token),
        ],
        tileSize: 512,
        maxzoom: 19,
        attribution: "© Mapbox © OpenStreetMap",
      },
    },
    layers: [
      {
        id: "basemap-layer",
        type: "raster",
        source: "basemap",
      },
    ],
  };
}

function buildStyles(token) {
  return {
    satellite: buildMapboxRasterStyle("satellite-v9", token),
    "satellite-streets": buildMapboxRasterStyle("satellite-streets-v12", token),
    dark: buildMapboxRasterStyle("dark-v11", token),
    light: buildMapboxRasterStyle("light-v11", token),
    esri: ESRI_STYLE,
  };
}

let STYLES = {
  esri: ESRI_STYLE,
};

const VUNG_TAU_CENTER = [107.06, 10.39];
const REFRESH_INTERVAL_MS = 15000;
const AGE_TICK_MS = 1000;

const clockFormat = new Intl.DateTimeFormat("vi-VN", {hour: "2-digit", minute: "2-digit"});
const dateTimeFormat = new Intl.DateTimeFormat("vi-VN", {dateStyle: "short", timeStyle: "short"});

const state = {
  vessels: [],
  origin: "",
  filter: "all",
  selected: null,
  style: "satellite",
  initialFitDone: false,
  refreshing: false,
  lastBucketMap: new Map(),
};

let map = null;
let hoverPopup = null;
let refreshTimer = null;
let ageTickTimer = null;

function node(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined && text !== null) el.textContent = String(text);
  return el;
}

function signalAge(epoch, now = Date.now()) {
  return Number.isFinite(epoch) ? Math.max(0, Math.floor((now - epoch) / 60000)) : null;
}

function ageLabel(minutes) {
  if (minutes === null) return "Chưa rõ thời điểm AIS";
  if (minutes < 60) return `AIS · khoảng ${minutes} phút trước`;
  const hours = Math.floor(minutes / 60);
  return `AIS · khoảng ${hours} giờ ${minutes % 60} phút trước`;
}

function ageBand(minutes) {
  return minutes === null ? "unknown" : minutes < 60 ? "fresh" : minutes < 360 ? "aging" : "stale";
}

function hasAttemptFailure(vessel) {
  return vessel?.last_fetch_failed === true || (Boolean(vessel?.latest_attempt_status) && vessel.latest_attempt_status !== "ok");
}

function normalizeAttemptError(errorText) {
  return String(errorText || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[đĐ]/g, "d")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

function isSourceMissingError(errorText) {
  const normalized = normalizeAttemptError(errorText);
  if (!normalized) return false;
  return SOURCE_MISSING_PATTERNS.some(pattern => normalized.includes(pattern));
}

function isFetchFailed(vessel) {
  return hasAttemptFailure(vessel) && !isSourceMissingError(vessel?.latest_attempt_error);
}

function isSourceMissing(vessel) {
  return hasAttemptFailure(vessel) && isSourceMissingError(vessel?.latest_attempt_error);
}

function vesselBucket(vessel, now = Date.now()) {
  if (isFetchFailed(vessel)) return "failed";
  if (isSourceMissing(vessel)) return "unknown";
  return ageBand(signalAge(vessel?.ais_position_epoch_ms, now));
}

function formatAttemptReason(errorText) {
  const normalized = normalizeAttemptError(errorText);
  if (normalized.includes("chua co shipid")) return "Chưa có shipid / chưa thấy hồ sơ trên MarineTraffic";
  if (normalized.includes("khong tim thay") || normalized.includes("no records found")) return "Không tìm thấy tàu trên MarineTraffic";
  if (normalized.includes("khong co dau tau tren ban do") || normalized.includes("khong co dau tau duy nhat")) return "Không thấy dấu tàu trên bản đồ MarineTraffic";
  if (normalized.includes("co nhieu dau tau trung shipid")) return "Có nhiều dấu tàu trùng shipid trên bản đồ";
  if (normalized.includes("dau tau bi an")) return "Dấu tàu đang bị ẩn trên bản đồ";
  if (normalized.includes("dau tau ngoai vung ban do")) return "Dấu tàu ngoài vùng hiển thị bản đồ";
  if (normalized.includes("sai mmsi")) return "Sai MMSI đối chiếu trên MarineTraffic";
  if (normalized.includes("sai shipid")) return "Sai shipid trên bản đồ MarineTraffic";
  if (normalized.includes("toa do khong hop le")) return "Tọa độ đọc được không hợp lệ";
  if (normalized.includes("out-of-range") || normalized.includes("out of range")) return "Tàu ngoài vùng phủ AIS (Out-of-Range)";
  return String(errorText || "").trim() || "Không rõ lý do";
}

function hasValidCoords(vessel) {
  return Number.isFinite(vessel?.lat) && Number.isFinite(vessel?.lon);
}

function vesselName(vessel) {
  return vessel?.name || vessel?.mmsi || "Tàu";
}

function formatDateTime(iso) {
  if (!iso) return null;
  const ms = Date.parse(iso);
  return Number.isFinite(ms) ? dateTimeFormat.format(new Date(ms)) : null;
}

function ageNode(vessel) {
  const el = node("span", "age", ageLabel(signalAge(vessel?.ais_position_epoch_ms)));
  if (Number.isFinite(vessel?.ais_position_epoch_ms)) {
    el.dataset.aisEpoch = String(vessel.ais_position_epoch_ms);
  }
  return el;
}

function bucketColors(bucket) {
  if (bucket === "failed") {
    return {color: "#ff3b3b", stroke: "#ffd0d0"};
  }
  if (bucket === "unknown") {
    return {color: "#9aaab9", stroke: "#d8e4ec"};
  }
  return {color: FRESHNESS_COLORS[bucket] || FRESHNESS_COLORS.unknown, stroke: "#ffffff"};
}

function showMapError(title, detail) {
  const box = $("map-error");
  if (!box) return;
  const wrap = node("div", "");
  const heading = node("strong", "", title);
  heading.style.display = "block";
  heading.style.marginBottom = "6px";
  heading.style.fontSize = "15px";
  wrap.append(heading);
  if (detail) {
    const desc = node("div", "", detail);
    desc.style.color = "var(--muted)";
    desc.style.fontSize = "13px";
    desc.style.maxWidth = "460px";
    wrap.append(desc);
  }
  box.replaceChildren(wrap);
}

function clearMapError() {
  const box = $("map-error");
  if (box) box.replaceChildren();
}

async function fetchJson(path) {
  const opts = {cache: "no-store"};
  if (typeof AbortSignal !== "undefined" && typeof AbortSignal.timeout === "function") {
    opts.signal = AbortSignal.timeout(8000);
  }
  const response = await fetch(path, opts);
  const body = await response.json();
  if (!response.ok) {
    throw new Error(body?.error || `HTTP ${response.status}`);
  }
  return body;
}

function matchesSearch(vessel) {
  const input = $("search");
  const query = input ? input.value.trim().toLowerCase() : "";
  if (!query) return true;
  const name = vesselName(vessel).toLowerCase();
  const mmsi = String(vessel?.mmsi || "").toLowerCase();
  return name.includes(query) || mmsi.includes(query);
}

function matchesFilter(vessel, now = Date.now()) {
  return state.filter === "all" ? true : vesselBucket(vessel, now) === state.filter;
}

function filteredVessels(now = Date.now()) {
  return state.vessels.filter(v => matchesSearch(v) && matchesFilter(v, now));
}

function updateHeaderCounts() {
  const countEl = $("vessel-count");
  if (!countEl) return;
  const total = state.vessels.length;
  const mapped = state.vessels.filter(hasValidCoords).length;
  countEl.textContent = `${total} tàu (${mapped} có tọa độ)`;
}

function updateFilterCounts(now = Date.now()) {
  const base = state.vessels.filter(matchesSearch);
  const counts = {all: base.length, fresh: 0, aging: 0, stale: 0, unknown: 0, failed: 0};
  for (const vessel of base) {
    const bucket = vesselBucket(vessel, now);
    if (Object.prototype.hasOwnProperty.call(counts, bucket)) {
      counts[bucket] += 1;
    }
  }
  const bar = $("filter-bar");
  if (!bar) return;
  for (const btn of bar.querySelectorAll("[data-filter]")) {
    const countEl = btn.querySelector(".count");
    if (countEl) {
      countEl.textContent = String(counts[btn.dataset.filter] ?? 0);
    }
  }
}

function buildGeoJson(now = Date.now()) {
  const features = [];
  const nextBucketMap = new Map();
  for (const vessel of state.vessels) {
    const bucket = vesselBucket(vessel, now);
    nextBucketMap.set(vessel.mmsi, bucket);
    if (!hasValidCoords(vessel)) continue;
    const isSelected = vessel.mmsi === state.selected;
    if (!isSelected && (!matchesSearch(vessel) || !matchesFilter(vessel, now))) continue;
    const {color, stroke} = bucketColors(bucket);
    features.push({
      type: "Feature",
      geometry: {
        type: "Point",
        coordinates: [vessel.lon, vessel.lat],
      },
      properties: {
        mmsi: String(vessel.mmsi || ""),
        name: vesselName(vessel),
        bucket,
        color,
        stroke,
        radius: isSelected ? 9 : 6,
        selected: isSelected,
        ageText: ageLabel(signalAge(vessel.ais_position_epoch_ms, now)),
      },
    });
  }
  state.lastBucketMap = nextBucketMap;
  return {
    type: "FeatureCollection",
    features,
  };
}

function ensureLayers() {
  if (!map) return;

  try {
    if (!map.getSource("vessels")) {
      map.addSource("vessels", {
        type: "geojson",
        data: buildGeoJson(),
      });
    }
  } catch (_) {
    return;
  }

  if (!map.getLayer("vessel-selection-ring")) {
    try {
      map.addLayer({
        id: "vessel-selection-ring",
        type: "circle",
        source: "vessels",
        filter: ["==", ["get", "selected"], true],
        paint: {
          "circle-radius": 18,
          "circle-color": "#69dded",
          "circle-opacity": 0.16,
          "circle-stroke-color": "#69dded",
          "circle-stroke-width": 2.5,
          "circle-stroke-opacity": 0.95,
        },
      });
    } catch (_) {
      // Ignore if layer already exists or style is still transitioning.
    }
  }

  if (!map.getLayer("vessel-points")) {
    try {
      map.addLayer({
        id: "vessel-points",
        type: "circle",
        source: "vessels",
        paint: {
          "circle-radius": ["case", ["get", "selected"], 9, 6],
          "circle-color": ["get", "color"],
          "circle-opacity": 0.95,
          "circle-stroke-color": ["get", "stroke"],
          "circle-stroke-width": ["case", ["get", "selected"], 2.5, 1.5],
        },
      });
    } catch (_) {
      // Ignore if layer already exists or style is still transitioning.
    }
  }

  if (!map.getLayer("vessel-labels")) {
    try {
      map.addLayer({
        id: "vessel-labels",
        type: "symbol",
        source: "vessels",
        minzoom: 12,
        layout: {
          "text-field": ["get", "name"],
          "text-size": 11,
          "text-offset": [0, 1.35],
          "text-anchor": "top",
          "text-optional": true,
        },
        paint: {
          "text-color": "#edf4fc",
          "text-halo-color": "#0b1421",
          "text-halo-width": 1.5,
        },
      });
    } catch (_) {
      // Ignore symbol layer errors if glyphs are unavailable for a style.
    }
  }
}

function updateGeoJson(now = Date.now()) {
  if (!map) return;
  const source = map.getSource("vessels");
  if (!source) return;
  source.setData(buildGeoJson(now));
}

function buildHoverPopupContent(props) {
  const container = node("div", "");
  const title = node("div", "", props.name || props.mmsi || "Tàu");
  title.style.fontWeight = "600";
  const mmsiLine = node("div", "", `MMSI ${props.mmsi || "—"}`);
  mmsiLine.style.fontSize = "12px";
  mmsiLine.style.color = "var(--muted)";
  const ageLine = node("div", "", props.ageText || "Chưa rõ thời điểm AIS");
  ageLine.style.fontSize = "12px";
  ageLine.style.marginTop = "2px";
  container.append(title, mmsiLine, ageLine);
  return container;
}

function bindMapInteractions() {
  if (!map) return;

  hoverPopup = new mapboxgl.Popup({
    closeButton: false,
    closeOnClick: false,
    offset: 12,
  });

  map.on("mouseenter", "vessel-points", event => {
    map.getCanvas().style.cursor = "pointer";
    const feature = event.features && event.features[0];
    if (!feature) return;
    const coords = feature.geometry?.coordinates;
    if (!Array.isArray(coords) || coords.length < 2) return;
    hoverPopup
      .setLngLat(coords)
      .setDOMContent(buildHoverPopupContent(feature.properties || {}))
      .addTo(map);
  });

  map.on("mousemove", "vessel-points", event => {
    const feature = event.features && event.features[0];
    if (!feature) return;
    const coords = feature.geometry?.coordinates;
    if (!Array.isArray(coords) || coords.length < 2) return;
    hoverPopup
      .setLngLat(coords)
      .setDOMContent(buildHoverPopupContent(feature.properties || {}));
  });

  map.on("mouseleave", "vessel-points", () => {
    map.getCanvas().style.cursor = "";
    if (hoverPopup) hoverPopup.remove();
  });

  map.on("click", "vessel-points", event => {
    const feature = event.features && event.features[0];
    const mmsi = feature?.properties?.mmsi;
    if (mmsi) {
      selectVessel(String(mmsi), true);
    }
  });

  map.on("style.load", () => {
    ensureLayers();
    updateGeoJson();
  });

  map.on("sourcedata", event => {
    if (
      (event?.sourceId === "basemap" || event?.sourceId === "esri") &&
      event?.tile?.state === "loaded"
    ) {
      clearMapError();
    }
  });

  map.on("error", event => {
    const err = event?.error;
    const status = err?.status;
    const msg = String(err?.message || "");
    const isRateLimitError =
      status === 429 ||
      /\b429\b|too many requests/i.test(msg);
    if (isRateLimitError) {
      showMapError(
        "Mapbox tạm giới hạn tốc độ tải bản đồ (HTTP 429)",
        "Token công khai đang bị giới hạn yêu cầu từ Mapbox. Hãy chuyển sang nút so sánh Esri để tiếp tục xem bản đồ vệ tinh."
      );
      return;
    }
    const isAuthError =
      status === 401 ||
      status === 403 ||
      /unauthorized|forbidden|access token|invalid token|not authorized/i.test(msg);
    if (isAuthError) {
      showMapError(
        "Token Mapbox không hợp lệ hoặc bị từ chối (401/403)",
        "Kiểm tra lại giá trị MAPBOX_TOKEN= trong tệp .env (token hết hạn, sai quyền styles:read hoặc bị giới hạn URL)."
      );
    }
  });
}

function renderList() {
  const listEl = $("vessel-list");
  if (!listEl) return;
  const now = Date.now();
  updateFilterCounts(now);

  const list = filteredVessels(now).sort(
    (a, b) => (Date.parse(b.position_read_at) || 0) - (Date.parse(a.position_read_at) || 0)
  );

  if (!list.length) {
    const empty = node("div", "ship-meta", "Không tìm thấy tàu phù hợp.");
    empty.style.padding = "10px 6px";
    listEl.replaceChildren(empty);
    return;
  }

  const fragment = document.createDocumentFragment();
  for (const vessel of list) {
    const failed = isFetchFailed(vessel);
    const missing = isSourceMissing(vessel);
    const bucket = vesselBucket(vessel, now);
    const active = vessel.mmsi === state.selected;

    const classes = ["ship"];
    if (failed) classes.push("failed");
    else if (missing) classes.push("source-missing");
    if (active) classes.push("active");

    const card = node("button", classes.join(" "));
    card.type = "button";
    card.setAttribute("role", "listitem");
    card.dataset.mmsi = String(vessel.mmsi || "");
    card.setAttribute("aria-pressed", String(active));
    card.addEventListener("click", () => selectVessel(String(vessel.mmsi || ""), true));

    const head = node("div", "ship-head");
    const nameWrap = node("span", "ship-name");
    const dot = node("span", `dot ${bucket}`);
    dot.setAttribute("aria-hidden", "true");
    nameWrap.append(dot, node("span", "", vesselName(vessel)));
    const mmsiEl = node("span", "ship-meta", String(vessel.mmsi || ""));
    head.append(nameWrap, mmsiEl);

    const meta = node("div", "ship-meta");
    const coordText = hasValidCoords(vessel)
      ? `${vessel.lat.toFixed(4)}, ${vessel.lon.toFixed(4)}`
      : "Chưa có tọa độ";
    meta.append(node("span", "", coordText), ageNode(vessel));

    card.append(head, meta);

    if (failed) {
      card.append(node("div", "fetch-error", `Lỗi hệ thống: ${formatAttemptReason(vessel.latest_attempt_error)}`));
    } else if (missing) {
      card.append(node("div", "source-note", `MarineTraffic: ${formatAttemptReason(vessel.latest_attempt_error)}`));
    }

    fragment.append(card);
  }
  listEl.replaceChildren(fragment);
}

function renderSelection() {
  const el = $("selection");
  if (!el) return;
  const vessel = state.selected ? state.vessels.find(v => v.mmsi === state.selected) : null;
  if (!vessel) {
    el.replaceChildren();
    return;
  }

  const failed = isFetchFailed(vessel);
  const missing = isSourceMissing(vessel);
  const bucket = vesselBucket(vessel);

  const head = node("div", "ship-head");
  const titleWrap = node("span", "ship-name");
  const dot = node("span", `dot ${bucket}`);
  dot.setAttribute("aria-hidden", "true");
  titleWrap.append(dot, node("span", "", vesselName(vessel)));

  const closeBtn = node("button", "btn-close", "×");
  closeBtn.type = "button";
  closeBtn.setAttribute("aria-label", "Đóng chi tiết tàu");
  closeBtn.addEventListener("click", () => selectVessel(null, false));
  head.append(titleWrap, closeBtn);

  const idText = `MMSI ${vessel.mmsi}${vessel.shipid ? ` · Shipid ${vessel.shipid}` : ""}`;
  const idRow = node("div", "ship-meta", idText);
  idRow.style.marginTop = "4px";

  const coordText = hasValidCoords(vessel)
    ? `${vessel.lat.toFixed(5)}, ${vessel.lon.toFixed(5)}`
    : "Chưa có tọa độ";
  const coordRow = node("div", "", coordText);
  coordRow.style.marginTop = "6px";
  coordRow.style.fontVariantNumeric = "tabular-nums";

  const ageWrap = node("div", "ship-meta");
  ageWrap.style.marginTop = "4px";
  ageWrap.append(ageNode(vessel));

  const readAt = formatDateTime(vessel.position_read_at);
  const readText = readAt
    ? `${(failed || missing) ? "Vị trí lưu gần nhất" : "Thu thập lúc"} ${readAt}`
    : "Chưa thu thập";
  const timeRow = node("div", "ship-meta", readText);
  timeRow.style.marginTop = "2px";

  const parts = [head, idRow];

  if (failed) {
    const errBox = node("div", "selection-error");
    errBox.append(node("strong", "", "Lỗi thu thập (hệ thống)"));
    const reason = formatAttemptReason(vessel.latest_attempt_error);
    const attemptAt = formatDateTime(vessel.latest_attempt_at);
    errBox.append(node("div", "", attemptAt ? `${reason} · ${attemptAt}` : reason));
    parts.push(errBox);
  } else if (missing) {
    const noteBox = node("div", "selection-note");
    noteBox.append(node("strong", "", "Chưa rõ từ MarineTraffic"));
    const reason = formatAttemptReason(vessel.latest_attempt_error);
    const attemptAt = formatDateTime(vessel.latest_attempt_at);
    noteBox.append(node("div", "", attemptAt ? `${reason} · ${attemptAt}` : reason));
    parts.push(noteBox);
  }

  parts.push(coordRow, ageWrap, timeRow);
  el.replaceChildren(...parts);
}

function highlightSidebarCard(mmsi, shouldScroll) {
  const listEl = $("vessel-list");
  if (!listEl) return;
  const cards = listEl.querySelectorAll("[data-mmsi]");
  for (const card of cards) {
    const isMatch = Boolean(mmsi) && card.dataset.mmsi === mmsi;
    card.classList.toggle("active", isMatch);
    card.setAttribute("aria-pressed", String(isMatch));
    if (isMatch && shouldScroll) {
      card.scrollIntoView({block: "center", behavior: "smooth"});
    }
  }
}

function selectVessel(mmsi, focus = true) {
  state.selected = mmsi || null;
  updateGeoJson();
  renderSelection();
  highlightSidebarCard(state.selected, Boolean(state.selected));

  if (focus && state.selected && map) {
    const vessel = state.vessels.find(v => v.mmsi === state.selected);
    if (vessel && hasValidCoords(vessel)) {
      map.flyTo({
        center: [vessel.lon, vessel.lat],
        zoom: Math.max(map.getZoom(), 14),
        essential: true,
      });
    }
  }
}

function fitFilteredVessels() {
  if (!map || !window.mapboxgl) return;
  const visible = filteredVessels().filter(hasValidCoords);
  if (!visible.length) return;
  if (visible.length === 1) {
    map.flyTo({
      center: [visible[0].lon, visible[0].lat],
      zoom: 13,
      essential: true,
    });
    return;
  }
  const bounds = new mapboxgl.LngLatBounds();
  for (const vessel of visible) {
    bounds.extend([vessel.lon, vessel.lat]);
  }
  map.fitBounds(bounds, {padding: 50, maxZoom: 13});
}

function setFilter(filterKey) {
  state.filter = filterKey;
  const bar = $("filter-bar");
  if (bar) {
    for (const btn of bar.querySelectorAll("[data-filter]")) {
      btn.setAttribute("aria-pressed", String(btn.dataset.filter === filterKey));
    }
  }
  renderList();
  updateGeoJson();
}

function setMapStyle(styleKey) {
  if (!STYLES[styleKey] || styleKey === state.style) return;
  state.style = styleKey;
  const switcher = $("style-switcher");
  if (switcher) {
    for (const btn of switcher.querySelectorAll("[data-style]")) {
      btn.setAttribute("aria-pressed", String(btn.dataset.style === styleKey));
    }
  }
  if (map) {
    clearMapError();
    map.setStyle(STYLES[styleKey], { diff: false });
    map.once("styledata", () => {
      if (!map.getSource("vessels") || !map.getLayer("vessel-points") || !map.getLayer("vessel-selection-ring")) {
        ensureLayers();
      }
      updateGeoJson();
    });
  }
}

function ageTick() {
  const now = Date.now();
  for (const el of document.querySelectorAll("[data-ais-epoch]")) {
    const epoch = Number(el.dataset.aisEpoch);
    const label = ageLabel(signalAge(epoch, now));
    if (el.textContent !== label) {
      el.textContent = label;
    }
  }
  updateFilterCounts(now);

  let bucketChanged = false;
  for (const vessel of state.vessels) {
    if (state.lastBucketMap.get(vessel.mmsi) !== vesselBucket(vessel, now)) {
      bucketChanged = true;
      break;
    }
  }
  if (bucketChanged) {
    updateGeoJson(now);
  }
}

async function refreshVessels() {
  if (state.refreshing) return;
  state.refreshing = true;
  const syncEl = $("sync-status");
  try {
    const payload = await fetchJson("/api/vessels");
    const vessels = Array.isArray(payload) ? payload : (Array.isArray(payload?.vessels) ? payload.vessels : []);
    state.vessels = vessels;
    state.origin = typeof payload?.origin === "string" ? payload.origin : "";
    updateHeaderCounts();
    renderList();
    renderSelection();
    updateGeoJson();

    if (syncEl) {
      syncEl.textContent = `Đồng bộ · ${clockFormat.format(new Date())}`;
      if (state.origin) syncEl.title = `Nguồn dữ liệu: ${state.origin}`;
    }

    if (!state.initialFitDone && map && vessels.some(hasValidCoords)) {
      state.initialFitDone = true;
      fitFilteredVessels();
    }
  } catch (_) {
    if (syncEl) {
      syncEl.textContent = "Mất kết nối dữ liệu · đang thử lại";
    }
  } finally {
    state.refreshing = false;
  }
}

function bindControls() {
  const searchEl = $("search");
  if (searchEl) {
    searchEl.addEventListener("input", () => {
      renderList();
      updateGeoJson();
    });
  }

  const filterBar = $("filter-bar");
  if (filterBar) {
    filterBar.addEventListener("click", event => {
      const btn = event.target.closest("[data-filter]");
      if (!btn) return;
      setFilter(btn.dataset.filter || "all");
    });
  }

  const switcher = $("style-switcher");
  if (switcher) {
    switcher.addEventListener("click", event => {
      const btn = event.target.closest("[data-style]");
      if (!btn) return;
      setMapStyle(btn.dataset.style);
    });
  }

  const fitBtn = $("btn-fit");
  if (fitBtn) {
    fitBtn.addEventListener("click", () => fitFilteredVessels());
  }

  const vungTauBtn = $("btn-vungtau");
  if (vungTauBtn) {
    vungTauBtn.addEventListener("click", () => {
      if (!map) return;
      map.flyTo({
        center: VUNG_TAU_CENTER,
        zoom: 14,
        essential: true,
      });
    });
  }
}

async function init() {
  bindControls();

  let config;
  try {
    config = await fetchJson("/api/config");
  } catch (_) {
    showMapError(
      "Không tải được cấu hình bản đồ (/api/config)",
      "Kiểm tra server xem trước đang chạy rồi tải lại trang."
    );
    return;
  }

  if (!config || !config.has_token || !config.mapbox_token) {
    showMapError(
      "Chưa cấu hình Mapbox token",
      "Hãy thêm dòng MAPBOX_TOKEN=<public_token_pk...> vào tệp .env ở thư mục gốc dự án rồi khởi động lại server xem trước."
    );
    return;
  }

  if (!window.mapboxgl) {
    showMapError(
      "Không tải được thư viện Mapbox GL JS",
      "Kiểm tra kết nối Internet hoặc trình chặn script (api.mapbox.com) rồi tải lại trang."
    );
    return;
  }

  clearMapError();
  mapboxgl.accessToken = config.mapbox_token;
  STYLES = buildStyles(config.mapbox_token);

  map = new mapboxgl.Map({
    container: "map",
    style: STYLES[state.style],
    center: VUNG_TAU_CENTER,
    zoom: 7,
    maxZoom: 19,
    attributionControl: true,
  });

  map.addControl(new mapboxgl.NavigationControl({showCompass: true}), "top-left");
  map.addControl(new mapboxgl.ScaleControl({maxWidth: 120, unit: "metric"}), "top-left");

  bindMapInteractions();

  await refreshVessels();
  refreshTimer = setInterval(refreshVessels, REFRESH_INTERVAL_MS);
  ageTickTimer = setInterval(ageTick, AGE_TICK_MS);
}

init();
