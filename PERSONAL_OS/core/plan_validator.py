from core.resource_resolver import ResourceResolver
from security.access_controller import AccessController


class PlanValidator:
    def __init__(
        self,
        access_controller: AccessController | None = None,
        resolver: ResourceResolver | None = None,
    ):
        self.access = access_controller or AccessController()
        self.resolver = resolver or ResourceResolver()

    def validate(
        self,
        plan: dict,
        settings: dict,
        allow_empty_done: bool = False,
    ) -> tuple[bool, list[dict], str]:
        if not isinstance(plan, dict):
            return False, [], "El plan generado no tiene formato de objeto."

        raw_steps = plan.get("steps")
        if not isinstance(raw_steps, list):
            return False, [], "No pude traducir eso a una acción segura del PC. Si quieres hablar conmigo, dímelo con naturalidad."

        if not raw_steps:
            if not raw_steps:
                if allow_empty_done and plan.get("done") is True:
                    return True, [], plan.get("message") or "Tarea completada."
                return False, [], "No pude traducir eso a una acción segura del PC. Si quieres preguntarle directo a Qwen, empieza con 'qwen' o 'responde tú'."

        if len(raw_steps) > self.access.max_steps:
            return False, [], f"El plan supera el límite de {self.access.max_steps} pasos."

        validated_steps: list[dict] = []
        for idx, raw_step in enumerate(raw_steps, 1):
            if not isinstance(raw_step, dict):
                return False, [], f"El paso {idx} no es válido."

            try:
                internal_steps = self.resolver.resolve_step(raw_step, settings)
            except ValueError as error:
                return False, [], f"Paso {idx} rechazado: {error}"

            for internal_step in internal_steps:
                ok, reason = self.access.authorize_step(internal_step, settings)
                if not ok:
                    return False, [], f"Paso {idx} rechazado: {reason}"
                validated_steps.append(internal_step)

        return True, validated_steps, "Plan validado."

    def get_sensitive_steps(self, steps: list[dict]) -> list[dict]:
        return [s for s in steps if self.access.requires_confirmation(s)]