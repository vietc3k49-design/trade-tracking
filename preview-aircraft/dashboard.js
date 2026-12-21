"use strict";

const $ = (id) => document.getElementById(id);
const dateTime = new Intl.DateTimeFormat("vi-VN", {dateStyle: "short", timeStyle: "medium"});
const fmtNumber = new Intl.NumberFormat("vi-VN", {maximumFractionDigits: 1});
const labels = {live: "Có vị trí mới", last_seen: "Lần cuối thấy", unknown: "Chưa có dữ liệu"};
const RADIANS = Math.PI / 180;
const EARTH_RADIUS_M = 6371008.8;
const METRES_PER_SECOND_PER_KNOT = 1852 / 3600;
const CORRECTION_MS = 850;
const TURN_MS = 400;
const markers = new Map();
const rows = new Map();
let snapshot = null;
let connected = true;
let selected = null;
let hovered = null;
let map = null;
let callout = null;
let calloutAircraft = null;
let styles = {};
let fitted = false;
let animationFrame = null;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function rasterStyle(tiles, tileSize, attribution) {
  return {
    version: 8,
    sources: {basemap: {type: "raster", tiles: [tiles], tileSize, attribution, maxzoom: 19}},
    layers: [{id: "basemap-layer", type: "raster", source: "basemap"}],
  };
}

function buildStyles(token) {
  const result = {
    esri: rasterStyle(
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      256, "Tiles © Esri — Esri, Maxar, Earthstar Geographics",
    ),
  };
  if (token) {
    const ids = {satellite: "satellite-v9", "satellite-streets": "satellite-streets-v12", dark: "dark-v11", light: "light-v11"};
    for (const [key, id] of Object.entries(ids)) {
      const tiles = `https://api.mapbox.com/styles/v1/mapbox/${id}/tiles/512/{z}/{x}/{y}@2x?access_token=${encodeURIComponent(token)}`;
      result[key] = rasterStyle(tiles, 512, "© Mapbox © OpenStreetMap");
    }
  }
  return result;
}

