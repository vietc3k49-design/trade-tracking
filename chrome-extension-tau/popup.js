const stateEl = document.getElementById("state");
const REASON_LABELS = {
  storage_timeout: "hết hạn đọc/ghi bộ nhớ",
  tab_timeout: "hết hạn mở/đọc tab",
  blocked: "bị chặn truy cập",
  cancelled: "đã dừng theo yêu cầu",
  cleanup_error: "tab lô trước chưa đóng",
  download_timeout: "hết hạn tải file dự phòng",
  download_error: "lỗi tải file dự phòng",
};

function showWorkerError(err) {
  const detail = err?.message ? ` (${err.message})` : "";
  stateEl.textContent =
    `⚠ Không kết nối được tiến trình nền của tiện ích${detail}.\n` +
    "Thử tải lại tiện ích ở chrome://extensions rồi mở lại popup.";
}

function sendMessageSafe(msg, onReply) {
  chrome.runtime.sendMessage(msg, (response) => {
    if (chrome.runtime.lastError) {
      showWorkerError(chrome.runtime.lastError);
      return;
    }
    if (onReply) onReply(response);
  });
}

function render(s) {
  if (!s) { stateEl.textContent = "Chưa chạy chu kỳ nào."; return; }
  document.getElementById("museMode").checked = !!s.muse_trigger_mode;
  document.getElementById("test4").disabled = !!s.running;
  document.getElementById("all").disabled = !!s.running;
  const reasonText = s.status_reason
    ? `${REASON_LABELS[s.status_reason] || s.status_reason} (${s.status_reason})`
    : "";
  const recentErrLines = Array.isArray(s.recent_errors) && s.recent_errors.length
    ? "\n\nLỗi gần nhất:\n" + s.recent_errors.map((e) =>
        `• ${e.name || e.mmsi} (${e.mmsi}): ${e.error}`).join("\n")
    : "";
  stateEl.textContent =
    (s.running ? `Đang chạy: ${s.done || 0}/${s.total || "?"} tàu` +
      (s.current_vessel ? ` · tàu ${s.current_index || "?"}/${s.total || "?"}: ${s.current_vessel}` : "") + "\n" : "") +
    `Lần chạy cuối: ${s.last_run_at || s.started_at || "-"}\n` +
    `Ok: ${s.ok ?? "-"} · Lỗi: ${s.error ?? "-"}` +
    (s.source_blocked ? "\n⚠ Tạm dừng nhận lượt. Khi MarineTraffic truy cập lại bình thường, chạy test 4 tàu." :
      s.blocked ? "\n⚠ Bị Cloudflare chặn, đã dừng chu kỳ." : "") +
    (s.cancelled ? "\nĐã dừng theo yêu cầu." : "") +
    (reasonText ? `\nTrạng thái: ${reasonText}` : "") +
    (s.last_error ? `\nLỗi cuối: ${s.last_error}` : "") +
    (s.delivered ? `\nKết quả gửi: ${s.delivered === "server" ? "server local" : "file Downloads"}` : "") +
    `\nChế độ: ${s.muse_trigger_mode ? "Muse kích hoạt qua GitHub" : "nhận lịch 15 phút từ AIS Hub"}` +
    (s.last_trigger_run_id ? `\nTrigger cuối: ${s.last_trigger_run_id}` +
      (s.last_trigger_at ? ` (${s.last_trigger_at})` : "") : "") +
    (!s.running && s.samples?.length ? "\n\n" + s.samples.join("\n") : "") +
    recentErrLines;
}
function refresh() { sendMessageSafe({type: "status"}, render); }
document.getElementById("test4").onclick = () =>
  sendMessageSafe({type: "run", limit: 4}, refresh);
document.getElementById("all").onclick = () =>
  sendMessageSafe({type: "run", limit: 0}, refresh);
document.getElementById("stop").onclick = () =>
  sendMessageSafe({type: "stop"}, refresh);
document.getElementById("save").onclick = () =>
  chrome.storage.local.set({ingestToken: document.getElementById("token").value.trim()});
chrome.storage.local.get(["ingestToken"], (d) => {
  if (chrome.runtime.lastError || !d) return;
  if (d.ingestToken) document.getElementById("token").value = d.ingestToken;
});
refresh();
setInterval(refresh, 2000);

document.getElementById("saveGh").onclick = () =>
  chrome.storage.local.set({github_token: document.getElementById("ghToken").value.trim()});
document.getElementById("museMode").onchange = (e) =>
  sendMessageSafe({type: "setMode", museMode: e.target.checked}, refresh);
chrome.storage.local.get(["github_token"], (d) => {
  if (chrome.runtime.lastError || !d) return;
  if (d.github_token) document.getElementById("ghToken").value = d.github_token;
});
