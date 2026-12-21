"use strict";

const $ = id => document.getElementById(id);
const state = {tab: "all", filter: "all", group: "all", vessels: [], jobs: [], selected: null, confirmDeleteMmsi: null, editLabel: null, preview: false, previewCandidate: null, pendingLookupJobId: null, importPreviewJobId: null, mapStyle: "satellite"};
const freshness = {fresh: "#43dfaa", aging: "#f9c55c", stale: "#ff8480", unknown: "#a1b2c8"};
const jobLabel = {queued: "Đang chờ Chrome", running: "Đang xử lý", done: "Hoàn tất", error: "Lỗi"};
const clock = new Intl.DateTimeFormat("vi-VN", {hour: "2-digit", minute: "2-digit"});
const dateTime = new Intl.DateTimeFormat("vi-VN", {dateStyle: "short", timeStyle: "short"});
let map = null;
let hoverPopup = null;
let hasMapboxToken = false;
let STYLES = {};
let initialFitDone = false;
let lastBucketMap = new Map();

function buildEsriStyle() {
  return {
    version: 8,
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
}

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

function buildStyles(token, hasToken) {
  const esri = buildEsriStyle();
  if (!hasToken || !token) return {esri};
  return {
    satellite: buildMapboxRasterStyle("satellite-v9", token),
    "satellite-streets": buildMapboxRasterStyle("satellite-streets-v12", token),
    dark: buildMapboxRasterStyle("dark-v11", token),
    light: buildMapboxRasterStyle("light-v11", token),
    esri,
  };
}

function node(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text) el.textContent = text;
  return el;
}

function button(text, handler, className = "small") {
  const el = node("button", className, text);
  el.type = "button";
  el.addEventListener("click", handler);
  return el;
}

async function api(path, data) {
  const request = {cache: "no-store", signal: AbortSignal.timeout(5000)};
  if (data) Object.assign(request, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)});
  const response = await fetch(path, request);
  const body = await response.json();
  if (!response.ok) throw Error(body.error || `HTTP ${response.status}`);
  return body;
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

// Loại tàu: server gom nhãn MarineTraffic về 4 nhóm; nhãn gốc luôn hiện kèm.
const GROUP_LABELS = {container: "Container", bulk: "Tàu rời", barge: "Sà lan", other: "Others"};

function vesselGroup(vessel) {
  return Object.hasOwn(GROUP_LABELS, vessel?.vessel_group) ? vessel.vessel_group : "other";
}

// Nhãn người dùng tự nhập (chỉ cho Others) đứng trước; nhãn gốc MarineTraffic/AIS luôn còn.
function vesselTypeText(vessel) {
  const manual = vessel?.vessel_group_manual ? " (chỉnh tay)" : "";
  const itu = aisTypeLabel(vessel?.ais_type);
  const mt = vessel?.vessel_type;
  const source = mt || (itu ? `AIS: ${itu}` : "chưa có nhãn");
  const own = vessel?.vessel_label_manual;
  const ownSource = mt ? `MT: ${mt}` : (itu ? `AIS: ${itu}` : "chưa có nhãn");
  return `${GROUP_LABELS[vesselGroup(vessel)]}${manual} · ${own ? `${own} · ${ownSource}` : source}`;
}

const EDIT_GROUPS = [["barge", "Sà lan"], ["bulk", "Tàu rời"], ["container", "Container"], ["other", "Others"]];

async function saveVesselGroup(vessel, group, label) {
  try {
    const result = await api("/api/vessels/group", {mmsi: vessel.mmsi, group, label: label || null});
    vessel.vessel_group_manual = result.vessel_group_manual;
    vessel.vessel_group = result.vessel_group;
    vessel.vessel_label_manual = result.vessel_label_manual;
    state.editLabel = null;
    renderPanel();
    renderMap();
  } catch (error) {
    setMessage(error.message, true);
  }
  renderSelection();
}

// Nút "Sửa nhãn" mở 4 lựa chọn; Others cho nhập tay một nhãn riêng.
function labelEditor(vessel) {
  const edit = state.editLabel?.mmsi === vessel.mmsi ? state.editLabel : null;
  const wrap = node("div", "label-edit");
  if (!edit) {
    wrap.append(button("Sửa nhãn", () => {
      state.editLabel = {mmsi: vessel.mmsi, other: false, draft: vessel.vessel_label_manual || ""};
      renderSelection();
    }, "small"));
    return wrap;
  }
  const choices = node("div", "label-edit-row");
  EDIT_GROUPS.forEach(([group, text], index) => {
    const choice = button(`${index + 1} · ${text}`, () => {
      if (group === "other") {
        edit.other = true;
        renderSelection();
      } else {
        saveVesselGroup(vessel, group, null);
      }
    }, "small label-choice");
    const active = edit.other ? group === "other" : vessel.vessel_group_manual === group;
    choice.setAttribute("aria-pressed", String(active));
    choices.append(choice);
  });
  wrap.append(choices);
  if (edit.other) {
    const input = document.createElement("input");
    input.type = "text";
    input.maxLength = 60;
    input.placeholder = "Nhập nhãn riêng (có thể để trống)";
    input.value = edit.draft;
    input.setAttribute("aria-label", "Nhãn riêng cho nhóm Others");
    const save = () => saveVesselGroup(vessel, "other", edit.draft.trim());
    input.addEventListener("input", () => { edit.draft = input.value; });
    input.addEventListener("keydown", event => { if (event.key === "Enter") save(); });
    const line = node("div", "label-edit-row");
    line.append(input, button("Lưu", save, "primary small"));
    wrap.append(line);
    queueMicrotask(() => input.focus());
  }
  const foot = node("div", "label-edit-row");
  if (vessel.vessel_group_manual) foot.append(button("Về tự động", () => saveVesselGroup(vessel, null, null), "small"));
  foot.append(button("Hủy", () => {
    state.editLabel = null;
    renderSelection();
  }, "small"));
  wrap.append(foot);
  return wrap;
}

function matchesStatus(vessel) {
  return state.filter === "all" || vesselBucket(vessel) === state.filter;
}

function matchesGroup(vessel) {
  return state.group === "all" || vesselGroup(vessel) === state.group;
}

function matchesFilter(vessel) {
  return matchesStatus(vessel) && matchesGroup(vessel);
}

function baseVessels() {
  const query = $("search").value.trim().toLowerCase();
  return state.vessels.filter(v =>
    !query || vesselName(v).toLowerCase().includes(query) || v.mmsi.includes(query));
}

