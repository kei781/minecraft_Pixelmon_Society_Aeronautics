from __future__ import annotations
import json
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")
    guild_id: int = Field(gt=0)
    channel_id: int = Field(gt=0)
    model: str = Field(min_length=1)
    database: Path
    knowledge: Path
    daily_request_limit: int = Field(default=200, ge=1, le=10000)
    user_cooldown_seconds: int = Field(default=20, ge=1, le=3600)
    max_parallel_requests: int = Field(default=2, ge=1, le=4)

    @model_validator(mode="before")
    @classmethod
    def ignore_retired_codex_paths(cls, value):
        if isinstance(value, dict):
            value = {key: item for key, item in value.items()
                     if key not in ("codex_bin", "codex_home")}
        return value

    @field_validator("model")
    @classmethod
    def real_model(cls, value):
        if value.startswith("REPLACE_"):
            raise ValueError("Set an available Mistral model explicitly")
        return value

    @classmethod
    def load(cls, path: Path):
        config = cls.model_validate(json.loads(path.read_text()))
        for key in ("database", "knowledge"):
            value = getattr(config, key)
            if not value.is_absolute():
                setattr(config, key, (path.resolve().parent / value).resolve())
        return config

    def accepts(self, guild_id: int | None, channel_id: int, *, bot=False, webhook=False):
        # Exact IDs only: no DMs, other guilds, sibling channels, or child threads.
        return (not bot and not webhook and guild_id == self.guild_id
                and channel_id == self.channel_id)
