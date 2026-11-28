import json
from datetime import datetime
from pathlib import Path

HISTORY_FILE = Path(__file__).with_name("history.json")
MAX_ENTRIES = 50


def load_history() -> list:
    try:
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def add_history(filename: str, metadata: dict) -> None:
    history = load_history()
    history.append(
        {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "filename": filename,
            "metadata": metadata,
        }
    )
    HISTORY_FILE.write_text(
        json.dumps(history[-MAX_ENTRIES:], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