function updateFilterCounts() {
  $("tab-count-all").textContent = `(${state.vessels.length})`;
  if (state.tab === "jobs") return;
  // Mỗi hàng lọc đếm trong phạm vi hàng kia đang chọn, để số đếm khớp danh sách.
  const base = baseVessels();
  const inGroup = base.filter(matchesGroup);
  const counts = {all: inGroup.length, fresh: 0, aging: 0, stale: 0, unknown: 0, failed: 0};
  for (const v of inGroup) {
    counts[vesselBucket(v)]++;
  }
  for (const el of document.querySelectorAll("[data-filter]")) {
    const countEl = el.querySelector(".count");
    if (countEl) countEl.textContent = String(counts[el.dataset.filter] ?? 0);
  }
  const inStatus = base.filter(matchesStatus);
  const groupCounts = {all: inStatus.length, container: 0, bulk: 0, barge: 0, other: 0};
  for (const v of inStatus) {
    groupCounts[vesselGroup(v)]++;
  }
  for (const el of document.querySelectorAll("[data-group]")) {
    const countEl = el.querySelector(".count");
    if (countEl) countEl.textContent = String(groupCounts[el.dataset.group] ?? 0);
  }
}

function formatDateTime(iso) {
  if (!iso) return null;
  const ms = Date.parse(iso);
  return Number.isFinite(ms) ? dateTime.format(new Date(ms)) : null;
}

// Cờ lưu mã ISO 2 chữ (VN); tên nước hiện bằng tiếng Việt của trình duyệt. Dữ liệu cũ còn tên chữ thì giữ nguyên.
const regionNames = typeof Intl.DisplayNames === "function" ? new Intl.DisplayNames(["vi"], {type: "region"}) : null;

function flagText(flag) {
  if (typeof flag !== "string") return null;
  const raw = flag.trim();
  if (!raw) return null;
  const code = String(flag || "").trim().toUpperCase();
  if (!/^[A-Z]{2}$/.test(code) || !regionNames) return raw;
  try {
    const name = regionNames.of(code);
    return name && name !== code ? `${name} (${code})` : code;
  } catch {
    return raw;
  }
}

// Nguồn vị trí: tầng 1 Open Waters API, tầng 2 tiện ích đọc bản đồ MarineTraffic.
const POSITION_SOURCES = {openwaters_api: "Tầng 1 · Open Waters", marinetraffic_map: "Tầng 2 · MarineTraffic"};

function positionSourceText(source) {
  return source ? POSITION_SOURCES[source] || source : null;
}

// Mã loại tàu ITU (AIS) từ Open Waters: chỉ dùng khi tàu chưa có nhãn MarineTraffic.
function aisTypeLabel(code) {
  if (!Number.isInteger(code)) return null;
  const exact = {30: "Fishing", 31: "Towing", 32: "Towing", 33: "Dredging", 34: "Diving", 35: "Military",
    36: "Sailing", 37: "Pleasure Craft", 50: "Pilot", 51: "Search and Rescue", 52: "Tug", 53: "Port Tender",
    54: "Anti-pollution", 55: "Law Enforcement", 58: "Medical Transport"};
  if (exact[code]) return exact[code];
  const ranges = [[20, "Wing in Ground"], [40, "High Speed Craft"], [60, "Passenger"], [70, "Cargo"], [80, "Tanker"], [90, "Other Type"]];
  const hit = ranges.find(([start]) => code >= start && code <= start + 9);
  return hit ? hit[1] : null;
}

function voyageFacts(vessel) {
  const num = (value, unit, digits = 1) => Number.isFinite(value) ? `${Number(value.toFixed(digits))}${unit}` : null;
  const direction = [num(vessel.course_deg, "°", 0), num(vessel.heading_deg, "°", 0)];
  const ituType = vessel.vessel_type ? null : aisTypeLabel(vessel.ais_type);
  const facts = [
    ["IMO", vessel.imo],
    ["Hô hiệu", vessel.callsign],
    ["Cờ", flagText(vessel.flag)],
    ["Loại AIS", ituType ? `${ituType} (mã ${vessel.ais_type})` : null],
    ["Trạng thái", vessel.nav_status],
    ["Tốc độ", num(vessel.speed_kn, " kn")],
    ["Hướng đi / mũi", direction.some(Boolean) ? direction.map(x => x ?? "-").join(" / ") : null],
    ["Mớn nước", num(vessel.draught_m, " m")],
    ["Cảng đến", vessel.destination_port],
    ["Nguồn vị trí", positionSourceText(vessel.coordinate_source)],
  ].filter(([, value]) => value !== null && value !== undefined && value !== "");
  if (!facts.length) return null;
  const list = node("dl", "selection-facts small-text");
  for (const [label, value] of facts) list.append(node("dt", "muted", label), node("dd", "", String(value)));
  return list;
}

function ageNode(vessel) {
  const el = node("span", "age small-text", ageLabel(signalAge(vessel.ais_position_epoch_ms)));
  if (Number.isFinite(vessel.ais_position_epoch_ms)) el.dataset.aisEpoch = vessel.ais_position_epoch_ms;
  return el;
}

function ageTick() {
  const now = Date.now();
  for (const el of document.querySelectorAll("[data-ais-epoch]")) {
    const label = ageLabel(signalAge(Number(el.dataset.aisEpoch), now));
    if (el.textContent !== label) el.textContent = label;
  }
  updateFilterCounts();
  let bucketChanged = false;
  for (const vessel of state.vessels) {
    if (lastBucketMap.get(vessel.mmsi) !== vesselBucket(vessel, now)) {
      bucketChanged = true;
      break;
    }
  }
  if (bucketChanged) updateGeoJson(now);
}

function position(vessel) {
  if (Number.isFinite(vessel?.lat) && Number.isFinite(vessel?.lon)) return [vessel.lat, vessel.lon];
  return null;
}

function vesselName(vessel) { return vessel.name || vessel.mmsi; }

function bucketColors(bucket) {
  if (bucket === "failed") return {color: "#ff3b3b", stroke: "#ffd0d0"};
  if (bucket === "unknown") return {color: "#9aaab9", stroke: "#d8e4ec"};
  return {color: freshness[bucket] || freshness.unknown, stroke: "#ffffff"};
}

function showMapError(title, detail) {
  const box = $("map-error");
  if (!box) return;
  const wrap = node("div", "");
  const heading = node("strong", "", title);
  heading.style.display = "block";
  heading.style.marginBottom = "4px";
  wrap.append(heading);
  if (detail) wrap.append(node("div", "muted small-text", detail));
  box.replaceChildren(wrap);
}

function clearMapError() {
  const box = $("map-error");
  if (box) box.replaceChildren();
}

