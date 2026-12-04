(() => {
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const sendBg = (msg) =>
    new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage(msg, (resp) => {
          if (chrome.runtime.lastError) resolve(null);
          else resolve(resp);
        });
      } catch {
        resolve(null);
      }
    });

  function isVisible(el) {
    if (!el) return false;
    const st = getComputedStyle(el);
    if (st.display === "none" || st.visibility === "hidden" || st.opacity === "0") return false;
    const rect = el.getBoundingClientRect();
    return rect.width > 10 && rect.height > 10;
  }

  function buildSelector(el) {
    if (!el || el.nodeType !== 1) return "";
    if (el.id && !/^\d/.test(el.id)) return `#${CSS.escape(el.id)}`;
    const testId = el.getAttribute("data-testid");
    if (testId) return `[data-testid="${CSS.escape(testId)}"]`;
    const aria = el.getAttribute("aria-label");
    if (aria && aria.length < 60) return `${el.tagName.toLowerCase()}[aria-label="${CSS.escape(aria)}"]`;
    const role = el.getAttribute("role");
    if (role) return `${el.tagName.toLowerCase()}[role="${CSS.escape(role)}"]`;
    const name = el.getAttribute("name");
    if (name) return `${el.tagName.toLowerCase()}[name="${CSS.escape(name)}"]`;
    return el.tagName.toLowerCase();
  }

  function findChatInput(learnedSel) {
    const knownSelectors = [
      learnedSel,
      "#prompt-textarea",
      'rich-textarea [contenteditable="true"]',
      'div.ql-editor[contenteditable="true"]',
      'div[contenteditable="true"][role="textbox"]',
      'textarea[placeholder]',
    ].filter(Boolean);

    for (const sel of knownSelectors) {
      const el = document.querySelector(sel);
      if (isVisible(el)) return el;
    }

    const candidates = Array.from(
      document.querySelectorAll('textarea, [contenteditable="true"], [role="textbox"], input[type="search"], input[type="text"], input:not([type])')
    ).filter(isVisible);

    let best = null;
    let bestScore = -1;
    for (const el of candidates) {
      const rect = el.getBoundingClientRect();
      const hint = `${el.placeholder || ""} ${el.getAttribute("aria-label") || ""} ${el.id || ""}`.toLowerCase();
      let score = rect.width * 0.05;
      if (el.getAttribute("contenteditable") === "true" || el.tagName === "TEXTAREA") score += 40;
      if (el.getAttribute("role") === "textbox") score += 30;
      if (/pregunta|ask|message|mensaje|chat|buscar|search|prompt|escribe|gemini|chatgpt/.test(hint)) score += 50;
      if (rect.top > window.innerHeight * 0.35) score += 20;
      if (score > bestScore) {
        bestScore = score;
        best = el;
      }
    }
    return best;
  }

  function findSubmitButton(learnedSel, inputEl) {
    const known = [
      learnedSel,
      'button[data-testid="send-button"]',
      'button.send-button',
      'button[aria-label*="Enviar"]',
      'button[aria-label*="Send"]',
    ].filter(Boolean);

    for (const sel of known) {
      const btn = document.querySelector(sel);
      if (isVisible(btn) && !btn.disabled && btn.getAttribute("aria-disabled") !== "true") {
        return btn;
      }
    }
    const buttons = Array.from(document.querySelectorAll('button, [role="button"]')).filter(isVisible);
    for (const btn of buttons) {
      const txt = `${btn.getAttribute("aria-label") || ""} ${btn.getAttribute("data-testid") || ""} ${btn.innerText || ""}`.toLowerCase();
      if (/send|enviar|submit|preguntar|buscar/.test(txt) && !btn.disabled && btn.getAttribute("aria-disabled") !== "true") {
        return btn;
      }
    }
    if (inputEl && inputEl.form) {
      const sub = inputEl.form.querySelector('button[type="submit"], input[type="submit"]');
      if (isVisible(sub)) return sub;
    }
    return null;
  }

  function readInputValue(el) {
    if (!el) return "";
    if (el.tagName === "TEXTAREA" || el.tagName === "INPUT") return el.value || "";
    return (el.innerText || el.textContent || "").trim();
  }

  async function typeText(el, text) {
    el.focus();
    el.click();
    await sleep(120);

    if (el.tagName === "TEXTAREA" || el.tagName === "INPUT") {
      const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
      if (setter) setter.call(el, text);
      else el.value = text;
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
      return;
    }

    // Método 1: Paste sintético (muy fiable en ProseMirror/ChatGPT y Quill/Gemini)
    try {
      const dt = new DataTransfer();
      dt.setData("text/plain", text);
      const pasteEv = new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData: dt });
      el.dispatchEvent(pasteEv);
      await sleep(150);
    } catch {}

    if (readInputValue(el).includes(text.slice(0, 12))) return;

    // Método 2: execCommand insertText
    const sel = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(el);
    sel.removeAllRanges();
    sel.addRange(range);
    document.execCommand("insertText", false, text);
    await sleep(120);

    if (readInputValue(el).includes(text.slice(0, 12))) return;

    // Método 3: fallback DOM directo
    el.innerText = text;
    el.dispatchEvent(new InputEvent("input", { bubbles: true, data: text, inputType: "insertText" }));
  }

  function pressEnter(el) {
    for (const type of ["keydown", "keypress", "keyup"]) {
      el.dispatchEvent(new KeyboardEvent(type, { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true }));
    }
  }

  function extractCodeBlocks(rootEl) {
    const scope = rootEl || document;
    const blocks = [];
    const seen = new Set();
    const codeEls = scope.querySelectorAll("pre code, code-block code");
    for (const el of codeEls) {
      const code = (el.textContent || "").replace(/\u00a0/g, " ").trim();
      if (code.length < 10 || seen.has(code)) continue;
      seen.add(code);
      const cls = el.className || "";
      const langMatch = cls.match(/language-([a-zA-Z0-9_+-]+)/);
      blocks.push({
        lang: langMatch ? langMatch[1].toLowerCase() : "",
        code,
      });
    }
    return blocks;
  }
  function getMainText() {
    const root = document.querySelector("main") || document.body;
    return (root?.innerText || "").trim();
  }

  function getAssistantNodes() {
    return Array.from(
      document.querySelectorAll(
        '[data-message-author-role="assistant"], model-response, message-content, .markdown.prose'
      )
    ).filter(isVisible);
  }

  async function waitForRealAnswer(baselineNodesCount, baselineText, promptText, maxWaitMs = 40000) {
    const start = Date.now();
    let lastText = "";
    let stableTicks = 0;

    while (Date.now() - start < maxWaitMs) {
      await sleep(700);

      const nodes = getAssistantNodes();
      let candidate = "";

      if (nodes.length > baselineNodesCount) {
        candidate = (nodes[nodes.length - 1].innerText || "").trim();
      } else {
        const now = getMainText();
        if (now.length > baselineText.length + Math.min(promptText.length, 40) + 35) {
          const idx = now.lastIndexOf(promptText.slice(0, 30));
          candidate = (idx >= 0 ? now.slice(idx + promptText.length) : now.slice(baselineText.length)).trim();
        }
      }

      const isGenerating = Boolean(
        document.querySelector(
          'button[aria-label*="Stop"], button[aria-label*="Detener"], button[data-testid="stop-button"], .stop-icon'
        )
      );

      if (candidate.length >= 25 && candidate !== promptText) {
        if (!isGenerating && candidate === lastText) {
          stableTicks += 1;
          if (stableTicks >= 3) {
            const lastNode = nodes.length ? nodes[nodes.length - 1] : document;
            return { ok: true, text: candidate, code_blocks: extractCodeBlocks(lastNode) };

          }
        } else {
          stableTicks = 0;
        }
        lastText = candidate;
      }
    }

    if (lastText && lastText.length >= 25) {
      return { ok: true, text: lastText };
    }
    return { ok: false, text: "", error: "No apareció una respuesta nueva de la IA (revisa si la sesión está iniciada)." };
  }

  function buildDomMap() {
    const els = Array.from(document.querySelectorAll('a, button, input, textarea, [contenteditable="true"], [role="button"], [role="textbox"]'))
      .filter(isVisible)
      .slice(0, 25);
    return els.map((el, i) => {
      const id = `e${i}`;
      el.setAttribute("data-pos-id", id);
      return {
        id,
        tag: el.tagName.toLowerCase(),
        role: el.getAttribute("role") || "",
        text: (el.innerText || el.placeholder || el.getAttribute("aria-label") || "").trim().slice(0, 40),
      };
    });
  }

  async function runTask(task) {
    const domain = location.hostname.replace(/^www\./, "");
    try {
      let inputEl = null;
      for (let i = 0; i < 14; i++) {
        inputEl = findChatInput(task.learned_selectors?.input_selector);
        if (inputEl || task.mode === "read_page") break;
        await sleep(500);
      }

      if (task.mode === "read_page") {
        await sleep(1200);
        await sendBg({
          type: "POS_RESULT",
          payload: { task_id: task.task_id, ok: true, domain, answer_text: getMainText().slice(0, 3000),code_blocks: ans.code_blocks || extractCodeBlocks(document), },
        });
        return;
      }

      if (task.mode === "web_act" && !inputEl) {
        const domRes = await sendBg({
          type: "POS_PLAN_DOM",
          payload: { goal: task.goal, elements: buildDomMap() },
        });
        if (domRes?.ok && domRes.plan) {
          const targetEl = document.querySelector(`[data-pos-id="${domRes.plan.element_id}"]`);
          if (targetEl) {
            if (domRes.plan.action === "click") {
              sessionStorage.setItem("pos_after_nav", JSON.stringify({ task_id: task.task_id }));
              targetEl.click();
              await sleep(1800);
              sessionStorage.removeItem("pos_after_nav");
              await sendBg({
                type: "POS_RESULT",
                payload: {
                  task_id: task.task_id,
                  ok: true,
                  domain,
                  answer_text: getMainText().slice(0, 2500),
                  learned_selectors: { action_selector: buildSelector(targetEl) },
                  code_blocks: ans.code_blocks || extractCodeBlocks(document),
                },
              });
              return;
            }
            if (domRes.plan.action === "type_submit") inputEl = targetEl;
          }
        }
      }

      if (!inputEl) {
        await sendBg({
          type: "POS_RESULT",
          payload: { task_id: task.task_id, ok: false, domain, error: "No se encontró el cuadro de chat/búsqueda." },
        });
        return;
      }

      const baselineNodesCount = getAssistantNodes().length;
      const baselineText = getMainText();

      await typeText(inputEl, task.prompt);
      await sleep(450);

      if (!readInputValue(inputEl)) {
        await sendBg({
          type: "POS_RESULT",
          payload: { task_id: task.task_id, ok: false, domain, error: "No se pudo escribir en el cuadro de texto." },
        });
        return;
      }

      if (task.mode === "web_act") {
        sessionStorage.setItem("pos_after_nav", JSON.stringify({ task_id: task.task_id }));
      }

      const submitBtn = findSubmitButton(task.learned_selectors?.submit_selector, inputEl);
      if (submitBtn) {
        submitBtn.click();
      } else {
        pressEnter(inputEl);
      }

      const ans = await waitForRealAnswer(baselineNodesCount, baselineText, task.prompt);
      sessionStorage.removeItem("pos_after_nav");

      await sendBg({
        type: "POS_RESULT",
        payload: {
          task_id: task.task_id,
          ok: ans.ok,
          domain,
          answer_text: ans.text,
          error: ans.error || "",
          learned_selectors: ans.ok
            ? {
                input_selector: buildSelector(inputEl),
                submit_selector: submitBtn ? buildSelector(submitBtn) : "",
              }
            : null,
        },
      });
    } catch (err) {
      sessionStorage.removeItem("pos_after_nav");
      await sendBg({
        type: "POS_RESULT",
        payload: { task_id: task.task_id, ok: false, domain, error: String(err) },
      });
    }
  }

  async function checkPending() {
    const afterNavRaw = sessionStorage.getItem("pos_after_nav");
    if (afterNavRaw) {
      sessionStorage.removeItem("pos_after_nav");
      try {
        const navTask = JSON.parse(afterNavRaw);
        await sleep(1200);
        await sendBg({
          type: "POS_RESULT",
          payload: {
            task_id: navTask.task_id,
            ok: true,
            domain: location.hostname.replace(/^www\./, ""),
            answer_text: getMainText().slice(0, 3000),
          },
        });
        return;
      } catch {}
    }

    for (let attempt = 0; attempt < 4; attempt++) {
      const res = await sendBg({ type: "POS_POLL", url: location.href });
      if (!res || !res.ok) return;
      if (res.task) {
        await runTask(res.task);
        return;
      }
      await sleep(500);
    }
  }

  checkPending();
})();