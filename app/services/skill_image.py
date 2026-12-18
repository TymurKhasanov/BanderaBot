import asyncio
import re
from io import BytesIO
from urllib.parse import urljoin, urlsplit

import aiohttp
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw
from PIL.ImageFont import FreeTypeFont

from app.services.auction_image import _font
from app.services.wiki_language import load_page_with_browser
from app.services.wiki_skills import BASE_URL, _parse_skill_level_rows


_cards: dict[str, tuple[str, list[tuple[int, str, str]], bytes]] = {}
WIDTH = 1000
MAX_HEIGHT = 1800
HEADER = 180
LINE_HEIGHT = 30


async def get_skill_card(skill_url: str) -> tuple[str, list[tuple[int, str, str]], bytes]:
    parsed = urlsplit(skill_url)
    if parsed.scheme != "https" or parsed.netloc != urlsplit(BASE_URL).netloc:
        raise ValueError("Skill URL must belong to mw2.wiki")
    if not re.search(r"/skill/[A-Za-z0-9_-]+/\d+/?$", parsed.path):
        raise ValueError("Invalid skill URL")
    if skill_url in _cards:
        return _cards[skill_url]

    html = await load_page_with_browser(skill_url, "#levels", timeout_ms=45_000)
    soup = BeautifulSoup(html, "html.parser")
    name, levels = _parse_skill_level_rows(soup)
    icon = soup.select_one("#levels .skill_table .flex-row .item-icon img")
    src = icon.get("src") if icon else None
    if not isinstance(src, str):
        raise ValueError("Wiki skill page has no skill icon")
    icon_url = urljoin("https://masterwork.wiki", src)
    parsed_icon = urlsplit(icon_url)
    if parsed_icon.scheme != "https" or parsed_icon.netloc != "masterwork.wiki":
        raise ValueError("Invalid wiki skill icon URL")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
        async with session.get(icon_url, allow_redirects=False) as response:
            response.raise_for_status()
            if response.status != 200:
                raise ValueError(f"Wiki skill icon returned HTTP {response.status}")
            icon_bytes = await response.content.read(2_000_001)
            if len(icon_bytes) > 2_000_000:
                raise ValueError("Wiki skill icon is too large")
    result = (name, sorted(levels, key=lambda row: row[0]), icon_bytes)
    _cards[skill_url] = result
    return result


def _wrap(text: str, font: FreeTypeFont, width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        while font.getlength(word) > width:
            if current:
                lines.append(current)
                current = ""
            end = 1
            while end < len(word) and font.getlength(word[:end + 1]) <= width:
                end += 1
            lines.append(word[:end])
            word = word[end:]
        candidate = f"{current} {word}" if current else word
        if font.getlength(candidate) > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines or [""]


def render_skill_image(
    name: str,
    levels: list[tuple[int, str, str]],
    icon_bytes: bytes,
    page: int,
) -> tuple[bytes, int, int]:
    if not levels:
        raise ValueError("Skill has no levels")
    font = _font(23)
    label_font = _font(24, bold=True)
    title_font = _font(32, bold=True)
    pages: list[list[tuple[int, list[str], bool]]] = [[]]
    used = HEADER
    for level, description, _ in levels:
        lines = _wrap(description, font, WIDTH - 100)
        continued = False
        while lines:
            available = (MAX_HEIGHT - used - 60) // LINE_HEIGHT
            if available < 1:
                pages.append([])
                used = HEADER
                continue
            chunk, lines = lines[:available], lines[available:]
            pages[-1].append((level, chunk, continued))
            used += 60 + len(chunk) * LINE_HEIGHT
            continued = True
    page = max(0, min(page, len(pages) - 1))
    rows = pages[page]
    height = HEADER + sum(60 + len(lines) * LINE_HEIGHT for _, lines, _ in rows)
    image = Image.new("RGB", (WIDTH, height), "#101119")
    draw = ImageDraw.Draw(image)
    with Image.open(BytesIO(icon_bytes)) as icon:
        icon = icon.convert("RGBA")
        icon.thumbnail((96, 96))
        image.paste(icon, (40, 35), icon)
    draw.text((160, 35), "SKILL PROGRESSION", font=font, fill="#e4b85a")
    title_lines = _wrap(name, title_font, WIDTH - 200)
    if len(title_lines) > 1:
        title_font = _font(23, bold=True)
        title_lines = _wrap(name, title_font, WIDTH - 200)
    if len(title_lines) > 2:
        raise ValueError("Skill name is too long to render")
    for index, line in enumerate(title_lines):
        draw.text((160, 70 + index * 30), line, font=title_font, fill="#f3f0e9")
    draw.text((40, 145), f"Levels · {page + 1}/{len(pages)}", font=font, fill="#aaa8b8")
    y = HEADER
    for level, lines, continued in rows:
        height_row = 60 + len(lines) * LINE_HEIGHT
        draw.rounded_rectangle((35, y, WIDTH - 35, y + height_row - 8),
                               radius=10, fill="#1d1e29")
        label = f"Lv. {level}" + (" (continued)" if continued else "")
        draw.text((50, y + 8), label, font=label_font, fill="#e4b85a")
        for index, line in enumerate(lines):
            draw.text((50, y + 42 + index * LINE_HEIGHT), line, font=font, fill="#f3f0e9")
        y += height_row
    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue(), page, len(pages)


async def skill_image(skill_url: str, page: int) -> tuple[bytes, int, int]:
    name, levels, icon = await get_skill_card(skill_url)
    return await asyncio.to_thread(render_skill_image, name, levels, icon, page)