function syncStyleButtons() {
  const switcher = $("style-switcher");
  if (!switcher) return;
  for (const btn of switcher.querySelectorAll("[data-style]")) {
    const styleKey = btn.dataset.style;
    btn.disabled = !window.mapboxgl || (!hasMapboxToken && styleKey !== "esri");
    btn.setAttribute("aria-pressed", String(styleKey === state.mapStyle));
  }
}

function buildGeoJson(now = Date.now()) {
  const features = [];
  const nextBucketMap = new Map();
  for (const vessel of state.vessels) {
    const bucket = vesselBucket(vessel, now);
    nextBucketMap.set(vessel.mmsi, bucket);
    const coords = position(vessel);
    if (!coords) continue;
    const isSelected = vessel.mmsi === state.selected;
    if (!isSelected && !matchesFilter(vessel)) continue;
    const {color, stroke} = bucketColors(bucket);
    features.push({
      type: "Feature",
      geometry: {
        type: "Point",
        coordinates: [vessel.lon, vessel.lat],
      },
      properties: {
        mmsi: String(vessel.mmsi || ""),
        label: vesselName(vessel),
        bucket,
        color,
        stroke,
        selected: isSelected,
        ageText: ageLabel(signalAge(vessel.ais_position_epoch_ms, now)),
      },
    });
  }
  lastBucketMap = nextBucketMap;
  return {type: "FeatureCollection", features};
}

function buildPreviewGeoJson() {
  const candidate = state.previewCandidate;
  if (!candidate || !position(candidate)) return {type: "FeatureCollection", features: []};
  const name = vesselName(candidate) || (candidate.shipid ? `Shipid ${candidate.shipid}` : "Tàu");
  return {
    type: "FeatureCollection",
    features: [{
      type: "Feature",
      geometry: {
        type: "Point",
        coordinates: [candidate.lon, candidate.lat],
      },
      properties: {
        label: `Xem trước (chưa lưu): ${name}`,
        mmsi: String(candidate.mmsi || ""),
        ageText: ageLabel(signalAge(candidate.ais_position_epoch_ms)),
      },
    }],
  };
}

