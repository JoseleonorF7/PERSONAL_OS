from security.access_controller import AccessController


class PlanValidator:
    def __init__(self, access_controller: AccessController | None = None):
        self.access = access_controller or AccessController()

    def validate(self, plan: dict, settings: dict) -> tuple[bool, list[dict], str]:
        if not isinstance(plan, dict):
            return False, [], "El plan generado no tiene formato de objeto."

        steps = plan.get("steps")
        if not isinstance(steps, list):
            return False, [], "El plan no contiene una lista de pasos válida."

        if not steps:
            return False, [], plan.get("message") or "La IA no encontró acciones seguras para ejecutar."

        if len(steps) > self.access.max_steps:
            return False, [], f"El plan supera el límite de {self.access.max_steps} pasos."

        validated_steps = []
        for idx, step in enumerate(steps, 1):
            if not isinstance(step, dict):
                return False, [], f"El paso {idx} no es válido."

            ok, reason = self.access.authorize_step(step, settings)
            if not ok:
                return False, [], f"Paso {idx} rechazado: {reason}"

            validated_steps.append(step)

        return True, validated_steps, "Plan validado."