async function getJson(path) {
  const response = await fetch(path, {cache: "no-store", signal: AbortSignal.timeout(4000)});
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

function ageText(epoch) {
  if (!Number.isFinite(epoch)) return "—";
  const age = Math.max(0, Math.floor(Date.now() / 1000 - epoch));
  if (age < 60) return `${age} giây trước`;
  if (age < 3600) return `${Math.floor(age / 60)} phút trước`;
  if (age < 86400) return `${Math.floor(age / 3600)} giờ trước`;
  return `${Math.floor(age / 86400)} ngày trước`;
}

function formatTime(epoch) {
  return Number.isFinite(epoch) ? dateTime.format(new Date(epoch * 1000)) : "—";
}

function hasPosition(aircraft) {
  return Number.isFinite(aircraft.lat) && Number.isFinite(aircraft.lon);
}

function displayStatus(aircraft, now = Date.now() / 1000) {
  if (aircraft.status === "live" && (!connected || now - aircraft.position_at >= snapshot.fresh_seconds)) {
    return "last_seen";
  }
  return aircraft.status;
}

function orientation(aircraft) {
  if (Number.isFinite(aircraft.true_heading)) return {angle: aircraft.true_heading, label: "Hướng mũi (Bắc thật)"};
  if (Number.isFinite(aircraft.track)) return {angle: aircraft.track, label: "Hướng di chuyển"};
  return null;
}

function normalizeBearing(value) {
  return ((value % 360) + 360) % 360;
}

function shortestTurn(from, to) {
  return normalizeBearing(to - from + 180) - 180;
}

function estimatePosition(aircraft, now, interval, status) {
  const seconds = now - aircraft.position_at;
  if (status !== "live" || aircraft.flight_status === "landed" || aircraft.ground !== false
      || !Number.isFinite(aircraft.track) || !Number.isFinite(aircraft.speed_kt) || aircraft.speed_kt <= 0
      || !Number.isFinite(seconds) || seconds <= 0 || seconds >= interval) return null;
  const distance = aircraft.speed_kt * METRES_PER_SECOND_PER_KNOT * seconds / EARTH_RADIUS_M;
  const bearing = aircraft.track * RADIANS;
  const lat = aircraft.lat * RADIANS;
  const dstLat = Math.asin(Math.max(-1, Math.min(1,
    Math.sin(lat) * Math.cos(distance) + Math.cos(lat) * Math.sin(distance) * Math.cos(bearing),
  )));
  const lonChange = Math.atan2(Math.sin(bearing) * Math.sin(distance) * Math.cos(lat),
    Math.cos(distance) - Math.sin(lat) * Math.sin(dstLat));
  return [normalizeBearing(aircraft.lon + lonChange / RADIANS + 180) - 180, dstLat / RADIANS];
}

function rowStatus(aircraft, status) {
  if (status !== "live" && aircraft.flight_status === "landed") {
    const place = aircraft.landing_airport || aircraft.destination;
    const ageEpoch = Number.isFinite(aircraft.landed_at_epoch) ? aircraft.landed_at_epoch : aircraft.position_at;
    const age = Number.isFinite(ageEpoch) ? ageText(ageEpoch) : null;
    if (place && age) return `Đỗ ${place} · ${age}`;
    if (place) return `Đã hạ cánh · ${place}`;
    if (age) return `Đã hạ cánh · ${age}`;
    return "Đã hạ cánh";
  }
  if (status === "unknown") return labels.unknown;
  if (status === "last_seen") {
    return `${labels.last_seen} · ${ageText(aircraft.seen_at ?? aircraft.position_at)}`;
  }
  if (aircraft.ground === true) return "Trên mặt đất";
  if (aircraft.ground === false) return "Đang bay";
  return labels.live;
}

function appearance(aircraft, status) {
  if (status !== "live" && aircraft.flight_status === "landed") return "ground";
  if (aircraft.ground === true) return "ground";
  if (status === "last_seen") return "stale";
  if (status === "live" && aircraft.ground === false) return "airborne";
  return "unknown";
}

function sourceBadgeInfo(aircraft, status) {
  if (status === "live" && aircraft.position_source === "adsb.fi") {
    return {label: "adsb.fi", kind: "primary"};
  }
  if (status === "live" && aircraft.position_source === "Flightradar24") {
    return {label: "FR24 live", kind: "fallback"};
  }
  if (status !== "live" && aircraft.flight_status === "landed") {
    if (aircraft.position_source === "adsb.lol" || aircraft.landing_source === "adsb.lol") {
      return {label: "adsb.lol", kind: "landed"};
    }
    if (aircraft.position_source === "adsb.fi") {
      return {label: "adsb.fi", kind: "landed"};
    }
    if (aircraft.position_kind === "airport") {
      return {label: "Sân bay", kind: "landed"};
    }
    return {label: "FR24", kind: "landed"};
  }
  if (status !== "live" && aircraft.position_source === "Flightradar24") {
    return {label: "FR24", kind: "fallback"};
  }
  return null;
}

function renderFleet() {
  $("fleet-heading").textContent = `${snapshot.aircraft.length} máy bay Việt Nam`;
  const counts = {live: 0, last_seen: 0, unknown: 0};
  for (const aircraft of snapshot.aircraft) {
    if (!rows.has(aircraft.icao)) {
      const item = element("li");
      const button = element("button", "fleet-row");
      button.type = "button";
      button.addEventListener("click", () => selectAircraft(aircraft.icao, true));
      button.addEventListener("mouseenter", () => previewAircraft(aircraft.icao));
      button.addEventListener("mouseleave", () => previewAircraft(null));
      const dot = element("span", "dot");
      dot.setAttribute("aria-hidden", "true");
      const identity = element("span", "identity");
      const registration = element("strong", "", aircraft.registration);
      const airline = element("span", "subline", aircraft.airline);
      const sourceTag = element("span", "source-tag");
      sourceTag.hidden = true;
      airline.append(sourceTag);
      const status = element("span", "row-status");
      identity.append(registration, airline);
      button.append(dot, identity, status);
      item.append(button);
      $("fleet").append(item);
      rows.set(aircraft.icao, {button, dot, status, sourceTag});
    }
    const row = rows.get(aircraft.icao);
    const status = displayStatus(aircraft);
    counts[status]++;
    row.button.setAttribute("aria-pressed", String(selected === aircraft.icao));
    row.button.dataset.preview = String(hovered === aircraft.icao);
    row.dot.dataset.appearance = appearance(aircraft, status);
    row.status.dataset.appearance = appearance(aircraft, status);
    row.status.textContent = rowStatus(aircraft, status);
    const badge = sourceBadgeInfo(aircraft, status);
    row.sourceTag.hidden = !badge;
    if (badge) {
      row.sourceTag.textContent = badge.label;
      row.sourceTag.dataset.kind = badge.kind;
    } else {
      row.sourceTag.textContent = "";
      delete row.sourceTag.dataset.kind;
    }
  }
  $("counts").textContent = `${counts.live} có vị trí mới · ${counts.last_seen} lần cuối thấy · ${counts.unknown} chưa có dữ liệu`;
}

function renderFeed() {
  const status = $("feed-status");
  if (!connected) {
    status.dataset.state = "local_error";
    status.textContent = "Mất kết nối server demo";
    $("next-poll").textContent = "";
    return;
  }
  if (!snapshot) return;
  $("flyitaly-source").hidden = !snapshot.aircraft.some((aircraft) => aircraft.position_source === "FlyItalyADSB");
  status.dataset.state = snapshot.feed_status;
  status.textContent = snapshot.feed_status === "ok"
    ? `${snapshot.source} · ${formatTime(snapshot.last_success_at)}`
    : snapshot.message;
  const seconds = Math.max(0, Math.ceil(snapshot.next_poll_at - Date.now() / 1000));
  $("next-poll").textContent = seconds ? `Lượt tới ${seconds} giây` : "Đang chờ cập nhật";
}

function renderDetails() {
  const details = $("details");
  const aircraft = snapshot.aircraft.find((item) => item.icao === (hovered ?? selected));
  details.hidden = !aircraft;
  if (!aircraft) return;
  const status = displayStatus(aircraft);
  details.dataset.mode = aircraft.icao === selected ? "selected" : "hover";
  if (details.dataset.aircraft !== aircraft.icao) {
    const header = element("div", "details-head");
    const title = element("div");
    title.append(element("h2"), element("p", "subline", `${aircraft.airline} · ICAO ${aircraft.icao.toUpperCase()}`));
    const close = element("button", "", "×");
    close.type = "button";
    close.setAttribute("aria-label", "Đóng thông tin máy bay");
    close.addEventListener("click", () => selectAircraft(null, false));
    header.append(title, close);
    const signal = element("p", "detail-signal");
    const metrics = element("div", "detail-metrics");
    const altitude = element("div");
    const speed = element("div");
    altitude.append(element("span", "", "Độ cao"), element("strong"));
    speed.append(element("span", "", "Tốc độ mặt đất"), element("strong"));
    metrics.append(altitude, speed);
    details.replaceChildren(header, signal, metrics, element("dl"));
    details.dataset.aircraft = aircraft.icao;
  }
  const heading = aircraft.flight && aircraft.flight !== aircraft.registration
    ? `${aircraft.flight} · ${aircraft.registration}` : aircraft.registration;
  details.querySelector("h2").textContent = heading;
  details.querySelector("button").hidden = details.dataset.mode === "hover";
  const signal = details.querySelector(".detail-signal");
  signal.dataset.appearance = appearance(aircraft, status);
  signal.textContent = rowStatus(aircraft, status);
  const isLanded = status !== "live" && aircraft.flight_status === "landed";
  const [altitude, speed] = details.querySelectorAll(".detail-metrics strong");
  altitude.textContent = (aircraft.ground === true || isLanded) ? "Mặt đất" : Number.isFinite(aircraft.altitude_ft)
    ? `${fmtNumber.format(aircraft.altitude_ft)} ft` : "—";
  speed.textContent = isLanded ? "0 kt" : Number.isFinite(aircraft.speed_kt)
    ? `${fmtNumber.format(aircraft.speed_kt)} kt` : "—";
  const lastMode = aircraft.ground === true ? "Trên mặt đất" : aircraft.ground === false ? "Trên không" : "Chưa rõ";
  const data = [];
  if (hasPosition(aircraft)) {
    const direction = orientation(aircraft);
    const projected = estimatePosition(aircraft, Date.now() / 1000, snapshot.fresh_seconds, status);
    const positionSource = aircraft.position_source ?? "adsb.fi";
    const positionKind = aircraft.position_kind;
    const fromHistory = positionKind === "history"
      || (positionKind == null && positionSource === "adsb.lol");
    let sourceLabel;
    if (positionKind === "landing" && positionSource === "adsb.lol") {
      sourceLabel = "adsb.lol (đọc 1 lần khi hạ cánh)";
    } else if (positionKind === "airport") {
      sourceLabel = `Vị trí sân bay hạ cánh${aircraft.landing_airport ? ` (${aircraft.landing_airport})` : ""}`;
    } else if (fromHistory) {
      sourceLabel = `Lịch sử ${positionSource}`;
    } else if (positionSource === "adsb.fi") {
      sourceLabel = "adsb.fi (chính · 15s)";
    } else if (positionSource === "Flightradar24") {
      sourceLabel = "Flightradar24 (dự phòng · 30s)";
    } else {
      sourceLabel = positionSource;
    }
    const hideSeenAt = fromHistory || positionKind === "landing" || positionKind === "airport";
    data.push(
      ["Dấu trên bản đồ", projected ? "Vị trí ước tính" : "Vị trí đã ghi nhận"],
      ["Nguồn vị trí", sourceLabel],
      [direction?.label ?? "Hướng", direction ? `${fmtNumber.format(direction.angle)}°` : "Chưa rõ hướng"],
      ["Tọa độ đo được", `${aircraft.lat.toFixed(5)}, ${aircraft.lon.toFixed(5)}`],
      ["Lúc ghi vị trí", formatTime(aircraft.position_at)],
      ["Khi ghi vị trí", lastMode],
    );
    if (!hideSeenAt) data.push(["Lần cuối nhận tin", formatTime(aircraft.seen_at)]);
    if (!trailGeoJson(aircraft.trail).features.length) data.push(["Vệt bay", "Chưa đủ điểm đã ghi nhận"]);
  } else {
    data.push(["Vị trí", "Demo chưa ghi nhận vị trí của máy bay này."]);
  }
  if (isLanded) {
    data.push(["Trạng thái bay", "Đã hạ cánh"]);
    const parkingPlace = aircraft.landing_place || aircraft.landing_airport || aircraft.destination;
    if (parkingPlace) {
      data.push(["Địa điểm đỗ", parkingPlace]);
    }
    if (Number.isFinite(aircraft.landed_at_epoch)) {
      data.push(["Thời gian hạ cánh", `${formatTime(aircraft.landed_at_epoch)} (${ageText(aircraft.landed_at_epoch)})`]);
    } else if (aircraft.landed_at) {
      data.push(["Thời gian hạ cánh", aircraft.landed_at]);
    }
  } else if (status === "live" && aircraft.ground === false) {
    data.push(["Trạng thái bay", "Đang bay"]);
  }
  if (aircraft.origin || aircraft.destination) {
    const route = aircraft.origin && aircraft.destination
      ? `${aircraft.origin} → ${aircraft.destination}`
      : (aircraft.origin || aircraft.destination);
    data.push(["Chặng gần nhất", route]);
  }
  if (isLanded) {
    const landingSourceNames = {
      "adsb.lol": "adsb.lol (1 lần)",
      "adsb.fi": "adsb.fi",
      "Flightradar24": "Flightradar24",
    };
    const rawLandingSource = aircraft.landing_source
      || (aircraft.position_source === "adsb.lol" ? "adsb.lol"
        : aircraft.position_source === "adsb.fi" ? "adsb.fi" : "Flightradar24");
    data.push(["Nguồn hạ cánh", landingSourceNames[rawLandingSource] ?? rawLandingSource]);
  }
  details.querySelector("dl").replaceChildren(...data.flatMap(([label, value]) => [element("dt", "", label), element("dd", "", value)]));
}

function trailGeoJson(trail = []) {
  const lines = [];
  let segment = [];
  let previous = null;
  for (const point of trail) {
    if (previous && (point[2] - previous[2] > 120 || Math.abs(point[0] - previous[0]) > 180)) {
      if (segment.length > 1) lines.push(segment);
      segment = [];
    }
    segment.push(point.slice(0, 2));
    previous = point;
  }
  if (segment.length > 1) lines.push(segment);
  return {
    type: "FeatureCollection",
    features: lines.map((coordinates) => ({type: "Feature", geometry: {type: "LineString", coordinates}, properties: {}})),
  };
}

function renderTrails() {
  const inspected = hovered ?? selected;
  const features = snapshot.aircraft.flatMap((aircraft) => trailGeoJson(aircraft.trail).features.map((feature) => ({
    ...feature,
    properties: {focus: aircraft.icao === inspected, appearance: appearance(aircraft, displayStatus(aircraft))},
  })));
  map.getSource("aircraft-trail")?.setData({type: "FeatureCollection", features});
}

function renderCallout(aircraft) {
  const entry = aircraft && markers.get(aircraft.icao);
  if (!entry) {
    callout?.remove();
    calloutAircraft = null;
    return;
  }
  if (!callout) {
    callout = new mapboxgl.Popup({className: "aircraft-callout", closeButton: false, closeOnClick: false,
      focusAfterOpen: false, anchor: "bottom", offset: 21});
  }
  const label = aircraft.flight || aircraft.registration;
  if (calloutAircraft !== aircraft.icao || callout.getElement()?.textContent !== label) {
    callout.setText(label);
  }
  callout.setLngLat(entry.position);
  if (!callout.isOpen()) callout.addTo(map);
  calloutAircraft = aircraft.icao;
}

function drawMarkers(frameTime) {
  animationFrame = null;
  const now = Date.now() / 1000;
  let animate = false;
  for (const entry of markers.values()) {
    const {marker, pin, aircraft} = entry;
    const status = displayStatus(aircraft, now);
    const estimated = estimatePosition(aircraft, now, snapshot.fresh_seconds, status);
    let position = estimated ?? [aircraft.lon, aircraft.lat];
    if (status === "live" && entry.correction) {
      const progress = Math.min(1, Math.max(0, (frameTime - entry.correction.started) / CORRECTION_MS));
      const weight = (1 - progress) ** 3;
      position = [normalizeBearing(position[0] + weight * entry.correction.lon + 180) - 180,
        Math.max(-90, Math.min(90, position[1] + weight * entry.correction.lat))];
      if (progress === 1) entry.correction = null;
    } else {
      entry.correction = null;
    }

    if (entry.position[0] !== position[0] || entry.position[1] !== position[1]) {
      entry.position = position;
      marker.setLngLat(position);
      if (aircraft.icao === calloutAircraft) callout.setLngLat(position);
    }
    if (entry.direction) {
      const progress = Math.min(1, Math.max(0, (frameTime - entry.turnStarted) / TURN_MS));
      const angle = normalizeBearing(entry.turnFrom + shortestTurn(entry.turnFrom, entry.direction.angle) * progress);
      if (angle !== entry.angle) {
        marker.setRotation(angle);
        entry.angle = angle;
      }
      animate ||= progress < 1;
    }
    pin.dataset.appearance = appearance(aircraft, status);
    pin.dataset.position = estimated || entry.correction ? "estimated" : "measured";
    animate ||= Boolean(estimated || entry.correction);
  }
  if (animate) animationFrame = requestAnimationFrame(drawMarkers);
}

function renderMap() {
  if (!map || !snapshot) return;
  const positioned = snapshot.aircraft.filter(hasPosition);
  const now = Date.now() / 1000;
  const frameTime = performance.now();
  for (const aircraft of positioned) {
    const status = displayStatus(aircraft, now);
    const direction = orientation(aircraft);
    const position = estimatePosition(aircraft, now, snapshot.fresh_seconds, status) ?? [aircraft.lon, aircraft.lat];
    if (!markers.has(aircraft.icao)) {
      const pin = element("button", "plane-pin");
      pin.type = "button";
      const icon = element("span", "plane-icon");
      icon.setAttribute("aria-hidden", "true");
      pin.append(icon);
      pin.addEventListener("click", () => selectAircraft(aircraft.icao, false));
      pin.addEventListener("mouseenter", () => previewAircraft(aircraft.icao));
      pin.addEventListener("mouseleave", () => previewAircraft(null));
      const angle = direction?.angle ?? 0;
      const marker = new mapboxgl.Marker({element: pin, rotationAlignment: "map", pitchAlignment: "viewport", rotation: angle})
        .setLngLat(position).addTo(map);
      markers.set(aircraft.icao, {marker, pin, position, aircraft, direction, angle, turnFrom: angle, turnStarted: frameTime - TURN_MS});
    }
    const entry = markers.get(aircraft.icao);
    const {pin} = entry;
    if (entry.aircraft.position_at !== aircraft.position_at) {
      entry.correction = null;
      if (status === "live" && aircraft.ground === false && entry.aircraft.ground === false
          && now - entry.aircraft.position_at < snapshot.fresh_seconds + 5) {
        const lon = shortestTurn(position[0], entry.position[0]);
        const lat = entry.position[1] - position[1];
        if (Math.hypot(lon * Math.cos(position[1] * RADIANS), lat) < 0.18) {
          entry.correction = {lon, lat, started: frameTime};
        }
      }
    }
    if (entry.direction?.angle !== direction?.angle) {
      entry.turnFrom = entry.direction ? entry.angle : direction?.angle ?? 0;
      entry.turnStarted = frameTime;
    }
    entry.aircraft = aircraft;
    entry.direction = direction;
    pin.dataset.appearance = appearance(aircraft, status);
    pin.dataset.orientation = direction ? "known" : "unknown";
    const heading = direction ? `${direction.label} ${fmtNumber.format(direction.angle)}°` : "Chưa rõ hướng";
    pin.title = `${aircraft.registration} · ${rowStatus(aircraft, status)} · ${heading}`;
    pin.setAttribute("aria-label", pin.title);
    pin.setAttribute("aria-pressed", String(selected === aircraft.icao));
    pin.dataset.preview = String(hovered === aircraft.icao);
  }
  if (animationFrame === null && positioned.length) animationFrame = requestAnimationFrame(drawMarkers);
  renderTrails();
  renderCallout(positioned.find((aircraft) => aircraft.icao === (hovered ?? selected)));
  $("fit-map").disabled = positioned.length === 0;
  if (!fitted && positioned.length) fitMap();
}

function fitMap() {
  if (!map || !snapshot) return;
  const positions = snapshot.aircraft.filter(hasPosition);
  if (!positions.length) return;
  fitted = true;
  const reference = positions[0].lon;
  const bounds = new mapboxgl.LngLatBounds();
  for (const aircraft of positions) {
    const longitude = reference + shortestTurn(reference, aircraft.lon);
    bounds.extend([longitude, aircraft.lat]);
  }
  const panel = $("fleet").closest(".sidebar");
  const sideBySide = panel && getComputedStyle(panel).position === "absolute";
  const padding = sideBySide ? {left: panel.clientWidth + 40, top: 62, right: 62, bottom: 62} : 62;
  map.fitBounds(bounds, {padding, maxZoom: 8, duration: 500, retainPadding: false});
}

function previewAircraft(icao) {
  if (hovered === icao) return;
  hovered = icao;
  renderFleet();
  renderDetails();
  renderMap();
}

function selectAircraft(icao, focus) {
  selected = icao;
  renderFleet();
  renderDetails();
  renderMap();
  const aircraft = snapshot.aircraft.find((item) => item.icao === icao);
  if (focus && map && aircraft && hasPosition(aircraft)) {
    const center = markers.get(icao)?.position ?? [aircraft.lon, aircraft.lat];
    map.easeTo({center, zoom: Math.max(map.getZoom(), 7), duration: 450});
  }
}

function setMapError(message) {
  $("map-error").textContent = message;
  $("map-error").hidden = !message;
}

async function initMap() {
  if (!window.mapboxgl?.supported()) {
    $("map-style").disabled = true;
    setMapError("Không tải được bản đồ. Danh sách máy bay vẫn cập nhật.");
    return;
  }
  let token = "";
  try {
    token = (await getJson("/api/map-config")).mapbox_token;
  } catch (_) {}
  styles = buildStyles(token);
  const switcher = $("map-style");
  for (const option of switcher.options) option.disabled = !styles[option.value];
  switcher.value = token ? "dark" : "esri";
  if (token) mapboxgl.accessToken = token;
  try {
    map = new mapboxgl.Map({container: "map", style: styles[switcher.value], center: [108, 16], zoom: 4.4, maxZoom: 19});
  } catch (_) {
    switcher.disabled = true;
    setMapError("Không khởi tạo được bản đồ. Danh sách máy bay vẫn cập nhật.");
    return;
  }
  map.addControl(new mapboxgl.NavigationControl(), "top-right");
  map.addControl(new mapboxgl.ScaleControl({unit: "metric"}), "bottom-left");
  const cursorLat = $("cursor-lat");
  const cursorLon = $("cursor-lon");
  $("cursor-coordinates").hidden = false;
  map.on("mousemove", ({lngLat}) => {
    const wrapped = lngLat.wrap();
    const latitude = wrapped.lat.toFixed(5);
    const longitude = wrapped.lng.toFixed(5);
    if (cursorLat.textContent !== latitude) cursorLat.textContent = latitude;
    if (cursorLon.textContent !== longitude) cursorLon.textContent = longitude;
  });
  map.getCanvasContainer().addEventListener("mouseleave", () => {
    cursorLat.textContent = "—";
    cursorLon.textContent = "—";
  });
  map.on("style.load", () => {
    map.addSource("aircraft-trail", {type: "geojson", data: trailGeoJson()});
    const stale = ["==", ["get", "appearance"], "stale"];
    const trailColor = ["match", ["get", "appearance"], "airborne", "#ffd260", "ground", "#71e6ab", "#cbd3db"];
    const trailLayout = {"line-cap": "round", "line-join": "round"};
    map.addLayer({id: "aircraft-trail-overview", type: "line", source: "aircraft-trail", layout: trailLayout,
      paint: {"line-color": trailColor, "line-opacity": ["case", stale, 0.16, 0.36], "line-width": 1.4}});
    map.addLayer({id: "aircraft-trail-focus-outline", type: "line", source: "aircraft-trail", layout: trailLayout,
      filter: ["==", ["get", "focus"], true],
      paint: {"line-color": "#0a1520", "line-opacity": 0.65, "line-width": 4.6}});
    map.addLayer({id: "aircraft-trail-focus", type: "line", source: "aircraft-trail", layout: trailLayout,
      filter: ["==", ["get", "focus"], true],
      paint: {"line-color": trailColor, "line-opacity": ["case", stale, 0.53, 0.96], "line-width": 2.5}});
    renderMap();
  });
  map.on("error", (event) => {
    if (event.sourceId !== "basemap" || ![401, 403, 429].includes(event.error?.status) || switcher.value === "esri") return;
    const failed = switcher.options[switcher.selectedIndex];
    failed.disabled = true;
    switcher.value = "esri";
    map.setStyle(styles.esri, {diff: false});
    setMapError("Lớp nền Mapbox tạm thời không khả dụng. Đang dùng Esri vệ tinh.");
  });
  switcher.addEventListener("change", () => {
    setMapError("");
    map.setStyle(styles[switcher.value], {diff: false});
  });
  $("fit-map").addEventListener("click", fitMap);
}

async function refresh() {
  try {
    snapshot = await getJson("/api/aircraft");
    connected = true;
  } catch (_) {
    connected = false;
  }
  renderFeed();
  if (snapshot) {
    renderFleet();
    renderDetails();
    renderMap();
  }
  setTimeout(refresh, 3000);
}

refresh();
initMap();
setInterval(renderFeed, 1000);
