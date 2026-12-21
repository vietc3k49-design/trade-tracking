const stateEl = document.getElementById("state");
const serverUrlEl = document.getElementById("serverUrl");
const enabledEl = document.getElementById("enabled");
let settingsDirty = false;

serverUrlEl.addEventListener("input", () => { settingsDirty = true; });
enabledEl.addEventListener("change", () => { settingsDirty = true; });

function showWorkerError(err) {
  const detail = err?.message ? ` (${err.message})` : "";
  stateEl.textContent =
    `⚠ Không kết nối được tiến trình nền của tiện ích${detail}.\n` +
    "Thử tải lại tiện ích ở chrome://extensions rồi mở lại popup.";
}
function sendMessageSafe(msg, onReply) {
  chrome.runtime.sendMessage(msg, (response) => {
    if (chrome.runtime.lastError) { showWorkerError(chrome.runtime.lastError); return; }
    if (onReply) onReply(response);
  });
}
function render(s) {
  if (!s) { stateEl.textContent = "Chưa chạy chu kỳ nào."; return; }
  document.getElementById("testOne").disabled = !!s.running;
  document.getElementById("runNow").disabled = !!s.running;
  if (!settingsDirty && document.activeElement?.id !== "serverUrl")
    serverUrlEl.value = s.server || "";
  if (!settingsDirty)
    enabledEl.checked = s.enabled !== false;
  stateEl.textContent =
    (s.running ? `Đang chạy: ${s.done || 0}/${s.total || "?"} máy\n` : "") +
    (!s.running && s.idle_note ? `Chờ: ${s.idle_note}${s.last_poll_at ? ` (${s.last_poll_at})` : ""}\n` : "") +
    `Lần chạy cuối: ${s.last_run_at || s.started_at || "-"}\n` +
    `Ok: ${s.ok ?? "-"} · Lỗi: ${s.error ?? "-"}` +
    (s.blocked ? "\n⚠ Bị chặn truy cập, đã dừng chu kỳ." : "") +
    (s.cancelled ? "\nĐã dừng theo yêu cầu." : "") +
    (s.occluded_hint ? "\nLưu ý: Cửa sổ Chrome đang bị che nên FR24 chưa dựng bản đồ live (hãy để Chrome lộ một phần để đọc tọa độ đang bay; đọc lịch sử hạ cánh vẫn hoạt động bình thường)." : "") +
    (s.last_error ? `\nLỗi gửi kết quả: ${s.last_error}` : "") +
    (s.delivered ? `\nKết quả gửi: ${s.delivered === "server" ? "server local" : s.delivered === "downloads" ? "file Downloads" : "chưa gửi được tới server"}` : "") +
    (!s.running && s.samples?.length ? "\n\n" + s.samples.join("\n") : "");
}
function refresh() { sendMessageSafe({type: "status"}, render); }

document.getElementById("testOne").onclick = () => {
  const raw = document.getElementById("testInput").value.trim().toUpperCase();
  if (!raw) { stateEl.textContent = "Nhập callsign hoặc registration trước đã."; return; }
  const aircraft = /^[0-9A-F]{6}$/.test(raw)
    ? {icao_hex: raw}
    : raw.includes("-") ? {registration: raw} : {callsign: raw};
  sendMessageSafe({type: "test_one", aircraft}, refresh);
};
document.getElementById("runNow").onclick = () =>
  sendMessageSafe({type: "run_now"}, refresh);
document.getElementById("stop").onclick = () =>
  sendMessageSafe({type: "stop"}, refresh);
document.getElementById("save").onclick = () =>
  sendMessageSafe({type: "save_settings",
    server_url: serverUrlEl.value.trim(),
    enabled: enabledEl.checked}, () => {
      settingsDirty = false;
      refresh();
    });
refresh();
setInterval(refresh, 2000);
