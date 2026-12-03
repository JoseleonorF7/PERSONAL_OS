"""
Unified JSON loading/saving utilities for PERSONAL_OS.
Eliminates duplicate load_json/save_json implementations across modules.
"""
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional


def load_json(path: Path | str, default: Any = None) -> Any:
    """
    Load JSON from file with error handling. Accepts Path or str.
    """
    try:
        p = Path(path)
        if not p.is_file():
            return default if default is not None else {}
        
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        return default if default is not None else {}


def save_json(path: Path, data: Any, indent: int = 4, ensure_ascii: bool = False) -> bool:
    """
    Save data to JSON file with error handling.
    
    Args:
        path: Path to JSON file
        data: Data to serialize
        indent: Indentation level
        ensure_ascii: Whether to escape non-ASCII characters
    
    Returns:
        True if successful, False otherwise
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=indent, ensure_ascii=ensure_ascii)
        return True
    except (OSError, TypeError, ValueError):
        return False


def atomic_write_json(path: Path, data: Any, indent: int = 4, ensure_ascii: bool = False) -> bool:
    """
    Atomically write JSON to file using temp file + rename.
    Prevents corruption if process crashes during write.
    
    Args:
        path: Path to JSON file
        data: Data to serialize
        indent: Indentation level
        ensure_ascii: Whether to escape non-ASCII characters
    
    Returns:
        True if successful, False otherwise
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        
        # Write to temp file in same directory (for atomic rename)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            delete=False,
            suffix=".tmp"
        ) as tmp:
            json.dump(data, tmp, indent=indent, ensure_ascii=ensure_ascii)
            tmp_path = Path(tmp.name)
        
        # Atomic rename (on POSIX and Windows with replace)
        os.replace(tmp_path, path)
        return True
    except (OSError, TypeError, ValueError):
        # Cleanup temp file on failure
        try:
            if 'tmp_path' in locals() and tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        return False


def load_json_with_schema(path: Path, schema: Dict[str, Any], default: Any = None) -> Any:
    """
    Load JSON and validate against a simple schema.
    Schema format: {"required_keys": [...], "types": {"key": type}}
    """
    data = load_json(path, default)
    if data is default:
        return default
    
    if not isinstance(data, dict):
        return default
    
    # Check required keys
    for key in schema.get("required_keys", []):
        if key not in data:
            return default
    
    # Check types
    for key, expected_type in schema.get("types", {}).items():
        if key in data and not isinstance(data[key], expected_type):
            return default
    
    return data


def merge_json_files(paths: list[Path], default: Any = None) -> Any:
    """
    Load and merge multiple JSON files (later files override earlier).
    Useful for config layering (defaults + user config).
    """
    result = default if default is not None else {}
    
    for path in paths:
        data = load_json(path)
        if isinstance(data, dict) and isinstance(result, dict):
            result = {**result, **data}
        elif data is not None:
            result = data
    
    return result