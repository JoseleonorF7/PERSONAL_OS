from core.command_registry import CommandRegistry


class ExecutionEngine:
    def __init__(self, registry: CommandRegistry, catalog: dict):
        self.registry = registry
        self.commands = catalog.get("commands", {})

    def execute_step(self, step: dict) -> str:
        action = step.get("action")

        if action == "sequence":
            results = []
            for sub_step in step.get("steps", []):
                if isinstance(sub_step, str):
                    cmd_def = self.commands.get(sub_step)
                    if not cmd_def:
                        raise ValueError(f"Paso de secuencia no encontrado: {sub_step}")
                    results.append(self.execute_step(cmd_def))
                else:
                    results.append(self.execute_step(sub_step))
            return "\n".join(results)

        handler = self.registry.get(action)
        if not handler:
            raise ValueError(f"Acción no soportada: {action}")

        return handler(step)