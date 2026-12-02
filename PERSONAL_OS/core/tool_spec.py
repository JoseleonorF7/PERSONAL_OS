from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class ToolResult:
    ok: bool
    message: str
    data: Any = None


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, str]
    handler: Callable[[dict], ToolResult | str]
    risk_level: str = "low"  # "low" | "medium" | "high"
    requires_confirmation: bool = False
    validator: Callable[[dict, dict], tuple[bool, str]] | None = None