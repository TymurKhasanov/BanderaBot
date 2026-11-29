import asyncio
import json
import re
from pathlib import Path
from typing import Any, TypedDict, cast
from urllib.parse import urljoin, urlsplit

import aiohttp
from bs4 import BeautifulSoup

from app.services.wiki_language import set_english_language


BASE_URL = "https://mw2.wiki"
CACHE_DIR = Path(__file__).resolve().parents[1] / "data" / "skills"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
DETAILS_CACHE_DIR = CACHE_DIR / "details"
DETAILS_CACHE_DIR.mkdir(parents=True, exist_ok=True)

_skills_cache: dict[str, dict[str, list[dict[str, str]]]] = {}


class SkillRequirement(TypedDict):
    class_name: str
    class_slug: str
    class_id: str
    character_level: int


class SkillLevel(TypedDict):
    level: int
    description: str
    url: str
    requirements: list[SkillRequirement]


class SkillProgression(TypedDict):
    name: str
    levels: list[SkillLevel]
    language: str


_skill_progression_cache: dict[str, SkillProgression] = {}
_skill_progression_locks: dict[str, asyncio.Lock] = {}


def _is_skill_progression(data: Any) -> bool:
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("name"), str)
        or data.get("language") != "en"
    ):
        return False
    levels = data.get("levels")
    if not isinstance(levels, list) or not levels:
        return False
    for level in levels:
        if (
            not isinstance(level, dict)
            or not isinstance(level.get("level"), int)
            or not isinstance(level.get("description"), str)
            or not isinstance(level.get("url"), str)
            or not isinstance(level.get("requirements"), list)
        ):
            return False
        for requirement in level["requirements"]:
            if (
                not isinstance(requirement, dict)
                or not isinstance(requirement.get("class_name"), str)
                or not isinstance(requirement.get("class_slug"), str)
                or not isinstance(requirement.get("class_id"), str)
                or not isinstance(requirement.get("character_level"), int)
            ):
                return False
    return True


def _is_valid_skills_cache(data: Any) -> bool:
    if not isinstance(data, dict) or not data:
        return False

    skill_count = 0
    for category, skills in data.items():
        if not isinstance(category, str) or not category.isascii():
            return False
        if not isinstance(skills, list):
            return False
        for skill in skills:
            if not isinstance(skill, dict) or any(
                not isinstance(skill.get(key), str)
                for key in ("name", "slug", "level", "description", "url")
            ):
                return False
            skill_count += 1
    return skill_count > 0


def _parse_skill_level_rows(
    soup: BeautifulSoup,
) -> tuple[str, list[tuple[int, str, str]]]:
    title = soup.select_one(".item_title .item-name__content")
    name = next(title.stripped_strings, "") if title else ""
    rows = []

    for row in soup.select("#levels .skill_table .flex-row"):
        link = row.select_one("a[href*='/skill/']")
        cells = row.select(".flex-cell")
        level_tag = link.select_one(".item-name__additional") if link else None
        level_match = re.search(r"\d+", level_tag.get_text(strip=True)) if level_tag else None
        href = link.get("href") if link else None
        if not isinstance(href, str) or level_match is None or len(cells) < 2:
            continue

        description = re.sub(r"\s+", " ", cells[1].get_text(" ", strip=True))
        rows.append((int(level_match.group()), description, urljoin(BASE_URL, href)))

    if not name or not rows:
        raise ValueError("Wiki skill page has no name or level table")
    return name, rows


def _parse_skill_requirements(html: str) -> list[SkillRequirement]:
    soup = BeautifulSoup(html, "html.parser")
    requirements = []

    for row in soup.select("#result-stats .stat_line"):
        label = row.select_one(".stat_name")
        label_text = label.get_text(" ", strip=True).casefold() if label else ""
        if "доступно для" not in label_text and "available for" not in label_text:
            continue

        for link in row.select("a[href*='/class/']"):
            href = link.get("href")
            level_tag = link.select_one(".item-name__additional")
            level_text = level_tag.get_text(" ", strip=True) if level_tag else ""
            level_match = re.search(r"\d+", level_text)
            if not isinstance(href, str) or level_match is None:
                continue

            class_slug = href.rstrip("/").split("/")[-1]
            class_name = " ".join(
                text for text in link.stripped_strings if text != level_text
            )
            if not class_name or not class_slug:
                continue
            requirements.append(
                {
                    "class_name": class_name,
                    "class_slug": class_slug,
                    "class_id": class_slug.split("-", 1)[0],
                    "character_level": int(level_match.group()),
                }
            )
        break

    return requirements


def skill_level_for_profession(
    levels: list[SkillLevel],
    class_id: str,
    character_level: int,
) -> SkillLevel | None:
    available = [
        level
        for level in levels
        if any(
            requirement["class_id"] == class_id
            and requirement["character_level"] <= character_level
            for requirement in level["requirements"]
        )
    ]
    return max(available, key=lambda level: level["level"], default=None)


