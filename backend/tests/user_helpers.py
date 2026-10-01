"""The Assistant's model of a user, set the way `PATCH /me/settings` sets
it (R2) — for harnesses and tests that build the stores by hand."""

from __future__ import annotations

from wocai.store.config import ConfigStore
from wocai.store.user_config import UserConfigStore


def set_assistant_model(config: ConfigStore, label: str | None, user: str = "local") -> UserConfigStore:
    user_config = UserConfigStore(config)
    current = user_config.settings(user)
    user_config.save_settings(user, current.model_copy(update={"assistant_model": label}))
    return user_config
