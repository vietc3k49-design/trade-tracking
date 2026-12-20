// Nhãn loại tàu hiển thị công khai trên MarineTraffic (ví dụ "Bulk Carrier").
// Chỉ giữ nguyên văn nhãn; việc gom nhóm do server làm.
function cleanVesselType(raw) {
  if (typeof raw !== "string") return null;
  const text = raw.replace(/\s+/g, " ").trim();
  if (text.length < 2 || text.length > 60) return null;
  if (!/^[A-Za-z][A-Za-z0-9 \/&().,'+-]*$/.test(text)) return null;
  if (/\b(?:upgrade|unlock)\b/i.test(text)) return null;
  return text;
}

// Phần đầu bảng tàu trên bản đồ có dạng: tên, nhãn loại tàu, rồi dòng IMO/MMSI.
// Chỉ nhận nhãn khi MMSI trong bảng khớp đúng tàu đang đọc.
function parsePanelVesselType(panelText, mmsi) {
  if (typeof panelText !== "string" || !mmsi) return null;
  const lines = panelText.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
  const idLine = lines.findIndex(line => /^(?:IMO|MMSI)\b/i.test(line));
  if (idLine !== 2) return null;
  const panelMmsi = lines.slice(idLine, idLine + 4)
    .map(line => line.match(/\bMMSI\s*:?\s*(\d{9})\b/i)?.[1]).find(Boolean);
  if (panelMmsi !== String(mmsi)) return null;
  return cleanVesselType(lines[1]);
}
