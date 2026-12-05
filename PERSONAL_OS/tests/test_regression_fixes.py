import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from ai.response_summarizer import ResponseSummarizer
from core.brain import Brain
from core.command_router import CONFIG_DIR, CommandRouter, load_json
from core.memory_manager import MemoryManager
from tools.code_workspace import CodeWorkspaceTool
from tools.web_bridge import WebBridge
from tools.web_tools import WebTools
from voice.voice_listener import normalize_text
from voice.web_intent_parser import parse_web_intent


def check(name: str, cond: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""))
    return cond


def main():
    settings = load_json(CONFIG_DIR / "settings.json")
    schema = load_json(BASE_DIR / "ai" / "schemas" / "plan_schema.json")
    results = []

    # 1. Schema plano sin anidación corrupta
    items_props = schema["properties"]["steps"]["items"]["properties"]
    results.append(check("1.1 plan_schema.json sin anidación", "action" in items_props and "steps" not in items_props))

    # 2. Brain: detección directa de Qwen y preservación de "que es..."
    mem = MemoryManager()
    brain = Brain(mem)
    q1 = brain.extract_direct_ai_query("eithan que es un decorador en python con un ejemplo corto")
    q2 = brain.extract_direct_ai_query("responde tu que es un decorador en python con un ejemplo corto")
    results.append(check("2.1 Qwen directo conserva 'que es'", q1 is not None and q1.startswith("que es"), str(q1)))
    results.append(check("2.2 'responde tu' detectado directo", q2 is not None and q2.startswith("que es"), str(q2)))

    # 3. save_code y run_workspace_script NO interceptados por memoria activa
    mem.remember("active_knowledge", {
        "topic": "script hora",
        "source": "gemini",
        "raw_excerpt": "```python\nfrom datetime import datetime\nprint(datetime.now())\n```",
        "code_blocks": [{"lang": "python", "code": "from datetime import datetime\nprint(datetime.now())"}],
        "turns": [],
    })
    results.append(check("3.1 Followup NO intercepta 'guarda ese codigo...'", not brain.can_answer_followup_from_memory("guarda ese codigo en visual studio code")))
    results.append(check("3.2 Followup NO intercepta 'ejecuta el ultimo script'", not brain.can_answer_followup_from_memory("ejecuta el ultimo script")))

    # 4. Parser web: 'gork' -> grok y sitio desconocido NO cae a ask_last_site
    p_grok = parse_web_intent("preguntale a gork dame un script corto", settings, normalize_text)
    p_unk = parse_web_intent("preguntale a siti发明noexiste hola", settings, normalize_text)
    results.append(check("4.1 'gork' resuelve a grok", bool(p_grok and p_grok["step"].get("site") == "grok"), str(p_grok)))
    results.append(check("4.2 'preguntale a <desconocido>' NO cae a ask_last_site", not (p_unk and p_unk.get("target_type") == "ask_last_site")))

    # 5. WebBridge.claim_task no acepta dominio vacío
    bridge = WebBridge()
    tid = bridge.create_task("ask_ai", "chatgpt.com", prompt="hola")
    claimed_empty = bridge.claim_task("", "about:blank")
    claimed_valid = bridge.claim_task("chatgpt.com", "https://chatgpt.com/")
    bridge.complete_task({"task_id": tid, "ok": False, "error": "test cleanup"})
    results.append(check("5.1 Dominio vacío NO reclama tarea", claimed_empty is None))
    results.append(check("5.2 Dominio chatgpt.com SÍ reclama tarea", bool(claimed_valid and claimed_valid["task_id"] == tid)))

    # 6. CodeWorkspace rechaza texto plano que no es código
    cw = CodeWorkspaceTool(settings, memory=MemoryManager())
    res_bad = cw.save_and_open(source="clipboard", raw_code='"ejecuta el ultimo script"', open_vscode=False)
    results.append(check("6.1 Rechaza string literal no-código", not res_bad.ok, res_bad.message))

    # 7. Summarizer _clean_raw conserva líneas cortas de código Python
    cleaned = ResponseSummarizer()._clean_raw("```python\nimport time\nprint(1)\n```")
    results.append(check("7.1 _clean_raw preserva líneas cortas de código", "import time" in cleaned and "print(1)" in cleaned))

    # 8. Pruebas faltantes solicitadas (Fase 0)
    # 8.1 pending_offer para respuestas "ambos", "guardalo", "ejecutalo", "no"
    from core.command_router import CommandRouter
    
    # Test "ambos"
    router_ambos = CommandRouter()
    router_ambos.memory.remember("pending_offer", {"kind": "code_actions", "code": [{"lang": "python", "code": "print(1)"}], "source": "test", "saved": False})
    # Mockear ejecución para evitar abrir VS Code real en pruebas
    router_ambos._validate_and_execute_plan = lambda steps, phrase, settings, engine: True
    res_ambos = router_ambos.run_phrase("ambos")
    results.append(check("8.1.1 pending_offer 'ambos' procesado", res_ambos and router_ambos.memory.recall("pending_offer") is None))

    # Test "guardalo"
    router_guarda = CommandRouter()
    router_guarda.memory.remember("pending_offer", {"kind": "code_actions", "code": [{"lang": "python", "code": "print(1)"}], "source": "test", "saved": False})
    router_guarda._validate_and_execute_plan = lambda steps, phrase, settings, engine: True
    res_guarda = router_guarda.run_phrase("guardalo")
    results.append(check("8.1.2 pending_offer 'guardalo' procesado", res_guarda and router_guarda.memory.recall("pending_offer") is None))

    # Test "ejecutalo"
    router_ejecuta = CommandRouter()
    router_ejecuta.memory.remember("pending_offer", {"kind": "code_actions", "code": [{"lang": "python", "code": "print(1)"}], "source": "test", "saved": False})
    router_ejecuta._validate_and_execute_plan = lambda steps, phrase, settings, engine: True
    res_ejecuta = router_ejecuta.run_phrase("ejecutalo")
    results.append(check("8.1.3 pending_offer 'ejecutalo' procesado", res_ejecuta and router_ejecuta.memory.recall("pending_offer") is None))

    # Test "no"
    router_no = CommandRouter()
    router_no.memory.remember("pending_offer", {"kind": "code_actions", "code": [{"lang": "python", "code": "print(1)"}], "source": "test", "saved": False})
    res_no = router_no.run_phrase("no")
    results.append(check("8.1.4 pending_offer 'no' procesado", res_no and router_no.memory.recall("pending_offer") is None))

    # 8.2 TTSEngine y _clean_for_speech: comprobar que no se dictan bloques de código ni líneas Python
    from voice.tts_engine import _clean_for_speech, split_sentences
    speech_sample = "Aquí tienes la explicación.\n```python\nimport os\ndef foo():\n    return 42\n```\nFin de la explicación."
    cleaned_speech = _clean_for_speech(speech_sample)
    results.append(check("8.2.1 _clean_for_speech elimina bloques de código y líneas Python", "import os" not in cleaned_speech and "def foo" not in cleaned_speech and "explicación" in cleaned_speech))
    chunks_speech = split_sentences(speech_sample)
    results.append(check("8.2.2 split_sentences filtra código para TTS", len(chunks_speech) > 0 and all("import" not in c for c in chunks_speech)))

    # 8.3 ProcessTool._normalize("chrome.exe"): comprobar que conserva el punto
    from tools.processes import _normalize as norm_proc
    normalized_proc = norm_proc("chrome.exe")
    results.append(check("8.3 ProcessTool._normalize conserva el punto", normalized_proc == "chrome.exe", normalized_proc))

    passed = sum(results)
    print(f"\nResultado: {passed}/{len(results)} pruebas aprobadas.")
    if passed != len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()