function ensureLayers() {
  if (!map) return;
  try {
    if (!map.getSource("vessels")) {
      map.addSource("vessels", {type: "geojson", data: buildGeoJson()});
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
    } catch (_) {}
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
    } catch (_) {}
  }

  if (hasMapboxToken && state.mapStyle !== "esri" && !map.getLayer("vessel-labels")) {
    try {
      map.addLayer({
        id: "vessel-labels",
        type: "symbol",
        source: "vessels",
        minzoom: 12,
        layout: {
          "text-field": ["get", "label"],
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
    } catch (_) {}
  }

  try {
    if (!map.getSource("preview")) {
      map.addSource("preview", {type: "geojson", data: buildPreviewGeoJson()});
    }
  } catch (_) {
    return;
  }

  if (!map.getLayer("preview-ring")) {
    try {
      map.addLayer({
        id: "preview-ring",
        type: "circle",
        source: "preview",
        paint: {
          "circle-radius": 15,
          "circle-color": "#00e5ff",
          "circle-opacity": 0.2,
          "circle-stroke-color": "#00e5ff",
          "circle-stroke-width": 2.5,
        },
      });
    } catch (_) {}
  }

  if (!map.getLayer("preview-point")) {
    try {
      map.addLayer({
        id: "preview-point",
        type: "circle",
        source: "preview",
        paint: {
          "circle-radius": 7,
          "circle-color": "#00e5ff",
          "circle-opacity": 0.95,
          "circle-stroke-color": "#e0fcff",
          "circle-stroke-width": 2.5,
        },
      });
    } catch (_) {}
  }
}

function updateGeoJson(now = Date.now()) {
  if (!map) return;
  const source = map.getSource("vessels");
  if (source) source.setData(buildGeoJson(now));
}

function updatePreviewGeoJson() {
  if (!map) return;
  const source = map.getSource("preview");
  if (source) source.setData(buildPreviewGeoJson());
}

function renderMap() {
  updateGeoJson();
}

function clearPreviewPin() {
  if (!map) return;
  const source = map.getSource("preview");
  if (source) source.setData({type: "FeatureCollection", features: []});
}

function fitMap() {
  if (!map || !window.mapboxgl) return;
  const visible = state.vessels.filter(v => position(v) !== null && (v.mmsi === state.selected || matchesFilter(v)));
  if (!visible.length) return;
  if (visible.length === 1) {
    map.flyTo({center: [visible[0].lon, visible[0].lat], zoom: 12, essential: true});
    return;
  }
  const bounds = new mapboxgl.LngLatBounds();
  for (const vessel of visible) {
    bounds.extend([vessel.lon, vessel.lat]);
  }
  map.fitBounds(bounds, {padding: 50, maxZoom: 12});
}

function setMapStyle(key) {
  if (!STYLES[key] || key === state.mapStyle) return;
  if (!hasMapboxToken && key !== "esri") return;
  state.mapStyle = key;
  syncStyleButtons();
  if (map) {
    clearMapError();
    map.setStyle(STYLES[key], {diff: false});
    map.once("styledata", () => {
      if (!map.getSource("vessels") || !map.getSource("preview")) ensureLayers();
      updateGeoJson();
      updatePreviewGeoJson();
    });
  }
}

function buildHoverPopupContent(props) {
  const container = node("div", "");
  const title = node("div", "", props.label || props.mmsi || "Tàu");
  title.style.fontWeight = "600";
  container.append(title);
  if (props.mmsi) {
    const mmsiLine = node("div", "muted small-text", `MMSI ${props.mmsi}`);
    container.append(mmsiLine);
  }
  if (props.ageText) {
    const ageLine = node("div", "small-text", props.ageText);
    ageLine.style.marginTop = "2px";
    container.append(ageLine);
  }
  return container;
}

function bindMapInteractions() {
  if (!map) return;
  hoverPopup = new mapboxgl.Popup({closeButton: false, closeOnClick: false, offset: 12});

  const showHover = event => {
    map.getCanvas().style.cursor = "pointer";
    const feature = event.features && event.features[0];
    const coords = feature?.geometry?.coordinates;
    if (!Array.isArray(coords) || coords.length < 2) return;
    hoverPopup
      .setLngLat(coords)
      .setDOMContent(buildHoverPopupContent(feature.properties || {}))
      .addTo(map);
  };
  const hideHover = () => {
    map.getCanvas().style.cursor = "";
    if (hoverPopup) hoverPopup.remove();
  };

  map.on("mouseenter", "vessel-points", showHover);
  map.on("mousemove", "vessel-points", showHover);
  map.on("mouseleave", "vessel-points", hideHover);
  map.on("mouseenter", "preview-point", showHover);
  map.on("mouseleave", "preview-point", hideHover);

  map.on("click", "vessel-points", event => {
    const mmsi = event.features?.[0]?.properties?.mmsi;
    if (mmsi) selectVessel(String(mmsi), true);
  });

  map.on("style.load", () => {
    ensureLayers();
    updateGeoJson();
    updatePreviewGeoJson();
    if (!initialFitDone && state.vessels.some(v => position(v) !== null)) {
      initialFitDone = true;
      fitMap();
    }
  });

  map.on("sourcedata", event => {
    if ((event?.sourceId === "basemap" || event?.sourceId === "esri") && event?.tile?.state === "loaded") {
      clearMapError();
    }
  });

  map.on("error", event => {
    const err = event?.error;
    const status = err?.status;
    const msg = String(err?.message || "");
    if (status === 429 || /\b429\b|too many requests/i.test(msg)) {
      showMapError(
        "Mapbox tạm giới hạn tốc độ tải bản đồ (429)",
        "Hãy chuyển sang kiểu bản đồ Esri cũ ở góc phải để tiếp tục xem bản đồ vệ tinh."
      );
      return;
    }
    if (status === 401 || status === 403 || /unauthorized|forbidden|access token|invalid token|not authorized/i.test(msg)) {
      showMapError(
        "Không tải được bản đồ Mapbox (401/403)",
        "Hãy kiểm tra cấu hình Mapbox hoặc chuyển sang kiểu bản đồ Esri cũ ở góc phải."
      );
    }
  });

  const cursorBox = $("cursor-coordinates");
  const cursorLatEl = $("cursor-lat");
  const cursorLonEl = $("cursor-lon");
  if (cursorBox && cursorLatEl && cursorLonEl) {
    cursorBox.hidden = false;
    map.on("mousemove", event => {
      if (!event?.lngLat) return;
      const wrapped = typeof event.lngLat.wrap === "function" ? event.lngLat.wrap() : event.lngLat;
      if (!Number.isFinite(wrapped?.lat) || !Number.isFinite(wrapped?.lng)) return;
      const lat = wrapped.lat.toFixed(5);
      const lon = wrapped.lng.toFixed(5);
      if (cursorLatEl.textContent !== lat) cursorLatEl.textContent = lat;
      if (cursorLonEl.textContent !== lon) cursorLonEl.textContent = lon;
    });
    map.getCanvasContainer().addEventListener("mouseleave", () => {
      cursorLatEl.textContent = "—";
      cursorLonEl.textContent = "—";
    });
  }
}

async function initMap() {
  if (!window.mapboxgl) {
    syncStyleButtons();
    $("map").append(node("p", "empty", "Không tải được bản đồ vệ tinh."));
    return;
  }

  let config = {has_token: false, mapbox_token: ""};
  try {
    config = await api("/api/map-config");
  } catch (_) {}

  const token = typeof config?.mapbox_token === "string" ? config.mapbox_token.trim() : "";
  hasMapboxToken = Boolean(config?.has_token && token);
  STYLES = buildStyles(token, hasMapboxToken);

  if (hasMapboxToken) {
    mapboxgl.accessToken = token;
    state.mapStyle = "satellite";
  } else {
    state.mapStyle = "esri";
  }
  syncStyleButtons();

  map = new mapboxgl.Map({
    container: "map",
    style: STYLES[state.mapStyle],
    center: [107.5, 16.5],
    zoom: 7,
    maxZoom: 19,
    attributionControl: true,
  });
  map.addControl(new mapboxgl.NavigationControl({showCompass: true}), "top-left");
  map.addControl(new mapboxgl.ScaleControl({maxWidth: 120, unit: "metric"}), "top-left");
  bindMapInteractions();
}

function previewLookupCandidate(candidate, focusMap = true) {
  state.selected = null;
  state.confirmDeleteMmsi = null;
  state.previewCandidate = candidate || null;
  renderPanel();
  updateGeoJson();
  updatePreviewGeoJson();
  renderSelection();
  if (focusMap && map && state.previewCandidate && position(state.previewCandidate)) {
    map.flyTo({
      center: [state.previewCandidate.lon, state.previewCandidate.lat],
      zoom: Math.max(map.getZoom(), 11),
      essential: true,
    });
  }
}

function clearPreviewCandidate() {
  state.previewCandidate = null;
  clearPreviewPin();
  renderSelection();
}

function applyTabState(tab) {
  const nextTab = tab === "jobs" ? "jobs" : "all";
  state.tab = nextTab;
  for (const el of document.querySelectorAll("[data-tab]")) {
    el.classList.toggle("active", el.dataset.tab === nextTab);
    el.setAttribute("aria-pressed", String(el.dataset.tab === nextTab));
  }
  $("filter-bar").hidden = nextTab === "jobs";
  $("group-bar").hidden = nextTab === "jobs";
}

function selectVessel(mmsi, focus = true) {
  state.previewCandidate = null;
  clearPreviewPin();
  if (state.selected !== mmsi) {
    state.confirmDeleteMmsi = null;
    state.editLabel = null;
  }
  state.selected = mmsi;
  const vessel = mmsi ? state.vessels.find(v => v.mmsi === mmsi) : null;
  if (vessel && state.tab === "jobs") {
    applyTabState("all");
  }
  renderPanel();
  renderMap();
  renderSelection();
  if (mmsi) {
    const card = [...$("sidebar-list").querySelectorAll(".ship")].find(el => el.dataset.mmsi === mmsi);
    if (card) card.scrollIntoView({block: "center", behavior: "smooth"});
  }
  if (focus && map && vessel && position(vessel)) {
    map.flyTo({center: [vessel.lon, vessel.lat], zoom: Math.max(map.getZoom(), 12), essential: true});
  }
}

let messageTimer = null;
function setMessage(text, isError = false) {
  if (messageTimer) {
    clearTimeout(messageTimer);
    messageTimer = null;
  }
  const el = $("sidebar-message");
  el.textContent = text || "";
  el.classList.toggle("is-error", Boolean(isError && text));
  el.hidden = !text;
  if (text && !isError) {
    messageTimer = setTimeout(() => {
      el.textContent = "";
      el.classList.remove("is-error");
      el.hidden = true;
      messageTimer = null;
    }, 5000);
  }
}

function setImportMessage(text, isError = false) {
  const el = $("import-message");
  el.textContent = text || "";
  el.classList.toggle("is-error", Boolean(isError && text));
}

function setTab(tab) {
  applyTabState(tab);
  renderPanel();
  renderMap();
}

function setFilter(filter) {
  state.filter = filter;
  for (const el of document.querySelectorAll("[data-filter]")) {
    el.setAttribute("aria-pressed", String(el.dataset.filter === filter));
  }
  renderPanel();
  renderMap();
}

function setGroup(group) {
  state.group = group;
  for (const el of document.querySelectorAll("[data-group]")) {
    el.setAttribute("aria-pressed", String(el.dataset.group === group));
  }
  renderPanel();
  renderMap();
}

function wakeExtension() {
  try {
    window.postMessage({type: "ais-wake"}, window.location.origin);
  } catch (_) {}
}

async function requestPosition(mmsis) {
  try {
    await api("/api/jobs/position", {mmsis});
    wakeExtension();
    setMessage("Đã gửi yêu cầu lấy vị trí.");
    setTab("jobs");
    await refresh();
  } catch (error) { setMessage(error.message, true); }
}

const TIER1_REASONS = {
  empty: "chưa có dữ liệu",
  stale: "dữ liệu cũ >6 giờ",
  timeout: "quá thời gian",
  rate_limited: "tạm giới hạn tốc độ",
  blocked: "tạm giới hạn tốc độ",
  error: "lỗi API",
  manual: "chọn tìm thủ công",
  disabled: "tầng 1 đang tắt",
};

function tier1ReasonText(reason) {
  return reason ? TIER1_REASONS[reason] || String(reason) : null;
}

function criteriaFromJob(job) {
  const mmsi = job?.mmsi ? String(job.mmsi).trim() : "";
  const target = job?.target ? String(job.target).trim() : "";
  if (mmsi && target && target !== mmsi) return {name: target, mmsi};
  return {query: mmsi || target};
}

function criteriaFromCandidate(candidate) {
  const mmsi = candidate?.mmsi ? String(candidate.mmsi).trim() : "";
  const name = candidate?.name ? String(candidate.name).trim() : "";
  if (mmsi && name && name !== mmsi) return {name, mmsi};
  return {query: mmsi || name};
}

async function lookup(criteria, tier = "auto") {
  try {
    const payload = {...criteria, tier};
    const res = await api("/api/jobs/lookup", payload);
    const jobId = res?.jobs?.[0] ?? res?.job?.id ?? res?.id ?? null;
    if (jobId != null) state.pendingLookupJobId = jobId;
    if (res?.source === "openwaters") {
      const count = Array.isArray(res.candidates) ? res.candidates.length : 0;
      setMessage(`Tìm thấy ${count} tàu từ Open Waters (tầng 1).`);
    } else if (res?.source === "marinetraffic") {
      wakeExtension();
      const reasonText = tier1ReasonText(res.tier1_reason);
      if (res.tier1_reason === "manual") {
        setMessage(`Đã gửi yêu cầu tìm trên MarineTraffic (tầng 2 · ${reasonText}).`);
      } else if (reasonText) {
        setMessage(`Open Waters (tầng 1) ${reasonText} — đã chuyển sang MarineTraffic (tầng 2).`);
      } else {
        setMessage("Đã gửi yêu cầu tìm tàu trên MarineTraffic (tầng 2).");
      }
    } else {
      wakeExtension();
      setMessage("Đã gửi yêu cầu tìm tàu.");
    }
    setTab("jobs");
    await refresh();
  } catch (error) { setMessage(error.message, true); }
}

function renderPreviewSelection(el, candidate) {
  const coords = position(candidate);
  const name = vesselName(candidate) || (candidate.shipid ? `Shipid ${candidate.shipid}` : "Tàu");
  const badge = node("div", "selection-preview");
  const dot = node("span", "dot preview");
  dot.setAttribute("aria-hidden", "true");
  badge.append(dot, document.createTextNode("Xem trước · Chưa lưu"));
  const title = node("div", "row");
  title.append(node("h2", "selection-title fill", name), button("Đóng", clearPreviewCandidate));
  const idParts = [];
  if (candidate.mmsi) idParts.push(`MMSI ${candidate.mmsi}`);
  if (candidate.shipid) idParts.push(`Shipid ${candidate.shipid}`);
  const id = node("p", "selection-detail muted small-text", idParts.join(" · ") || "Chưa có MMSI / Shipid");
  const parts = [badge, title, id];
  if (coords) {
    parts.push(node("p", "selection-detail coordinate", coords.map(n => n.toFixed(5)).join(", ")));
  } else {
    parts.push(node("p", "selection-detail muted", "Chưa lấy được tọa độ"));
    if (candidate.position_error) parts.push(node("div", "selection-error", candidate.position_error));
  }
  parts.push(ageNode(candidate));
  const sourceText = positionSourceText(candidate.coordinate_source);
  if (sourceText) parts.push(node("div", "muted small-text", `Nguồn vị trí: ${sourceText}`));
  const readAt = formatDateTime(candidate.position_read_at);
  if (readAt) parts.push(node("div", "muted small-text", `Đọc lúc ${readAt}`));
  parts.push(node("div", "selection-detail muted small-text", "Lưu vào danh sách sẽ tự động bật theo dõi ở lượt thu thập kế tiếp."));
  const actions = node("div", "selection-actions");
  actions.append(
    button("Thêm vào danh sách", async () => {
      openImport(candidate);
      try { await preview(); } catch (error) { setImportMessage(error.message, true); }
    }, "primary small"),
  );
  if (candidate.coordinate_source === "openwaters_api") {
    actions.append(
      button("Tìm trên MarineTraffic", () => lookup(criteriaFromCandidate(candidate), "marinetraffic"), "small"),
    );
  }
  actions.append(button("Đóng", clearPreviewCandidate, "small"));
  parts.push(actions);
  el.replaceChildren(...parts);
}

function renderSelection() {
  const el = $("selection");
  const vessel = state.vessels.find(item => item.mmsi === state.selected);
  if (!vessel) {
    if (state.previewCandidate) {
      el.hidden = false;
      renderPreviewSelection(el, state.previewCandidate);
      return;
    }
    el.hidden = true;
    return;
  }
  el.hidden = false;
  const coords = position(vessel);
  const failed = isFetchFailed(vessel);
  const missing = isSourceMissing(vessel);
  const title = node("div", "row");
  title.append(node("h2", "selection-title fill", vesselName(vessel)), button("Đóng", () => selectVessel(null)));
  const id = node("p", "selection-detail muted small-text", `MMSI ${vessel.mmsi}${vessel.shipid ? ` · Shipid ${vessel.shipid}` : ""}`);
  const point = node("p", "selection-detail coordinate", coords ? coords.map(n => n.toFixed(5)).join(", ") : "Chưa có tọa độ");
  const readAt = formatDateTime(vessel.position_read_at);
  const time = readAt ? `${(failed || missing) ? "Vị trí lưu gần nhất" : "Thu thập lúc"} ${readAt}` : "Chưa thu thập";
  const actions = node("div", "selection-actions");
  if (vessel.shipid) actions.append(button("Lấy vị trí ngay", () => requestPosition([vessel.mmsi]), "primary small"));
  actions.append(button(vessel.shipid ? "Kiểm tra Ship ID" : "Tìm Ship ID", () =>
    lookup({name: vessel.name === vessel.mmsi ? "" : vessel.name, mmsi: vessel.mmsi}), "small"));
  actions.append(button("Xóa tàu", () => {
    state.confirmDeleteMmsi = state.confirmDeleteMmsi === vessel.mmsi ? null : vessel.mmsi;
    renderSelection();
  }, "small btn-danger-outline"));
  const parts = [title, id, node("p", "selection-detail small-text", `Loại tàu: ${vesselTypeText(vessel)}`), labelEditor(vessel)];
  const facts = voyageFacts(vessel);
  if (facts) parts.push(facts);
  if (failed) {
    const errorBox = node("div", "selection-error");
    errorBox.append(node("strong", "", "Lỗi thu thập (hệ thống)"));
    const reason = formatAttemptReason(vessel.latest_attempt_error);
    const attemptAt = formatDateTime(vessel.latest_attempt_at);
    errorBox.append(node("div", "", attemptAt ? `${reason} · ${attemptAt}` : reason));
    parts.push(errorBox);
  } else if (missing) {
    const noteBox = node("div", "selection-note");
    noteBox.append(node("strong", "", "Chưa rõ từ MarineTraffic"));
    const reason = formatAttemptReason(vessel.latest_attempt_error);
    const attemptAt = formatDateTime(vessel.latest_attempt_at);
    noteBox.append(node("div", "", attemptAt ? `${reason} · ${attemptAt}` : reason));
    parts.push(noteBox);
  }
  parts.push(point, ageNode(vessel), node("div", "muted small-text", time), actions);
  if (state.confirmDeleteMmsi === vessel.mmsi) {
    const confirmBox = node("div", "selection-confirm");
    const label = vesselName(vessel);
    confirmBox.append(node("div", "", `Xóa ${label} khỏi danh sách?`));
    const confirmActions = node("div", "row");
    const confirmBtn = button("Xác nhận xóa", async () => {
      confirmBtn.disabled = true;
      cancelBtn.disabled = true;
      try {
        await api("/api/vessels/delete", {mmsi: vessel.mmsi});
        state.confirmDeleteMmsi = null;
        state.selected = null;
        state.vessels = state.vessels.filter(v => v.mmsi !== vessel.mmsi);
        updateHeaderCounts(state.vessels);
        renderPanel();
        renderMap();
        renderSelection();
        setMessage(`Đã xóa ${label} khỏi danh sách.`);
        await refresh();
      } catch (error) {
        confirmBtn.disabled = false;
        cancelBtn.disabled = false;
        setMessage(error.message, true);
      }
    }, "small btn-danger");
    const cancelBtn = button("Hủy", () => {
      state.confirmDeleteMmsi = null;
      renderSelection();
    }, "small");
    confirmActions.append(confirmBtn, cancelBtn);
    confirmBox.append(confirmActions);
    parts.push(confirmBox);
  }
  el.replaceChildren(...parts);
}

function renderJobs(panel) {
  $("list-count").textContent = `${state.jobs.filter(job => ["queued", "running"].includes(job.status)).length} yêu cầu đang xử lý`;
  if (!state.jobs.length) panel.append(node("p", "empty", "Chưa có yêu cầu."));
  for (const job of state.jobs) {
    const card = node("article", "job");
    const header = node("div", "row");
    const target = job.kind === "scheduled" ? (Array.isArray(job.mmsis)
      ? `Tầng 2: ${job.mmsis.length} tàu Open Waters không đọc được` : "Toàn bộ danh sách theo dõi") :
      job.mmsi ? `${job.target} · ${job.mmsi}` : job.target;
    const kind = job.kind === "scheduled" ? "Lượt định kỳ mỗi giờ" :
      job.kind === "lookup"
        ? (job.lookup_source === "openwaters" ? "Tìm tàu · Open Waters (tầng 1)" : "Tìm tàu · MarineTraffic (tầng 2)")
        : "Lấy vị trí";
    header.append(node("strong", "", target),
      node("span", "muted small-text", jobLabel[job.status]));
    card.append(header, node("span", "muted small-text", kind));
    if (job.error) card.append(node("span", "notice is-error small-text", job.error));
    if (job.kind === "position" && job.status === "done") card.append(button("Xem vị trí", () => selectVessel(job.target)));
    if (job.kind === "lookup" && job.status === "done") {
      for (const candidate of job.result || []) {
        const label = `${candidate.name || "Tàu"} · ${candidate.mmsi || (candidate.shipid ? `shipid ${candidate.shipid}` : "chưa có MMSI")}`;
        const item = button("", () => previewLookupCandidate({...candidate, preview_job_id: job.id}, true), "small job-candidate");
        item.append(node("div", "", label));
        const coords = position(candidate);
        if (coords) {
          const meta = node("div", "candidate-meta");
          meta.append(node("span", "coordinate", coords.map(n => n.toFixed(5)).join(", ")), ageNode(candidate));
          item.append(meta);
        } else if (candidate.position_error) {
          item.append(node("div", "candidate-err", `Chưa lấy được tọa độ: ${candidate.position_error}`));
        } else {
          item.append(node("div", "candidate-meta", "Chưa có tọa độ xem trước"));
        }
        const sourceText = positionSourceText(candidate.coordinate_source);
        if (sourceText) item.append(node("div", "candidate-meta", sourceText));
        card.append(item);
      }
    }
    if (job.kind === "lookup" && job.lookup_source === "openwaters") {
      card.append(button("Tìm trên MarineTraffic", () => lookup(criteriaFromJob(job), "marinetraffic"), "small"));
    }
    panel.append(card);
  }
}

function renderPanel() {
  const panel = $("sidebar-list");
  panel.replaceChildren();
  $("filter-bar").hidden = state.tab === "jobs";
  $("group-bar").hidden = state.tab === "jobs";
  updateFilterCounts();
  if (state.tab === "jobs") { renderJobs(panel); return; }
  const query = $("search").value.trim();
  const list = baseVessels().filter(matchesFilter);
  list.sort((a, b) => (Date.parse(b.position_read_at) || 0) - (Date.parse(a.position_read_at) || 0));
  $("list-count").textContent = `${list.length} tàu${query || state.filter !== "all" || state.group !== "all" ? " khớp" : ""}`;
  if (!list.length) panel.append(node("p", "empty", "Không tìm thấy tàu trong danh sách."));
  for (const vessel of list) {
    const failed = isFetchFailed(vessel);
    const missing = isSourceMissing(vessel);
    const cardClass = failed ? "ship failed" : missing ? "ship source-missing" : "ship";
    const card = button("", () => selectVessel(vessel.mmsi), cardClass);
    card.dataset.mmsi = vessel.mmsi;
    card.setAttribute("aria-pressed", vessel.mmsi === state.selected);
    const first = node("div", "row");
    const head = node("span", "ship-head");
    const dot = node("span", `dot ${failed ? "failed" : missing ? "unknown" : ageBand(signalAge(vessel.ais_position_epoch_ms))}`);
    dot.setAttribute("aria-hidden", "true");
    head.append(dot, node("strong", "ship-name", vesselName(vessel)));
    first.append(head, node("small", "", vessel.mmsi));
    const second = node("div", "row");
    const coords = position(vessel);
    second.append(node("small", "coordinate", coords ? coords.map(n => n.toFixed(4)).join(", ") : "Chưa có tọa độ"), ageNode(vessel));
    card.append(first, second, node("div", "ship-type", vesselTypeText(vessel)));
    if (failed) {
      card.append(node("div", "fetch-error", `Lỗi hệ thống: ${formatAttemptReason(vessel.latest_attempt_error)}`));
    } else if (missing) {
      card.append(node("div", "source-note", `MarineTraffic: ${formatAttemptReason(vessel.latest_attempt_error)}`));
    }
    panel.append(card);
  }
}

function updateHeaderCounts(vessels) {
  const total = vessels.length;
  const hasEpoch = vessels.filter(v => Number.isFinite(v.ais_position_epoch_ms)).length;
  const failedCount = vessels.filter(isFetchFailed).length;
  const missingCount = vessels.filter(isSourceMissing).length;
  $("tracked").textContent = `${total}`;
  $("ais-count").textContent = `${hasEpoch} / ${total}${failedCount ? ` · ${failedCount} lỗi` : ""}${missingCount ? ` · ${missingCount} chưa rõ từ MT` : ""}`;
}

let dataSignature;
let refreshing = false;
async function refresh() {
  if (refreshing) return;
  refreshing = true;
  try {
    const [vessels, runs, jobs] = await Promise.all([api("/api/vessels?all=1&view=ui"), api("/api/runs"), api("/api/jobs")]);
    updateHeaderCounts(vessels);
    const fullRun = runs.find(run => run.vessel_count === vessels.length);
    const run = fullRun || runs[0];
    $("last-run-label").textContent = fullRun ? "Lượt toàn danh sách" : "Lần thu thập cuối";
    $("last-run").textContent = run ? `${dateTime.format(new Date(run.collected_at))} · ${run.ok_count}/${run.vessel_count} tàu` : "Chưa có";
    $("server-status").textContent = `Kết nối server · ${clock.format(new Date())}`;
    const signature = JSON.stringify([vessels.map(({ais_age_hours, ...vessel}) => vessel), jobs]);
    if (signature !== dataSignature) {
      state.vessels = vessels;
      state.jobs = jobs;
      renderPanel(); renderMap(); renderSelection();
      if (!initialFitDone && map && map.getSource("vessels") && vessels.some(v => position(v) !== null)) {
        initialFitDone = true;
        fitMap();
      }
      dataSignature = signature;
    }
    if (state.pendingLookupJobId != null) {
      const pendingJob = jobs.find(job => String(job.id) === String(state.pendingLookupJobId));
      if (pendingJob?.status === "done") {
        state.pendingLookupJobId = null;
        if (Array.isArray(pendingJob.result) && pendingJob.result.length > 0) {
          const candidate = pendingJob.result.find(item => position(item) !== null) || pendingJob.result[0];
          previewLookupCandidate({...candidate, preview_job_id: pendingJob.id}, true);
        }
      } else if (pendingJob?.status === "error") {
        state.pendingLookupJobId = null;
      }
    }
  } catch {
    $("server-status").textContent = "Mất kết nối server · đang thử lại";
  } finally { refreshing = false; }
}

function addImportRow(vessel = {}) {
  if ($("import-fields").children.length >= 1000) return;
  const src = vessel && typeof vessel === "object" ? vessel : {};
  const row = node("div", "fields");
  for (const [key, label] of [["mmsi", "MMSI"], ["name", "Tên tàu"], ["shipid", "Shipid hoặc link MarineTraffic"]]) {
    const input = node("input");
    input.name = key;
    const raw = src[key];
    input.value = raw === null || raw === undefined ? "" : String(raw).trim();
    input.setAttribute("aria-label", label);
    if (key === "mmsi") input.inputMode = "numeric";
    row.append(input);
  }
  const group = node("select");
  group.name = "group";
  group.setAttribute("aria-label", "Nhóm tàu");
  for (const [value, text] of [["", "Tự động"], ...EDIT_GROUPS]) {
    const option = node("option", "", text);
    option.value = value;
    group.append(option);
  }
  const label = node("input");
  label.name = "label";
  label.maxLength = 60;
  label.placeholder = "Chỉ cho Others";
  label.setAttribute("aria-label", "Nhãn tự nhập cho nhóm Others");
  label.disabled = true;
  group.addEventListener("change", () => {
    label.disabled = group.value !== "other";
    if (label.disabled) label.value = "";
  });
  row.append(group, label);
  $("import-fields").append(row);
}

function invalidatePreview() {
  state.preview = false;
  $("preview-list").replaceChildren();
  $("save-import").disabled = true;
  $("save-and-crawl").disabled = true;
}

function openImport(vessel) {
  const src = vessel && typeof vessel === "object" ? {
    mmsi: vessel.mmsi == null ? "" : String(vessel.mmsi).trim(),
    name: vessel.name == null ? "" : String(vessel.name).trim(),
    shipid: vessel.shipid == null ? "" : String(vessel.shipid).trim(),
  } : {};
  state.importPreviewJobId = (vessel && position(vessel) && Number.isInteger(Number(vessel.preview_job_id)) && Number(vessel.preview_job_id) > 0) ? Number(vessel.preview_job_id) : null;
  $("import-fields").replaceChildren();
  addImportRow(src);
  addImportRow();
  $("import-csv").value = "";
  $("import-file").value = "";
  setImportMessage("");
  invalidatePreview();
  $("import-dialog").showModal();
}

function importData() {
  const rows = [...$("import-fields").children].map(row => Object.fromEntries(
    [...row.querySelectorAll("input,select")].map(input => [input.name, input.value.trim()]),
  )).filter(row => row.mmsi || row.name || row.shipid);
  return {rows, csv: $("import-csv").value};
}

async function preview() {
  const panel = $("preview-list");
  invalidatePreview();
  try {
    const {rows} = await api("/api/import/preview", importData());
    for (const row of rows) {
      const ident = [row.name, row.mmsi, row.shipid].filter(Boolean).join(" · ");
      const groupName = row.group ? (EDIT_GROUPS.find(([value]) => value === row.group) || [])[1] : "";
      const groupNote = groupName ? ` · Nhóm ${groupName}${row.label ? ` (${row.label})` : ""}` : "";
      const lookupNote = groupName && row.status === "lookup" ? " Nhóm sẽ chọn lại sau khi tra cứu." : "";
      panel.append(node("div", "preview-row", `${ident || `Dòng ${row.line}`}${groupNote} — ${row.error || "Sẵn sàng lưu"}${lookupNote}`));
    }
    const ready = rows.filter(row => row.status === "ready").length;
    const lookupCount = rows.filter(row => row.status === "lookup").length;
    setImportMessage(rows.length ? `${ready} sẵn sàng · ${lookupCount} cần tra cứu · ${rows.length - ready - lookupCount} bỏ qua` : "Chưa có dòng để nhập.");
    state.preview = ready + lookupCount > 0;
    $("save-import").disabled = !state.preview;
    $("save-and-crawl").disabled = !ready;
  } catch (error) { setImportMessage(error.message, true); }
}

async function saveImport(crawl) {
  if (!state.preview) return;
  state.preview = false;
  $("save-import").disabled = true;
  $("save-and-crawl").disabled = true;
  try {
    const payload = {...importData(), crawl};
    if (state.importPreviewJobId != null) payload.preview_job_id = state.importPreviewJobId;
    const res = await api("/api/import", payload);
    const {saved, jobs = []} = res;
    const tier1Ok = Number(res.tier1_ok) || 0;
    const tier1Lookups = Number(res.tier1_lookups) || 0;
    const tier1Fallback = Number(res.tier1_fallback) || 0;
    const hasTier1 = tier1Ok > 0 || tier1Lookups > 0 || tier1Fallback > 0;
    const tier2Jobs = typeof res.tier2_jobs === "number" ? res.tier2_jobs : jobs.length;
    const seededNote = res.seeded > 0 ? " Đã dùng luôn tọa độ xem trước (không cần cào lại)." : "";
    if (seededNote) setImportMessage(seededNote.trim());
    if (tier2Jobs > 0) wakeExtension();
    $("import-dialog").close();
    state.importPreviewJobId = null;
    state.previewCandidate = null;
    clearPreviewPin();
    setTab(tier2Jobs > 0 || tier1Lookups > 0 ? "jobs" : "all");
    let statusMsg = `Đã lưu ${saved.length} tàu.${seededNote}`;
    if (hasTier1) {
      const tier1Parts = [];
      if (tier1Ok > 0) tier1Parts.push(`${tier1Ok} cập nhật vị trí`);
      if (tier1Lookups > 0) tier1Parts.push(`${tier1Lookups} tra cứu`);
      if (tier1Fallback > 0) tier1Parts.push(`${tier1Fallback} chuyển sang Tier 2`);
      statusMsg += ` Tier 1 Open Waters: ${tier1Parts.join(", ")}.`;
      if (tier2Jobs > 0) statusMsg += ` Tier 2 MarineTraffic: ${tier2Jobs} yêu cầu gửi tới Chrome.`;
    } else if (jobs.length) {
      statusMsg += ` ${jobs.length} yêu cầu gửi tới Chrome.`;
    }
    setMessage(statusMsg);
    await refresh();
  } catch (error) { setImportMessage(error.message, true); }
}

function updateLookupState() {
  $("lookup").disabled = !$("search").value.trim() && !$("search-name").value.trim();
}
$("search").addEventListener("input", () => {
  updateLookupState();
  if (state.tab === "jobs") setTab("all");
  else renderPanel();
});
$("search-name").addEventListener("input", updateLookupState);
$("lookup").addEventListener("click", () => {
  const main = $("search").value.trim();
  const compareName = $("search-name").value.trim();
  if (/^\d{9}$/.test(main) && compareName) {
    lookup({name: compareName, mmsi: main});
  } else if (main && /^\d{9}$/.test(compareName)) {
    lookup({name: main, mmsi: compareName});
  } else if (main && compareName) {
    setMessage("Khi nhập 2 ô, hãy nhập MMSI 9 số ở ô trái và tên tàu đối chiếu ở ô phải.", true);
  } else if (compareName) {
    lookup({query: compareName});
  } else if (main) {
    lookup({query: main});
  }
});
document.querySelectorAll("[data-tab]").forEach(el => el.addEventListener("click", () => setTab(el.dataset.tab)));
document.querySelectorAll("[data-filter]").forEach(el => el.addEventListener("click", () => setFilter(el.dataset.filter)));
document.querySelectorAll("[data-group]").forEach(el => el.addEventListener("click", () => setGroup(el.dataset.group)));
$("open-import").addEventListener("click", () => openImport());
$("close-import").addEventListener("click", () => $("import-dialog").close());
$("add-row").addEventListener("click", () => addImportRow());
$("import-fields").addEventListener("input", () => {
  state.importPreviewJobId = null;
  invalidatePreview();
});
$("import-csv").addEventListener("input", () => {
  state.importPreviewJobId = null;
  invalidatePreview();
});
$("import-file").addEventListener("change", async event => {
  const file = event.target.files[0];
  if (!file) return;
  if (file.size > 1_000_000) { setImportMessage("Tệp CSV quá lớn.", true); return; }
  $("import-csv").value = await file.text();
  await preview();
});
$("preview-import").addEventListener("click", preview);
$("save-import").addEventListener("click", () => saveImport(false));
$("save-and-crawl").addEventListener("click", () => saveImport(true));
$("fit-map").addEventListener("click", fitMap);
$("style-switcher")?.addEventListener("click", event => {
  const btn = event.target.closest("[data-style]");
  if (!btn || btn.disabled) return;
  setMapStyle(btn.dataset.style);
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) { ageTick(); refresh(); }
});
initMap();
refresh();
setInterval(refresh, 10000);
setInterval(ageTick, 1000);
