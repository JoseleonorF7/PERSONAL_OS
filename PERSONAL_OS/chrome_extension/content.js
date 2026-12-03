(() => {
  const BRIDGE = "http://127.0.0.1:8765";

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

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
    if (learnedSel) {
      const el = document.querySelector(learnedSel);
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
      if (/pregunta|ask|message|mensaje|chat|buscar|search|prompt|escribe/.test(hint)) score += 50;
      if (rect.top > window.innerHeight * 0.35) score += 20; // Típico chat abajo
      if (score > bestScore) {
        bestScore = score;
        best = el;
      }
    }
    return best;
  }

  function findSubmitButton(learnedSel, inputEl) {
    if (learnedSel) {
      const btn = document.querySelector(learnedSel);
      if (isVisible(btn) && !btn.disabled) return btn;
    }
    const buttons = Array.from(document.querySelectorAll('button, [role="button"]')).filter(isVisible);
    for (const btn of buttons) {
      const txt = `${btn.getAttribute("aria-label") || ""} ${btn.getAttribute("data-testid") || ""} ${btn.innerText || ""}`.toLowerCase();
      if (/send|enviar|submit|preguntar|buscar/.test(txt) && !btn.disabled) {
        return btn;
      }
    }
    if (inputEl && inputEl.form) {
      const sub = inputEl.form.querySelector('button[type="submit"], input[type="submit"]');
      if (isVisible(sub)) return sub;
    }
    return null;
  }

  function typeText(el, text) {
    el.focus();
    if (el.tagName === "TEXTAREA" || el.tagName === "INPUT") {
      const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
      if (setter) setter.call(el, text);
      else el.value = text;
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
      return;
    }
    // Compatible con ProseMirror (ChatGPT) y Quill/Lit (Gemini/Claude)
    const sel = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(el);
    sel.removeAllRanges();
    sel.addRange(range);
    const ok = document.execCommand("insertText", false, text);
    if (!ok) {
      el.innerText = text;
      el.dispatchEvent(new InputEvent("input", { bubbles: true, data: text, inputType: "insertText" }));
    }
  }

  function pressEnter(el) {
    for (const type of ["keydown", "keypress", "keyup"]) {
      el.dispatchEvent(new KeyboardEvent(type, { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true }));
    }
  }

  function getMainText() {
    const root = document.querySelector("main") || document.body;
    return (root?.innerText || "").trim();
  }

  function extractNewAnswer(baselineText, promptText) {
    // 1. Intentar bloques específicos de respuesta de IA si existen
    const msgNodes = Array.from(
      document.querySelectorAll('[data-message-author-role="assistant"], message-content, .markdown, article')
    ).filter(isVisible);

    if (msgNodes.length > 0) {
      const last = msgNodes[msgNodes.length - 1].innerText.trim();
      if (last && last !== promptText && !baselineText.includes(last.slice(0, 80))) {
        return last;
      }
    }
    // 2. Fallback universal por diferencia respecto al estado previo (funciona en cualquier web)
    const now = getMainText();
    if (now.length > baselineText.length) {
      const idx = now.indexOf(promptText);
      let slice = idx >= 0 ? now.slice(idx + promptText.length) : now.slice(baselineText.length);
      return slice.trim();
    }
    return now.slice(-2200);
  }

  async function waitForStableAnswer(baselineText, promptText, maxWaitMs = 35000) {
    const start = Date.now();
    let lastText = "";
    let stableTicks = 0;
    let sawGrowth = false;

    while (Date.now() - start < maxWaitMs) {
      await sleep(600);
      const current = extractNewAnswer(baselineText, promptText);
      const isGenerating = Boolean(
        document.querySelector('button[aria-label*="Stop"], button[aria-label*="Detener"], [data-testid*="stop"]')
      );

      if (current.length > 15 && current !== promptText) {
        sawGrowth = true;
      }
      if (sawGrowth && !isGenerating && current === lastText) {
        stableTicks += 1;
        if (stableTicks >= 3) {
          return current;
        }
      } else {
        stableTicks = 0;
      }
      lastText = current;
    }
    return lastText || getMainText().slice(0, 1800);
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
      // Esperar breve hidratación de SPAs (ChatGPT/Gemini)
      let inputEl = null;
      for (let i = 0; i < 12; i++) {
        inputEl = findChatInput(task.learned_selectors?.input_selector);
        if (inputEl || task.mode === "read_page") break;
        await sleep(450);
      }

      if (task.mode === "read_page") {
        await sleep(1200);
        await fetch(`${BRIDGE}/result`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ task_id: task.task_id, ok: true, domain, answer_text: getMainText().slice(0, 3000) }),
        });
        return;
      }

      if (task.mode === "web_act" || !inputEl) {
        const domRes = await fetch(`${BRIDGE}/plan_dom`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ goal: task.goal, elements: buildDomMap() }),
        }).then((r) => r.json());

        if (domRes.ok && domRes.plan) {
          const targetEl = document.querySelector(`[data-pos-id="${domRes.plan.element_id}"]`);
          if (targetEl) {
            if (domRes.plan.action === "click") {
              targetEl.click();
              await sleep(1500);
              await fetch(`${BRIDGE}/result`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                  task_id: task.task_id,
                  ok: true,
                  domain,
                  answer_text: getMainText().slice(0, 2500),
                  learned_selectors: { action_selector: buildSelector(targetEl) },
                }),
              });
              return;
            }
            if (domRes.plan.action === "type_submit") {
              inputEl = targetEl;
            }
          }
        }
      }

      if (!inputEl) {
        await fetch(`${BRIDGE}/result`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ task_id: task.task_id, ok: false, domain, error: "No se encontró campo de texto en la página." }),
        });
        return;
      }

      const baseline = getMainText();
      typeText(inputEl, task.prompt);
      await sleep(350);

      const submitBtn = findSubmitButton(task.learned_selectors?.submit_selector, inputEl);
      if (submitBtn) {
        if (task.mode === "web_act") {
        sessionStorage.setItem("pos_after_nav", JSON.stringify({ task_id: task.task_id }));
        }
        submitBtn.click();
      } else {
        pressEnter(inputEl);
      }
      sessionStorage.removeItem("pos_after_nav");
      const answer = await waitForStableAnswer(baseline, task.prompt);
      await fetch(`${BRIDGE}/result`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          task_id: task.task_id,
          ok: true,
          domain,
          answer_text: answer,
          learned_selectors: {
            input_selector: buildSelector(inputEl),
            submit_selector: submitBtn ? buildSelector(submitBtn) : "",
          },
        }),
      });
    } catch (err) {
      await fetch(`${BRIDGE}/result`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task_id: task.task_id, ok: false, domain, error: String(err) }),
      });
    }
  }

    async function checkPending() {
    const afterNavRaw = sessionStorage.getItem("pos_after_nav");
    if (afterNavRaw) {
      sessionStorage.removeItem("pos_after_nav");
      try {
        const navTask = JSON.parse(afterNavRaw);
        await sleep(1100);
        await fetch(`${BRIDGE}/result`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            task_id: navTask.task_id,
            ok: true,
            domain: location.hostname.replace(/^www\./, ""),
            answer_text: getMainText().slice(0, 3000),
          }),
        });
        return;
      } catch {}
    }
    // ... resto igual ...
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        const resp = await fetch(`${BRIDGE}/pending?url=${encodeURIComponent(location.href)}`);
        if (!resp.ok) return;
        const data = await resp.json();
        if (data?.task) {
          await runTask(data.task);
          return;
        }
      } catch {
        return; // PERSONAL_OS no está abierto -> salir sin gastar recursos
      }
      await sleep(600);
    }
  }

  checkPending();
})();