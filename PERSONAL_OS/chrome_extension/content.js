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

  const isChatGPTHost = () => location.hostname.includes("chatgpt.com");

  function isVisible(el) {
    if (!el) return false;
    const st = getComputedStyle(el);
    if (st.display === "none" || st.visibility === "hidden" || st.opacity === "0") return false;
    const rect = el.getBoundingClientRect();
    return rect.width > 10 && rect.height > 10;
  }

  function checkLoggedOut() {
    if (!isChatGPTHost()) return null;
    const loginBtn = document.querySelector('button[data-testid="login-button"], a[href*="/auth/login"]');
    if (loginBtn && isVisible(loginBtn) && !findChatInput("")) {
      return { ok: false, error: "ChatGPT requiere iniciar sesión en este perfil." };
    }
    return null;
  }

  function extractCodeBlocks(rootEl) {
    const scope = rootEl || document;
    const blocks = [];
    const seen = new Set();
    const codeEls = scope.querySelectorAll("pre code, code-block code");
    for (const el of codeEls) {
      const code = (el.textContent || "").replace(/\u00a0/g, " ").trim();
      if (!code || seen.has(code)) continue;
      seen.add(code);
      const cls = el.className || "";
      const langMatch = cls.match(/language-([a-zA-Z0-9_+-]+)/i);
      blocks.push({
        lang: langMatch ? langMatch[1].toLowerCase() : "",
        code,
      });
    }
    return blocks;
  }

  function getChatGPTAssistantMessages() {
    const assistantNodes = Array.from(
      document.querySelectorAll('[data-message-author-role="assistant"]')
    );

    const messages = [];
    for (const node of assistantNodes) {
      const contentEl = node.querySelector('.markdown, .prose, [class*="markdown"]') || node;
      let rawText = (contentEl.innerText || contentEl.textContent || "").trim();

      // Quitar cabeceras/pie si cayó al nodo padre
      rawText = rawText
        .replace(/^(?:ChatGPT\s+(?:dijo|said)\s*:?\s*)/i, "")
        .replace(/^(?:Pensar|Think|Thinking|Pensando)\s*$/gim, "")
        .replace(/^Thought for \d+ seconds?\s*$/gim, "")
        .trim();

      if (!rawText) continue;

      messages.push({
        text: rawText,
        codeBlocks: extractCodeBlocks(contentEl),
      });
    }

    // Respaldo si ChatGPT cambió el atributo data-message-author-role
    if (!messages.length) {
      const mdNodes = Array.from(document.querySelectorAll(".markdown.prose, main .markdown")).filter(isVisible);
      for (const md of mdNodes) {
        const txt = (md.innerText || md.textContent || "").trim();
        if (txt) messages.push({ text: txt, codeBlocks: extractCodeBlocks(md) });
      }
    }
    return messages;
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
      'div.ProseMirror[contenteditable="true"]',
      'rich-textarea [contenteditable="true"]',
      'div.ql-editor[contenteditable="true"]',
      'div[contenteditable="true"][role="textbox"]',
      "textarea[placeholder]",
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
      if (/pregunta|ask|message|mensaje|chat|buscar|search|prompt|escribe|gemini|chatgpt|grok/.test(hint)) score += 50;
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
      "#composer-submit-button",
      'button[data-testid="send-button"]',
      "button.send-button",
      'button[aria-label*="Enviar" i]',
      'button[aria-label*="Send" i]',
    ].filter(Boolean);

    for (const sel of known) {
      const btn = document.querySelector(sel);
      if (isVisible(btn) && !btn.disabled && btn.getAttribute("aria-disabled") !== "true") {
        return btn;
      }
    }
    if (isChatGPTHost()) return null;
    const buttons = Array.from(document.querySelectorAll('button, [role="button"]')).filter(isVisible);
    for (const btn of buttons) {
      const txt = `${btn.getAttribute("aria-label") || ""} ${btn.getAttribute("data-testid") || ""} ${btn.innerText || ""}`.toLowerCase();
      if (/send|enviar|submit|preguntar|buscar/.test(txt) && !btn.disabled && btn.getAttribute("aria-disabled") !== "true") {
        return btn;
      }
    }
    if (inputEl && inputEl.form) {
      const sub = inputEl.form.querySelector('button[type="submit"], input[type="submit"]');
      if (isVisible(sub) && !sub.disabled) return sub;
    }
    return null;
  }

  function waitForCondition(checkFn, timeoutMs = 25000) {
    const immediate = checkFn();
    if (immediate) return Promise.resolve(immediate);

    return new Promise((resolve) => {
      let done = false;
      const finish = (val) => {
        if (done) return;
        done = true;
        observer.disconnect();
        clearTimeout(timer);
        clearInterval(poller);
        resolve(val);
      };

      const observer = new MutationObserver(() => {
        const res = checkFn();
        if (res) finish(res);
      });
      observer.observe(document.documentElement || document.body, {
        childList: true,
        subtree: true,
        attributes: true,
      });

      const poller = setInterval(() => {
        const res = checkFn();
        if (res) finish(res);
      }, 300);

      const timer = setTimeout(() => finish(null), timeoutMs);
    });
  }

  function waitForPageReady(idleMs = 400, maxWaitMs = 4500) {
    return new Promise((resolve) => {
      let settled = false;
      let idleTimer = null;

      const finish = () => {
        if (settled) return;
        settled = true;
        observer.disconnect();
        clearTimeout(idleTimer);
        clearTimeout(maxTimer);
        resolve();
      };

      const resetIdle = () => {
        clearTimeout(idleTimer);
        if (document.readyState === "complete") {
          idleTimer = setTimeout(finish, idleMs);
        }
      };

      const observer = new MutationObserver(resetIdle);
      observer.observe(document.documentElement || document.body, {
        childList: true,
        subtree: true,
      });

      if (document.readyState === "complete") {
        resetIdle();
      } else {
        window.addEventListener("load", resetIdle, { once: true });
      }
      const maxTimer = setTimeout(finish, maxWaitMs);
    });
  }

  function readInputValue(el) {
    if (!el) return "";
    if (el.tagName === "TEXTAREA" || el.tagName === "INPUT") return el.value || "";
    return (el.innerText || el.textContent || "").trim();
  }

  async function typeText(el, text) {
    el.focus();
    el.click();
    await sleep(150);

    if (el.tagName === "TEXTAREA" || el.tagName === "INPUT") {
      const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
      if (setter) setter.call(el, text);
      else el.value = text;
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
      return;
    }

    // ProseMirror (#prompt-textarea) & Gemini rich-textarea: selectAll + insertText primero
    const sel = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(el);
    sel.removeAllRanges();
    sel.addRange(range);
    document.execCommand("insertText", false, text);
    el.dispatchEvent(new InputEvent("input", { bubbles: true, data: text, inputType: "insertText" }));
    await sleep(150);

    if (readInputValue(el).includes(text.slice(0, 12))) return;

    try {
      const dt = new DataTransfer();
      dt.setData("text/plain", text);
      el.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData: dt }));
      await sleep(150);
    } catch {}

    if (readInputValue(el).includes(text.slice(0, 12))) return;

    el.innerText = text;
    el.dispatchEvent(new InputEvent("input", { bubbles: true, data: text, inputType: "insertText" }));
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

  function getAssistantNodes() {
    return Array.from(
      document.querySelectorAll("model-response, message-content, .markdown.prose")
    ).filter(isVisible);
  }

  function getChatGPTUserCount() {
    return document.querySelectorAll('[data-message-author-role="user"]').length;
  }

  function isAiGenerating() {
    if (isChatGPTHost()) {
      return Boolean(
        document.querySelector(
          'button[data-testid="stop-button"], button[aria-label*="Stop streaming" i], button[aria-label*="Detener" i]'
        )
      );
    }
    return Boolean(
      document.querySelector(
        'button[data-testid="stop-button"], button[aria-label*="Stop" i], button[aria-label*="Detener" i], mat-icon[fonticon="stop"], .stop-icon'
      )
    );
  }

  async function waitForRealAnswer(
    baselineNodesCount,
    baselineText,
    baselineUserCount,
    inputEl,
    promptText,
    maxWaitMs = 42000
  ) {
    const isCGPT = isChatGPTHost();
    const start = Date.now();
    let lastText = "";
    let lastCodeBlocks = [];
    let stableTicks = 0;
    let sawGenerating = false;
    let retriedSubmit = false;

    while (Date.now() - start < maxWaitMs) {
      await sleep(400);
      const elapsed = Date.now() - start;
      const generating = isAiGenerating();
      if (generating) sawGenerating = true;

      if (isCGPT) {
        const msgs = getChatGPTAssistantMessages();
        const userSent = getChatGPTUserCount() > baselineUserCount || msgs.length > baselineNodesCount;

        if (!userSent && elapsed > 3500 && !retriedSubmit) {
          retriedSubmit = true;
          const retryBtn = findSubmitButton("", inputEl);
          if (retryBtn) retryBtn.click();
          else if (inputEl) pressEnter(inputEl);
          continue;
        }
        if (!userSent && elapsed > 8500) {
          return {
            ok: false,
            text: "",
            code_blocks: [],
            error: "ChatGPT no envió el prompt automáticamente en este perfil.",
            debug: {
              url: location.href,
              inputAfter: readInputValue(inputEl).slice(0, 40),
              hasSendBtn: Boolean(findSubmitButton("", inputEl)),
              userCount: getChatGPTUserCount(),
              asstDom: document.querySelectorAll('[data-message-author-role="assistant"]').length,
            },
          };
        }

        if (msgs.length > baselineNodesCount) {
          const latest = msgs[msgs.length - 1];
          const candidate = latest.text;
          if (candidate.length >= 15 && candidate !== promptText) {
            if (!generating && candidate === lastText) {
              stableTicks += 1;
              if (stableTicks >= (sawGenerating ? 2 : 3)) {
                return { ok: true, text: candidate, code_blocks: latest.codeBlocks };
              }
            } else {
              stableTicks = 0;
            }
            lastText = candidate;
            lastCodeBlocks = latest.codeBlocks;
          }
        }
        continue;
      }

      // Gemini / Grok / otros sitios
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

      if (candidate.length >= 25 && candidate !== promptText) {
        if (!generating && candidate === lastText) {
          stableTicks += 1;
          if (stableTicks >= (sawGenerating ? 1 : 2)) {
            const lastNode = nodes.length ? nodes[nodes.length - 1] : document;
            return { ok: true, text: candidate, code_blocks: extractCodeBlocks(lastNode) };
          }
        } else {
          stableTicks = 0;
        }
        lastText = candidate;
      }
    }

    if (lastText && lastText.length >= 15) {
      if (isCGPT) {
        return { ok: true, text: lastText, code_blocks: lastCodeBlocks };
      }
      const nodes = getAssistantNodes();
      const lastNode = nodes.length ? nodes[nodes.length - 1] : document;
      return { ok: true, text: lastText, code_blocks: extractCodeBlocks(lastNode) };
    }
    return {
      ok: false,
      text: "",
      code_blocks: [],
      error: "No apareció una respuesta nueva de la IA (revisa si la sesión está iniciada).",
      debug: {
        isCGPT,
        userCount: isCGPT ? getChatGPTUserCount() : -1,
        asstDom: document.querySelectorAll('[data-message-author-role="assistant"]').length,
        mdDom: document.querySelectorAll('.markdown, .prose').length,
        generating: sawGenerating,
      },
    };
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
    const tTask0 = performance.now();
    const domain = location.hostname.replace(/^www\./, "");

    let t_input_s = 0;
    let t_ai_s = 0;
    let submitInfo = "enter";

    const buildDebug = (extra = {}) => ({
        ver: "v3",
        t_input_s,
        t_ai_s,
        ...extra,
    });

    try {
        if (task.mode === "read_page") {
            await waitForPageReady(550, 10000);

            await sendBg({
                type: "POS_RESULT",
                payload: {
                    task_id: task.task_id,
                    ok: true,
                    domain,
                    answer_text: getMainText().slice(0, 3000),
                    code_blocks: extractCodeBlocks(document),
                    debug: buildDebug({
                        total_s: Number(
                            ((performance.now() - tTask0) / 1000).toFixed(2)
                        ),
                    }),
                },
            });
            return;
        }

        const loggedOutErr = checkLoggedOut();

        if (loggedOutErr) {
            await sendBg({
                type: "POS_RESULT",
                payload: {
                    task_id: task.task_id,
                    ok: false,
                    domain,
                    error: loggedOutErr.error,
                    debug: buildDebug(),
                },
            });
            return;
        }

        let inputEl = await waitForCondition(
            () => findChatInput(task.learned_selectors?.input_selector),
            task.mode === "web_act" ? 9000 : 25000
        );

        if (task.mode === "web_act" && !inputEl) {
            const domRes = await sendBg({
                type: "POS_PLAN_DOM",
                payload: {
                    goal: task.goal,
                    elements: buildDomMap(),
                },
            });

            if (domRes?.ok && domRes.plan) {
                const targetEl = document.querySelector(
                    `[data-pos-id="${domRes.plan.element_id}"]`
                );

                if (targetEl) {
                    if (domRes.plan.action === "click") {
                        sessionStorage.setItem(
                            "pos_after_nav",
                            JSON.stringify({ task_id: task.task_id })
                        );

                        targetEl.click();
                        await waitForPageReady(600, 8000);
                        sessionStorage.removeItem("pos_after_nav");

                        await sendBg({
                            type: "POS_RESULT",
                            payload: {
                                task_id: task.task_id,
                                ok: true,
                                domain,
                                answer_text: getMainText().slice(0, 2500),
                                code_blocks: extractCodeBlocks(document),
                                learned_selectors: {
                                    action_selector: buildSelector(targetEl),
                                },
                                debug: buildDebug({
                                    total_s: Number(
                                        ((performance.now() - tTask0) / 1000).toFixed(2)
                                    ),
                                }),
                            },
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
            await sendBg({
                type: "POS_RESULT",
                payload: {
                    task_id: task.task_id,
                    ok: false,
                    domain,
                    error: "La página tardó demasiado o no mostró el cuadro de entrada.",
                    debug: buildDebug(),
                },
            });
            return;
        }

        const baselineNodesCount = isChatGPTHost()
            ? getChatGPTAssistantMessages().length
            : getAssistantNodes().length;

        const baselineUserCount = isChatGPTHost()
            ? getChatGPTUserCount()
            : 0;

        const baselineText = getMainText();

        await typeText(inputEl, task.prompt);

        if (!readInputValue(inputEl)) {
            t_input_s = Number(
                ((performance.now() - tTask0) / 1000).toFixed(2)
            );

            await sendBg({
                type: "POS_RESULT",
                payload: {
                    task_id: task.task_id,
                    ok: false,
                    domain,
                    error: "No se pudo escribir en el cuadro de texto.",
                    debug: buildDebug(),
                },
            });
            return;
        }

        if (task.mode === "web_act") {
            sessionStorage.setItem(
                "pos_after_nav",
                JSON.stringify({ task_id: task.task_id })
            );
        }

        const submitBtn = await waitForCondition(
            () => findSubmitButton(
                task.learned_selectors?.submit_selector,
                inputEl
            ),
            3000
        );
        submitInfo = submitBtn
          ? (
              submitBtn.getAttribute("data-testid") ||
              submitBtn.id ||
              submitBtn.getAttribute("aria-label") ||
              "btn"
          )
          : "enter";

        if (submitBtn) {
            submitBtn.click();
        } else {
            pressEnter(inputEl);
        }

        // Tiempo de escritura, búsqueda del botón y envío
        t_input_s = Number(
            ((performance.now() - tTask0) / 1000).toFixed(2)
        );

        // Tiempo de espera de la respuesta de IA
        const tAi0 = performance.now();

        const waitLimit = Number(
            task.options?.response_timeout_sec || 42
        ) * 1000;

        const ans = await waitForRealAnswer(
            baselineNodesCount,
            baselineText,
            baselineUserCount,
            inputEl,
            task.prompt,
            Math.min(waitLimit, 55000)
        );

        t_ai_s = Number(
            ((performance.now() - tAi0) / 1000).toFixed(2)
        );

        sessionStorage.removeItem("pos_after_nav");

        await sendBg({
            type: "POS_RESULT",
            payload: {
                task_id: task.task_id,
                ok: ans.ok,
                domain,
                answer_text: ans.text,
                code_blocks: ans.code_blocks || [],
                error: ans.error || "",
                learned_selectors: ans.ok
                    ? {
                        input_selector: buildSelector(inputEl),
                        submit_selector: submitBtn
                            ? buildSelector(submitBtn)
                            : "",
                    }
                    : null,
                debug: buildDebug({
                    ...(ans.debug || {}),
                    submit_method: submitInfo,
                    total_s: Number(
                        ((performance.now() - tTask0) / 1000).toFixed(2)
                    ),
                }),
            },
        });

    } catch (err) {
        sessionStorage.removeItem("pos_after_nav");

        await sendBg({
            type: "POS_RESULT",
            payload: {
                task_id: task.task_id,
                ok: false,
                domain,
                error: String(err),
                debug: buildDebug({
                    total_s: Number(
                        ((performance.now() - tTask0) / 1000).toFixed(2)
                    ),
                }),
            },
        });
    }
}

  async function checkPending() {
    const afterNavRaw = sessionStorage.getItem("pos_after_nav");
    if (afterNavRaw) {
      sessionStorage.removeItem("pos_after_nav");
      try {
        const navTask = JSON.parse(afterNavRaw);
        await waitForPageReady(600, 8000);
        await sendBg({
          type: "POS_RESULT",
          payload: {
            task_id: navTask.task_id,
            ok: true,
            domain: location.hostname.replace(/^www\./, ""),
            answer_text: getMainText().slice(0, 3000),
            code_blocks: extractCodeBlocks(document),
          },
        });
        return;
      } catch {}
    }

    for (let attempt = 0; attempt < 8; attempt++) {
      // Ceder prioridad a la pestaña activa/visible en los primeros intentos
      if (document.hidden && attempt < 4) {
        await sleep(700);
        continue;
      }
      const res = await sendBg({ type: "POS_POLL", url: location.href });
      if (res && res.ok && res.task) {
        await runTask(res.task);
        return;
      }
      await sleep(600);
    }
  }

  checkPending();
})();