"""Runtime configuration read from the environment."""
import os
import re
from pathlib import Path
from typing import List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = "claude-opus-5-5"
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def data_dir() -> Path:
    """Directory holding the SQLite library (PRINCIPLE_PACK_DATA_DIR, default ./data)."""
    return Path(os.environ.get("PRINCIPLE_PACK_DATA_DIR", Path.cwd() / "data"))


def claude_model() -> str:
    return os.environ.get("PRINCIPLE_PACK_MODEL", DEFAULT_MODEL)


def has_anthropic_credentials() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def load_env_file(path: Optional[Path] = None, override: bool = False) -> List[str]:
    """Load KEY=VALUE lines from a .env file into the environment and return the names set (never the values).

    Without `path`, looks for .env in the current directory, then in the project folder. A variable that is
    already set to a non-empty value is kept unless `override` is true.
    """
    candidates = [Path(path)] if path else [Path.cwd() / ".env", PROJECT_ROOT / ".env"]
    for candidate in candidates:
        if not candidate.is_file():
            continue
        names = []
        for raw in candidate.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            if "=" not in line:
                continue
            key, value = (part.strip() for part in line.split("=", 1))
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
                continue
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if override or not os.environ.get(key):
                os.environ[key] = value
                names.append(key)
        return names
    return []
