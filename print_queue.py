"""Local file queue. Only absolute paths are stored, never document contents."""
import json
import os
from pathlib import Path
import tempfile

def queue_path():
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return base / "R-Reset-EPSON" / "print_queue.json"

def load(path, extensions):
    try:
        with Path(path).open(encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("files"), list):
        raise ValueError("Formato de historial no reconocido.")
    result, seen = [], set()
    for item in data["files"]:
        if not isinstance(item, str):
            continue
        p = Path(item)
        key = os.path.normcase(str(p))
        try:
            valid = p.is_absolute() and p.suffix.lower() in extensions and p.is_file()
        except (OSError, ValueError):
            valid = False
        if valid and key not in seen:
            result.append(str(p))
            seen.add(key)
    return result

def save(path, files):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".print_queue-", suffix=".tmp", delete=False) as f:
            temp = Path(f.name)
            json.dump({"version": 1, "files": list(files)}, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
