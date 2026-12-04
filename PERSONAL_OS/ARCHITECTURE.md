# PERSONAL_OS — Mapa de Arquitectura

## 1. Puntos de entrada
- `run_ui.py`: Interfaz gráfica de escritorio (PySide6).
- `run.py`: Servicio continuo en segundo plano por voz.
- `main.py`: CLI rápida (`python main.py <command_id>` / `speak "<frase>"`).

## 2. Núcleo y Orquestación (`core/`)
- Enrutado y ejecución: `command_router.py`, `deterministic_planner.py`, `plan_executor.py`, `execution_engine.py`, `command_registry.py`, `handlers/`.
- Cognición y planificación IA: `brain.py`, `ai_engine.py`, `planner.py`, `plan_validator.py`, `self_improver.py`, `self_model.py`.
- Estado y recursos: `memory_manager.py`, `context_manager.py`, `resource_resolver.py`, `resource_tracker.py`, `skill_commands.py`.

## 3. Percepción y Voz (`voice/`)
- Entrada/salida de audio: `speech_recognition.py`, `tts_engine.py`.
- Interpretación de lenguaje: `voice_listener.py`, `lexicon.py`, `entity_resolver.py`, `language_engine.py`, `web_intent_parser.py`.

## 4. Acciones y Herramientas (`tools/`)
- Web y Chrome: `web_tools.py`, `web_bridge.py`, `web_code_delivery.py`, `browser.py`.
- Archivos y búsqueda: `files.py`, `folders.py`, `file_finder.py`, `content_search.py`, `path_manager.py`.
- Sistema y código: `applications.py`, `app_discoverer.py`, `processes.py`, `projects.py`, `code_workspace.py`, `win32_helper.py`.

## 5. Soporte transversal (`ai/`, `memory/`, `security/`, `shared/`, `ui/`)
- `ai/`: Cliente Ollama (`ollama_client.py`), resúmenes (`response_summarizer.py`), prompts y schemas.
- `memory/`: Persistencia atómica JSON (`short_term.py`, `long_term.py`, `preferences.py`, `learned_skills.py`, `web_skills.py`).
- `security/`: Control de acciones y rutas permitidas (`access_controller.py`, `path_validator.py`, `permissions.json`).
- `shared/`: Utilidades compartidas (`json_utils.py`, `matching.py`, `normalization.py`, `path_utils.py`, `decorators.py`).
- `ui/`: Ventana principal (`main_window.py`), hilos (`workers.py`) y componentes (`widgets.py`).

## 6. Configuración, Datos y Pruebas
- `config/`: Reglas, comandos, sitios web y ajustes (`settings.json`, `commands.json`, `web_sites.json`, `language_rules.json`).
- `chrome_extension/`: Puente navegador - `WebBridge`.
- `tests/`: Suites de aceptación/regresión y ejecutor único (`tests/run_all.py`).
