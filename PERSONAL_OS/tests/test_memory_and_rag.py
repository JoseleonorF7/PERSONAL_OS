import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from core.brain import Brain
from core.command_router import CommandRouter
from core.context_manager import ContextManager
from core.memory_manager import MemoryManager
from core.skill_commands import SkillCommandHandler
from tools.notes_rag import NotesRAG


def check(name: str, cond: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""))
    return cond


def main():
    results = []

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        mem = MemoryManager(memory_dir=tmp_path / "mem")

        # 1. FactsMemory: guardar, buscar y olvidar
        mem.remember_fact("Mi nombre es Juan y trabajo en ciberseguridad con Python")
        mem.remember_fact("El servidor de pruebas corre en el puerto 8085")
        hits = mem.search_facts("en que puerto corre el servidor")
        results.append(check("1.1 FactsMemory recupera hecho relevante", bool(hits and "8085" in hits[0]["text"])))
        removed = mem.forget_fact("8085")
        results.append(check("1.2 FactsMemory olvida dato por consulta", removed == 1 and len(mem.list_facts()) == 1))

        # 2. Router: recuerda hecho vs habilidad aprendida
        msgs = []
        chats = []
        router = CommandRouter(output_handler=msgs.append, chat_handler=lambda r, t: chats.append((r, t)))
        router.memory = mem
        router.context = ContextManager(mem)
        router.brain = Brain(mem)
        router.skill_handler = SkillCommandHandler(router)

        ok_fact = router.run_phrase("recuerda que mi base de datos favorita es SQLite")
        results.append(check("2.1 Router guarda hecho con 'recuerda que...'", ok_fact and bool(mem.search_facts("SQLite"))))

        ok_list = router.run_phrase("que recuerdas de mi")
        results.append(check("2.2 Router lista recuerdos", ok_list and any("SQLite" in m for m in msgs)))

        ok_skill = router.run_phrase("aprende que modo notas es abre obsidian")
        results.append(check("2.3 Router sigue guardando habilidades PC con 'aprende que'", ok_skill and mem.find_skill("modo notas") is not None))

        # 3. NotesRAG BM25 sobre carpeta temporal permitida dentro del proyecto
        sandbox_notes = BASE_DIR / "sandbox" / "_tmp_test_notes"
        sandbox_notes.mkdir(parents=True, exist_ok=True)
        note_a = sandbox_notes / "docker_guia.md"
        note_b = sandbox_notes / "receta.md"
        try:
            note_a.write_text("# Docker\nPara levantar servicios usa docker compose up -d en puerto 9090.", encoding="utf-8")
            note_b.write_text("# Cocina\nHervir agua con sal durante 10 minutos.", encoding="utf-8")

            rag = NotesRAG(extra_dirs=[sandbox_notes])
            rag_hits = rag.search("que anote sobre docker compose", top_k=2)
            results.append(check(
                "3.1 NotesRAG BM25 rankea primero la nota correcta",
                bool(rag_hits and rag_hits[0]["name"] == "docker_guia.md" and "9090" in rag_hits[0]["text"]),
            ))
        finally:
            note_a.unlink(missing_ok=True)
            note_b.unlink(missing_ok=True)
            try:
                sandbox_notes.rmdir()
            except OSError:
                pass

    passed = sum(results)
    print(f"\nResultado Memoria y RAG: {passed}/{len(results)} pruebas aprobadas.")
    if passed != len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()