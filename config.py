# Created by @shuklaji

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    api_id: int
    api_hash: str
    state: Path
    max_age: int

    @classmethod
    def from_env(cls):
        env_file = Path(".env")
        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                name, value = line.removeprefix("export ").split("=", 1)
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                    value = value[1:-1]
                os.environ.setdefault(name.strip(), value)
        api_id = int(os.environ.get("API_ID") or os.environ.get("TELEGRAM_API_ID", "0"))
        api_hash = os.environ.get("API_HASH") or os.environ.get("TELEGRAM_API_HASH", "")
        max_age = int(os.environ.get("QUIZBOT_MAX_AGE", "30"))
        if api_id <= 0 or not api_hash or not 1 <= max_age <= 3600:
            raise ValueError("set API_ID and API_HASH and a freshness window of 1–3600 seconds")
        return cls(api_id, api_hash, Path(os.environ.get("QUIZBOT_STATE", "./data")), max_age)
