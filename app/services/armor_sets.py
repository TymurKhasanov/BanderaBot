import asyncio
import time
from typing import Any, NotRequired, TypedDict

import aiohttp


BASE_URL = "https://access.112312312.xyz"
CACHE_SECONDS = 3600


class SetEffect(TypedDict):
    name: str
    description: str


class ArmorSet(TypedDict):
    id: str
    name: str
    grade: str
    effects: list[SetEffect]
    icon: NotRequired[str]


_cached_sets: list[ArmorSet] | None = None
_cache_until = 0.0
_cache_lock = asyncio.Lock()


def parse_armor_sets(data: Any) -> list[ArmorSet]:
    if not isinstance(data, dict) or data.get("ok") is not True:
        raise ValueError("Invalid armor set catalog response")
    rows = data.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Armor set catalog is empty")
    result: list[ArmorSet] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid armor set")
        set_id, name, grade, effects_data = (
            row.get("id"), row.get("name"), row.get("grade"), row.get("effects")
        )
        if (
            not isinstance(set_id, str)
            or not set_id.isascii()
            or not set_id.isdigit()
            or set_id in seen
            or not isinstance(name, str)
            or not name.strip()
            or not isinstance(grade, str)
            or not grade.isascii()
            or not grade.isalnum()
            or len(grade) > 8
            or not isinstance(effects_data, list)
            or not effects_data
        ):
            raise ValueError("Invalid armor set fields")
        effects: list[SetEffect] = []
        for effect in effects_data:
            if not isinstance(effect, dict):
                raise ValueError("Invalid armor set effect")
            effect_name = effect.get("nameEn") or effect.get("name")
            description = effect.get("descriptionEn") or effect.get("description")
            if (
                not isinstance(effect_name, str)
                or not effect_name.strip()
                or not isinstance(description, str)
                or not description.strip()
            ):
                raise ValueError("Armor set effect has no name or description")
            effects.append({"name": effect_name, "description": description})
        seen.add(set_id)
        item: ArmorSet = {"id": set_id, "name": name, "grade": grade, "effects": effects}
        icon = row.get("icon")
        if icon is not None:
            if not isinstance(icon, str):
                raise ValueError("Invalid armor set icon")
            item["icon"] = icon
        result.append(item)
    return result


async def get_armor_sets() -> list[ArmorSet]:
    global _cached_sets, _cache_until
    if _cached_sets is not None and time.monotonic() < _cache_until:
        return _cached_sets
    async with _cache_lock:
        if _cached_sets is not None and time.monotonic() < _cache_until:
            return _cached_sets
        timeout = aiohttp.ClientTimeout(total=30)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(f"{BASE_URL}/combat/", params={"lang": "ru"}) as response:
                response.raise_for_status()
                await response.read()
            async with session.get(
                f"{BASE_URL}/v1/public/combat/catalog/search",
                params={"profile": "lu4", "type": "set", "q": "", "limit": "500"},
            ) as response:
                response.raise_for_status()
                data = await response.json()
        sets = parse_armor_sets(data)
        _cached_sets = sets
        _cache_until = time.monotonic() + CACHE_SECONDS
        return sets
