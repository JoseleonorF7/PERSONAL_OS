"""
Unified path resolution and validation utilities for PERSONAL_OS.
Eliminates duplicate path handling across resource_resolver.py, file_finder.py, 
path_validator.py, and tools modules.
"""
import os
from pathlib import Path
from typing import List, Optional, Tuple
from shared.normalization import normalize_path_for_comparison


def expand_and_resolve(path: str) -> Path:
    """
    Expand user (~) and resolve relative path to absolute.
    Handles Windows paths correctly.
    """
    return Path(path).expanduser().resolve()


def resolve_path(raw_path: str, base: Optional[Path] = None) -> Path:
    """
    Resolve a path that may be relative, contain ~, or be absolute.
    If relative and base provided, resolve relative to base.
    """
    path = Path(raw_path).expanduser()
    if not path.is_absolute() and base:
        path = base / path
    return path.resolve()


def is_under_allowed_roots(
    path: str, 
    allowed_roots: List[Path], 
    blocked_roots: List[Path] = None
) -> Tuple[bool, str]:
    """
    Check if a path is under any allowed root and not under any blocked root.
    
    Returns:
        (allowed: bool, reason: str)
    """
    if not path:
        return False, "Ruta vacía."
    
    try:
        resolved = expand_and_resolve(path)
    except OSError as e:
        return False, f"Ruta inválida: {e}"
    
    # Check blocked roots first (security)
    if blocked_roots:
        for blocked in blocked_roots:
            try:
                if resolved == blocked or resolved.is_relative_to(blocked):
                    return False, f"Ruta bloqueada por seguridad del sistema: {resolved}"
            except (OSError, ValueError):
                continue
    
    # Check allowed roots
    for allowed in allowed_roots:
        try:
            if resolved == allowed or resolved.is_relative_to(allowed):
                return True, "OK"
        except (OSError, ValueError):
            continue
    
    return False, f"Ruta fuera de carpetas autorizadas: {resolved}"


def get_allowed_roots_from_permissions(permissions_file: Path) -> List[Path]:
    """Extract allowed_root_paths from permissions.json."""
    from shared.json_utils import load_json
    
    rules = load_json(permissions_file, {})
    roots = []
    for raw in rules.get("allowed_root_paths", []):
        try:
            p = Path(raw).expanduser().resolve()
            if p.is_dir():
                roots.append(p)
        except OSError:
            continue
    return roots


def get_blocked_roots_from_permissions(permissions_file: Path) -> List[Path]:
    """Extract blocked_system_paths from permissions.json."""
    from shared.json_utils import load_json
    
    rules = load_json(permissions_file, {})
    roots = []
    for raw in rules.get("blocked_system_paths", []):
        try:
            p = Path(raw).expanduser().resolve()
            if p.is_dir():
                roots.append(p)
        except OSError:
            continue
    return roots


def get_portable_exe_roots(permissions_file: Path) -> List[Path]:
    """Extract portable_exe_roots from permissions.json."""
    from shared.json_utils import load_json
    
    rules = load_json(permissions_file, {})
    roots = []
    for raw in rules.get("portable_exe_roots", []):
        try:
            p = Path(raw).expanduser().resolve()
            if p.is_dir():
                roots.append(p)
        except OSError:
            continue
    return roots


def get_allowed_shortcut_roots() -> List[Path]:
    """Get standard Windows shortcut locations (Start Menu, Desktop)."""
    candidates = [
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path.home() / "Desktop",
        Path(os.environ.get("PUBLIC", "C:/Users/Public")) / "Desktop",
    ]
    
    roots = []
    for p in candidates:
        try:
            if p.is_dir():
                roots.append(p.resolve())
        except OSError:
            continue
    return roots


def is_path_allowed(
    raw_path: str,
    permissions_file: Path
) -> Tuple[bool, str]:
    """
    Convenience function that loads permissions and checks path in one call.
    """
    allowed = get_allowed_roots_from_permissions(permissions_file)
    blocked = get_blocked_roots_from_permissions(permissions_file)
    return is_under_allowed_roots(raw_path, allowed, blocked)


def safe_path_join(*parts: str) -> Path:
    """Safely join path parts, handling empty strings and None."""
    clean_parts = [p for p in parts if p]
    if not clean_parts:
        return Path(".")
    return Path(*clean_parts).resolve()


def get_relative_path(path: Path, base: Path) -> Optional[Path]:
    """Get relative path from base, or None if not under base."""
    try:
        return path.relative_to(base)
    except ValueError:
        return None


def ensure_directory(path: Path) -> bool:
    """Ensure directory exists, create if needed. Returns success."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        return True
    except OSError:
        return False