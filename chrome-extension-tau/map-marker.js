// Hàm này chạy độc lập trong trang (MAIN). Chỉ dùng DOM và API công khai
// của Leaflet cho đúng dấu tàu đang hiển thị. Không đọc dữ liệu của tàu khác.
// Lưu ý: chrome.scripting chỉ chuyển thân hàm này vào trang, nên không gọi hàm ngoài.
function readVisibleMarker(shipid, blockMarkers, wantPanel = false) {
  const text = document.body?.innerText || "";
  const header = (document.title + "\n" + text.slice(0, 1500)).toLowerCase();
  if (blockMarkers.some(k => header.includes(k))) return {error: "blocked"};

  const urlId = location.pathname.match(/\/shipid:(\d+)(?:\/|$)/i)?.[1];
  if (urlId && urlId !== String(shipid)) return {error: "sai shipid tren ban do"};

  const root = document.getElementById("map_canvas");
  if (!root) return {error: "chua co ban do"};
  const matches = root.querySelectorAll('#ship' + shipid);
  if (matches.length === 0) return {error: "khong co dau tau tren ban do"};
  if (matches.length > 1) return {error: "co nhieu dau tau trung shipid"};
  const marker = matches[0];
  const icon = marker.closest(".leaflet-marker-icon");
  if (!icon || !root.contains(icon) || root.querySelector(".leaflet-zoom-anim"))
    return {error: "dau tau chua on dinh"};
  if (marker.checkVisibility && !marker.checkVisibility({visibilityProperty: true, opacityProperty: true}))
    return {error: "dau tau bi an"};

  const box = root.getBoundingClientRect();
  const rect = marker.getBoundingClientRect();
  const cx = rect.left + rect.width / 2, cy = rect.top + rect.height / 2;
  if (!(rect.width > 0 && rect.height > 0 && cx >= box.left && cx < box.right &&
        cy >= box.top && cy < box.bottom && cx >= 0 && cy >= 0 &&
        cx < innerWidth && cy < innerHeight))
    return {error: "dau tau ngoai vung ban do"};

  const map = window.mtMap;
  if (!map || map.getContainer?.() !== root || !map.eachLayer || !map.latLngToContainerPoint)
    return {error: "khong xac minh duoc ban do Leaflet"};

  // Không tìm tàu gần tâm nhất. Phải đúng phần tử DOM chứa #ship<shipid>.
  const layers = [];
  map.eachLayer(layer => {
    if (typeof layer.getLatLng === "function" && layer.getElement?.() === icon)
      layers.push(layer);
  });
  if (layers.length !== 1) return {error: "khong xac minh duoc lop dau tau"};
  const pos = layers[0].getLatLng();
  if (!pos || !Number.isFinite(pos.lat) || !Number.isFinite(pos.lng))
    return {error: "toa do khong hop le"};

  // Tọa độ địa lý của điểm neo giữ độ chính xác cả khi zoom thấp. Chỉ dùng
  // pixel để kiểm tra dấu đã vẽ đúng điểm, không đổi pixel thành tọa độ.
  const point = map.latLngToContainerPoint(pos);
  const x = (cx - box.left) * root.offsetWidth / box.width - root.clientLeft;
  const y = (cy - box.top) * root.offsetHeight / box.height - root.clientTop;
  if (!(Math.abs(point.x - x) <= 1.5 && Math.abs(point.y - y) <= 1.5))
    return {error: "diem neo chua khop tam dau tau"};

  const mmsi = text.match(/\bMMSI\s*:?\s*(\d{9})\b/i)?.[1] || null;
  // Tooltip của đúng dấu ưu tiên hơn thông tin AIS trong bảng tàu đang mở.
  const tooltip = layers[0].getTooltip?.()?.getElement?.()?.innerText || "";
  const panelAge = mmsi && /\blatest AIS information\b/i.test(text) &&
    text.match(/\bAIS\s+(?:terrestrial|satellite|roaming)\s+([^\n]+?\bago\b|just now)/i)?.[1];
  const ageLabel = tooltip.match(/position received\s*:\s*([^\n]+)/i)?.[1] || panelAge || null;
  // Bảng tàu công khai nằm trong shadow DOM mở nên body.innerText không thấy.
  // Khi được yêu cầu, trả chữ hiển thị của bảng (gộp khoảng trắng từng dòng, tối đa
  // 3000 ký tự) CHỈ để service worker tách trường (panel-fields.js, bỏ trường khóa).
  // Từ v2.6.1 chữ này không được đưa vào bản ghi JSON (đã bỏ panel_text).
  let panelText = null;
  if (wantPanel) {
    for (const host of document.querySelectorAll?.("div") || []) {
      const shadow = host.shadowRoot;
      if (!shadow?.querySelector("h1")) continue;
      const inner = [...shadow.children].filter(el => !/^(?:STYLE|LINK|SCRIPT)$/.test(el.tagName))
        .map(el => el.innerText || "").join("\n");
      if (/\bMMSI\s*:?\s*\d{9}\b/.test(inner)) {
        panelText = inner.split(/\r?\n/).map(line => line.replace(/\s+/g, " ").trim())
          .filter(Boolean).join("\n").slice(0, 3000);
        break;
      }
    }
  }
  return {shipid, mmsi, lat: pos.lat, lon: pos.lng, ageLabel, panelText};
}
