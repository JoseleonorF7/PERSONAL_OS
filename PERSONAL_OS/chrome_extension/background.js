const BRIDGE = "http://127.0.0.1:8765";

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg?.type === "POS_POLL") {
    const tabId = sender?.tab?.id || "";
    fetch(`${BRIDGE}/pending?url=${encodeURIComponent(msg.url || "")}&tab_id=${tabId}`)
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

let backoffMs = 1000;

async function listenCommands() {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 14000); // Python responde a los 10s

  try {
    const r = await fetch(`${BRIDGE}/events`, { signal: controller.signal });
    clearTimeout(timer);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const data = await r.json();
    backoffMs = 1000;

    const cmd = data?.cmd;
    if (cmd) {
      if (cmd.action === "close_tab" && cmd.tab_id) {
        chrome.tabs.remove(cmd.tab_id, () => void chrome.runtime.lastError);
      } else if (cmd.action === "close_window" && cmd.tab_id) {
        chrome.tabs.get(cmd.tab_id, (tab) => {
          if (!chrome.runtime.lastError && tab?.windowId) {
            chrome.windows.remove(tab.windowId, () => void chrome.runtime.lastError);
          }
        });
      }
    }
  } catch {
    clearTimeout(timer);
    backoffMs = Math.min(backoffMs * 2, 15000);
  } finally {
    setTimeout(listenCommands, backoffMs);
  }
}

listenCommands();