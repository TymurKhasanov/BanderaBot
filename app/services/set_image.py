import asyncio
import re
from io import BytesIO

import aiohttp
from PIL import Image, ImageDraw

from app.services.armor_sets import BASE_URL, ArmorSet
from app.services.auction_image import _font
from app.services.skill_image import _wrap


WIDTH = 1000
MAX_HEIGHT = 8000


async def get_set_icon(item: ArmorSet) -> bytes:
    icon = item.get("icon")
    if not isinstance(icon, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", icon):
        raise ValueError("Armor set has no valid icon")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
        async with session.get(
            f"{BASE_URL}/combat/icons/{icon}.png", allow_redirects=False
        ) as response:
            response.raise_for_status()
            if response.status != 200:
                raise ValueError(f"Armor set icon returned HTTP {response.status}")
            data = bytearray()
            async for chunk in response.content.iter_chunked(64 * 1024):
                data.extend(chunk)
                if len(data) > 2_000_000:
                    raise ValueError("Armor set icon is too large")
    return bytes(data)


def render_set_image(item: ArmorSet, icon_bytes: bytes) -> bytes:
    if not item["effects"]:
        raise ValueError("Armor set has no effects")
    regular = _font(23)
    title_font = _font(32, bold=True)
    effect_font = _font(24, bold=True)
    small = _font(20)
    title_lines = _wrap(item["name"], title_font, WIDTH - 200)
    header_height = max(180, 90 + len(title_lines) * 40)
    sections = []
    for effect in item["effects"]:
        label = _wrap(effect["name"], effect_font, WIDTH - 100)
        description = [
            line
            for paragraph in effect["description"].splitlines()
            for line in _wrap(paragraph, regular, WIDTH - 100)
        ]
        if not description:
            raise ValueError("Armor set effect has no description")
        sections.append((label, description))
    height = header_height + 30 + sum(
        40 + 32 * (len(label) + len(description)) for label, description in sections
    )
    if height > MAX_HEIGHT:
        raise ValueError("Armor set image exceeds Telegram size limits")
    image = Image.new("RGB", (WIDTH, height), "#101119")
    draw = ImageDraw.Draw(image)
    with Image.open(BytesIO(icon_bytes)) as icon:
        icon = icon.convert("RGBA")
        icon.thumbnail((96, 96))
        image.paste(icon, (40, 35), icon)
    draw.text((160, 35), f"ARMOR SET  /  GRADE {item['grade']}", font=small, fill="#e4b85a")
    for index, line in enumerate(title_lines):
        draw.text((160, 70 + index * 40), line, font=title_font, fill="#f3f0e9")
    y = header_height
    for label, description in sections:
        section_height = 40 + 32 * (len(label) + len(description))
        draw.rounded_rectangle(
            (35, y, WIDTH - 35, y + section_height - 10),
            radius=10, fill="#1d1e29",
        )
        text_y = y + 10
        for line in label:
            draw.text((50, text_y), line, font=effect_font, fill="#e4b85a")
            text_y += 32
        for line in description:
            draw.text((50, text_y), line, font=regular, fill="#f3f0e9")
            text_y += 32
        y += section_height
    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


async def set_image(item: ArmorSet) -> bytes:
    icon = await get_set_icon(item)
    return await asyncio.to_thread(render_set_image, item, icon)
