(() => {
  if (window.__aisWakeBridgeLoaded) return;
  window.__aisWakeBridgeLoaded = true;
  window.addEventListener("message", (event) => {
    if (event.source !== window) return;
    if (event.origin !== "http://127.0.0.1:8770") return;
    if (!event.data || event.data.type !== "ais-wake") return;
    if (!chrome?.runtime?.id) return;
    try {
      chrome.runtime.sendMessage({type: "poll_now"}, () => {
        void chrome.runtime.lastError;
      });
    } catch (_) {}
  });
})();