def _parse_skills_page(html: str) -> dict[str, list[dict[str, str]]]:
    soup = BeautifulSoup(html, "html.parser")
    result: dict[str, list[dict[str, str]]] = {}

    for accordion in soup.select(".accordion-item"):
        title = accordion.select_one(".accordion-header .mr-auto")
        if title is None:
            continue

        category = title.get_text(strip=True)
        result[category] = []
        for link in accordion.select(".accordion-body a[href*='/skill/']"):
            href = link.get("href")
            if not isinstance(href, str):
                continue

            title_tag = link.select_one(".item-name__content")
            name = title_tag.contents[0].strip() if title_tag and title_tag.contents else ""
            level_tag = link.select_one(".item-name__additional")
            description_tag = link.select_one(".skill_description")
            result[category].append(
                {
                    "name": name,
                    "slug": href.rstrip("/").split("/")[-2],
                    "level": level_tag.get_text(strip=True) if level_tag else "",
                    "description": (
                        description_tag.get_text("\n", strip=True)
                        if description_tag
                        else ""
                    ),
                    "url": urljoin(BASE_URL, href),
                }
            )

    if not _is_valid_skills_cache(result):
        raise ValueError("Wiki class page returned no valid skills")
    return result


async def get_skill_progression(skill_url: str) -> SkillProgression:
    parsed_url = urlsplit(skill_url)
    if parsed_url.netloc != urlsplit(BASE_URL).netloc:
        raise ValueError("Skill URL must belong to mw2.wiki")
    match = re.search(r"/skill/([A-Za-z0-9_-]+)/(\d+)/?$", parsed_url.path)
    if match is None:
        raise ValueError("Invalid skill URL")
    skill_slug = match.group(1)
    requested_level = int(match.group(2))

    cached = _skill_progression_cache.get(skill_slug)
    if cached is not None:
        return cached

    lock = _skill_progression_locks.setdefault(skill_slug, asyncio.Lock())
    async with lock:
        cached = _skill_progression_cache.get(skill_slug)
        if cached is not None:
            return cached

        cache_file = DETAILS_CACHE_DIR / f"{skill_slug}.json"
        if cache_file.exists():
            with cache_file.open("r", encoding="utf-8") as file:
                data: Any = json.load(file)
            if _is_skill_progression(data):
                progression = cast(SkillProgression, data)
                _skill_progression_cache[skill_slug] = progression
                return progression

        timeout = aiohttp.ClientTimeout(total=30)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(skill_url) as response:
                response.raise_for_status()
                first_page = await response.text()
            if await set_english_language(session, skill_url, first_page):
                async with session.get(skill_url) as response:
                    response.raise_for_status()
                    first_page = await response.text()

            name, level_rows = _parse_skill_level_rows(
                BeautifulSoup(first_page, "html.parser")
            )
            semaphore = asyncio.Semaphore(4)

            async def load_level(
                level: int,
                description: str,
                url: str,
            ) -> SkillLevel:
                if level == requested_level:
                    html = first_page
                else:
                    async with semaphore:
                        async with session.get(url) as response:
                            response.raise_for_status()
                            html = await response.text()
                return {
                    "level": level,
                    "description": description,
                    "url": url,
                    "requirements": _parse_skill_requirements(html),
                }

            levels = await asyncio.gather(
                *(
                    load_level(level, description, url)
                    for level, description, url in level_rows
                )
            )

        progression: SkillProgression = {
            "name": name,
            "levels": list(levels),
            "language": "en",
        }
        with cache_file.open("w", encoding="utf-8") as file:
            json.dump(progression, file, ensure_ascii=False, indent=2)
        _skill_progression_cache[skill_slug] = progression
        return progression


async def get_skills(
    class_slug: str,
    force_refresh: bool = False,
) -> dict[str, list[dict[str, str]]]:
    cached = _skills_cache.get(class_slug)
    if cached is not None and not force_refresh:
        if _is_valid_skills_cache(cached):
            return cached
        _skills_cache.pop(class_slug, None)

    cache_file = CACHE_DIR / f"{class_slug}.json"
    if cache_file.exists() and not force_refresh:
        with cache_file.open("r", encoding="utf-8") as file:
            data: Any = json.load(file)
        if _is_valid_skills_cache(data):
            skills = cast(dict[str, list[dict[str, str]]], data)
            _skills_cache[class_slug] = skills
            return skills

    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        page_url = f"{BASE_URL}/lu4/class/{class_slug}/all"
        async with session.get(page_url) as response:
            response.raise_for_status()
            html = await response.text()
        if await set_english_language(session, page_url, html):
            async with session.get(page_url) as response:
                response.raise_for_status()
                html = await response.text()

    result = _parse_skills_page(html)
    with cache_file.open("w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
    _skills_cache[class_slug] = result
    return result


async def refresh_skills(
    class_slug: str,
) -> dict[str, list[dict[str, str]]]:
    return await get_skills(class_slug, force_refresh=True)


def clear_skills_cache() -> None:
    _skills_cache.clear()
