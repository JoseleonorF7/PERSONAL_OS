from core.command_registry import CommandRegistry
from core.tool_spec import ToolResult


class ExecutionEngine:
    def __init__(self, registry: CommandRegistry, catalog: dict):
        self.registry = registry
        self.commands = catalog.get("commands", {})

    def execute_step_structured(self, step: dict) -> ToolResult:
        action = step.get("action")

        if action == "sequence":
            results: list[str] = []
            for sub_step in step.get("steps", []):
                if isinstance(sub_step, str):
                    cmd_def = self.commands.get(sub_step)
                    if not cmd_def:
                        raise ValueError(f"Paso de secuencia no encontrado: {sub_step}")
                    results.append(self.execute_step(cmd_def))
                else:
                    results.append(self.execute_step(sub_step))
            return ToolResult(True, "\n".join(results), results)

        handler = self.registry.get(action)
        if not handler:
            raise ValueError(f"Acción no soportada: {action}")

        raw = handler(step)
        if isinstance(raw, ToolResult):
            if not raw.ok:
                raise RuntimeError(raw.message)
            return raw
        return ToolResult(True, str(raw), raw)

    def execute_step(self, step: dict) -> str:
        return self.execute_step_structured(step).message