"""``[prices]`` in config.toml (parsed by ``config._prices``)."""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_USER_AGENT = "bambu-mcp-prices/1.0 (+personal price tracker)"


@dataclass(frozen=True)
class PricesSettings:
    enabled: bool = True
    hour: int = 9  # local hour of the daily run
    spacing_s: float = 5.0  # pause between two links of a run
    timeout_s: float = 20.0  # total time of one fetch, redirects included
    max_bytes: int = 3_000_000  # body cap, decoded
    # 0: no Telegram notes. E.g. 10: note when the price is at least 10 % under the 30-day minimum
    # before it, or under the owner's last purchase price per kg of that line and colour.
    drop_alert_pct: int = 0
    user_agent: str = DEFAULT_USER_AGENT
