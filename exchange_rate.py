from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from urllib.request import Request, urlopen


RATE_ENDPOINT = "https://open.er-api.com/v6/latest/{currency}"


def latest_rate(currency: str, target: str = "CNY", timeout: int = 8) -> tuple[Decimal, str]:
    """Return the latest public reference rate from currency to target."""
    if currency == target:
        return Decimal("1"), datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    request = Request(
        RATE_ENDPOINT.format(currency=currency),
        headers={"User-Agent": "AutoSplitBill/1.1"},
    )
    with urlopen(request, timeout=timeout) as response:
        payload = json.load(response)
    if payload.get("result") != "success" or target not in payload.get("rates", {}):
        raise RuntimeError("汇率服务暂时不可用")
    updated = payload.get("time_last_update_utc") or datetime.now(timezone.utc).isoformat(timespec="seconds")
    return Decimal(str(payload["rates"][target])), updated


def latest_cny_rate(currency: str, timeout: int = 8) -> tuple[Decimal, str]:
    return latest_rate(currency, "CNY", timeout)
