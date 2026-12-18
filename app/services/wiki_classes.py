import json
from bs4 import BeautifulSoup
from pathlib import Path

from app.services.wiki_language import load_page_with_browser


BASE_URL = "https://mw2.wiki"
CACHE_FILE = Path(__file__).resolve().parents[1] / "data" / "classes.json"

FALLBACK_CLASSES: dict[str, list[dict[str, str]]] = {
    "human": [
        {"name": "Necromancer", "slug": "13-necromancer", "url": f"{BASE_URL}/lu4/class/13-necromancer"},
    ],
    "elf": [
        {"name": "Elven Scout", "slug": "22-elvenscout", "url": f"{BASE_URL}/lu4/class/22-elvenscout"},
        {"name": "Plains Walker", "slug": "23-plainwalker", "url": f"{BASE_URL}/lu4/class/23-plainwalker"},
        {"name": "Silver Ranger", "slug": "24-silverranger", "url": f"{BASE_URL}/lu4/class/24-silverranger"},
        {"name": "Elemental Summoner", "slug": "28-elementalsummoner", "url": f"{BASE_URL}/lu4/class/28-elementalsummoner"},
    ],
    "dark_elf": [
        {"name": "Abyss Walker", "slug": "36-abysswalker", "url": f"{BASE_URL}/lu4/class/36-abysswalker"},
        {"name": "Shillien Oracle", "slug": "42-shillienoracle", "url": f"{BASE_URL}/lu4/class/42-shillienoracle"},
    ],
    "orc": [
        {"name": "Orc Fighter", "slug": "44-orcfighter", "url": f"{BASE_URL}/lu4/class/44-orcfighter"},
        {"name": "Tyrant", "slug": "48-tyrant", "url": f"{BASE_URL}/lu4/class/48-tyrant"},
        {"name": "Overlord", "slug": "51-overlord", "url": f"{BASE_URL}/lu4/class/51-overlord"},
    ],
    "dwarf": [
        {"name": "Geomancer", "slug": "209-geomancer", "url": f"{BASE_URL}/lu4/class/209-geomancer"},
    ],
}


async def get_classes() -> dict[str, list[dict[str, str]]]:
    try:
        html = await load_page_with_browser(
            "https://masterwork.wiki/lu4-b-w-c/classes",
            "div.tab-pane",
        )

        soup = BeautifulSoup(html, "html.parser")
        races: dict[str, list[dict[str, str]]] = {
            "human": [],
            "elf": [],
            "dark_elf": [],
            "orc": [],
            "dwarf": [],
        }
        race_map = {
            "race-0": "human",
            "race-1": "elf",
            "race-2": "dark_elf",
            "race-3": "orc",
            "race-4": "dwarf",
        }

        for race_div in soup.select("div.tab-pane"):
            race = race_map.get(str(race_div.get("id", "")))
            if not race:
                continue

            for link in race_div.select("a[href*='/class/']"):
                href = link.get("href")
                if not isinstance(href, str):
                    continue
                races[race].append(
                    {
                        "name": link.get_text(strip=True),
                        "slug": href.rstrip("/").split("/")[-1],
                        "url": f"{BASE_URL}{href}",
                    }
                )

        if any(races.values()):
            CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            with CACHE_FILE.open("w", encoding="utf-8") as file:
                json.dump(races, file, ensure_ascii=False, indent=2)
            return races
    except Exception:
        pass

    if CACHE_FILE.exists():
        try:
            with CACHE_FILE.open("r", encoding="utf-8") as file:
                cached = json.load(file)
            if isinstance(cached, dict) and any(isinstance(items, list) and items for items in cached.values()):
                return cached
        except (OSError, json.JSONDecodeError):
            pass

    return {race: list(classes) for race, classes in FALLBACK_CLASSES.items()}
