const BRIDGE = "http://127.0.0.1:8765";

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg?.type === "POS_POLL") {
    fetch(`${BRIDGE}/pending?url=${encodeURIComponent(msg.url || "")}`)
      .then((r) => (r.ok ? r.json() : { task: null }))
      .then((data) => sendResponse({ ok: true, task: data?.task || null }))
      .catch(() => sendResponse({ ok: false, task: null }));
    return true;
  }

  if (msg?.type === "POS_PLAN_DOM") {
    fetch(`${BRIDGE}/plan_dom`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(msg.payload || {}),
    })
      .then((r) => r.json())
      .then((data) => sendResponse(data))
      .catch(() => sendResponse({ ok: false }));
    return true;
  }

  if (msg?.type === "POS_RESULT") {
    const payload = { ...(msg.payload || {}), tab_id: sender?.tab?.id || null };
    fetch(`${BRIDGE}/result`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
      .then(() => sendResponse({ ok: true }))
      .catch(() => sendResponse({ ok: false }));
    return true;
  }
});