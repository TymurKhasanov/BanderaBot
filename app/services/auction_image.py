import math
from html import unescape
from io import BytesIO
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from PIL.ImageFont import FreeTypeFont

from app.utils.formatting import balance_value


LOTS_PER_IMAGE = 24
WIDTH = 1200
CARD_HEIGHT = 184
HEADER_HEIGHT = 188
MARGIN = 40
GAP = 20
CARD_WIDTH = (WIDTH - 2 * MARGIN - GAP) // 2


def time_left(auction: dict[str, Any]) -> str | None:
    seconds = auction.get("secondsLeft")
    if not isinstance(seconds, (int, float)):
        return None
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds} с"
    minutes = seconds // 60
    return f"{minutes // 60} год {minutes % 60} хв"


def image_lots(
    auctions: list[dict[str, Any]], pool: str, lot_filter: str
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    return [
        (auction, lot)
        for auction in auctions
        if auction.get("status") == "OPEN" and auction.get("pool") == pool
        for lot in (auction.get("lots") or [])
        if lot_filter == "all" or lot.get("bidders") == 0
    ]


def _font(size: int, bold: bool = False) -> FreeTypeFont:
    names = (
        ("DejaVuSans-Bold.ttf", "arialbd.ttf", "LiberationSans-Bold.ttf")
        if bold else
        ("DejaVuSans.ttf", "arial.ttf", "LiberationSans-Regular.ttf")
    )
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    if bold:
        return _font(size)
    raise RuntimeError("A Cyrillic font is required; install fonts-dejavu-core")


def _fit(text: str, font: FreeTypeFont, width: int) -> str:
    text = " ".join(text.split())
    if font.getlength(text) <= width:
        return text
    while text and font.getlength(text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


def render_pool_image(
    auctions: list[dict[str, Any]],
    rosters: list[dict[str, Any]],
    pool: str,
    lot_filter: str,
    page: int,
) -> tuple[bytes, int, int]:
    lots = image_lots(auctions, pool, lot_filter)
    pages = max(1, math.ceil(len(lots) / LOTS_PER_IMAGE))
    page = max(0, min(page, pages - 1))
    visible = lots[page * LOTS_PER_IMAGE:(page + 1) * LOTS_PER_IMAGE]
    rows = max(1, math.ceil(len(visible) / 2))
    height = HEADER_HEIGHT + rows * CARD_HEIGHT + (rows - 1) * GAP + MARGIN
    image = Image.new("RGB", (WIDTH, height), "#101119")
    draw = ImageDraw.Draw(image)
    regular = _font(23)
    small = _font(19)
    heading = _font(36, bold=True)
    title_font = _font(25, bold=True)
    accent = "#e4b85a" if pool == "NORMAL" else "#a99cf4"
    pool_title = "ЗВИЧАЙНИЙ ПУЛ" if pool == "NORMAL" else "ЕПІЧНИЙ ПУЛ"
    draw.rounded_rectangle((MARGIN, 35, MARGIN + 8, 118), radius=4, fill=accent)
    draw.text((MARGIN + 25, 30), "UA SQUAD  /  АУКЦІОНИ", font=small, fill=accent)
    draw.text((MARGIN + 25, 58), pool_title, font=heading, fill="#f3f0e9")
    filter_title = "Без ставок" if lot_filter == "empty" else "Усі лоти"
    draw.text(
        (MARGIN + 25, 115),
        f"{filter_title}: {len(lots)}  ·  Сторінка {page + 1}/{pages}  ·  Час на момент оновлення",
        font=small,
        fill="#aaa8b8",
    )
    roster_names = {str(roster.get("id")): roster.get("name") for roster in rosters}
    for index, (auction, lot) in enumerate(visible):
        x = MARGIN + (index % 2) * (CARD_WIDTH + GAP)
        y = HEADER_HEIGHT + (index // 2) * (CARD_HEIGHT + GAP)
        draw.rounded_rectangle(
            (x, y, x + CARD_WIDTH, y + CARD_HEIGHT),
            radius=14,
            fill="#1d1e29",
            outline="#3d3b49",
            width=2,
        )
        auction_title = str(auction.get("title") or "Без назви")
        remaining = time_left(auction)
        auction_line = auction_title + (f"  ·  {remaining}" if remaining else "")
        draw.text((x + 18, y + 13), _fit(auction_line, small, CARD_WIDTH - 36),
                  font=small, fill=accent)
        title = str(lot.get("title") or "Без назви")
        draw.text((x + 18, y + 44), _fit(title, title_font, CARD_WIDTH - 36),
                  font=title_font, fill="#f3f0e9")
        bidders = lot.get("bidders")
        bid = lot.get("topBid")
        if bid is not None:
            bid_text = f"Ставка: {unescape(balance_value(bid))} DKP"
        elif bidders == 0:
            bid_text = "Ставок немає"
        else:
            bid_text = "Ставка: невідомо"
        if bidders is not None:
            bid_text += f"  ·  Учасників: {bidders}"
        draw.text((x + 18, y + 83), _fit(bid_text, regular, CARD_WIDTH - 36),
                  font=regular, fill="#e1dfeb")
        bidder = lot.get("topBidderName")
        roster_name = roster_names.get(str(lot.get("topBidderRosterId")))
        leader_text = f"Лідер: {bidder}" if bidder else "Лідер: —"
        roster_text = f"Ростер: {roster_name}" if roster_name else "Ростер: —"
        draw.text((x + 18, y + 117), _fit(leader_text, small, CARD_WIDTH - 36),
                  font=small, fill="#aaa8b8")
        draw.text((x + 18, y + 146), _fit(roster_text, small, CARD_WIDTH - 36),
                  font=small, fill="#aaa8b8")
    if not visible:
        message = "Лотів без ставок немає" if lot_filter == "empty" else "Відкритих лотів немає"
        draw.text((MARGIN + 18, HEADER_HEIGHT + 35), message, font=title_font, fill="#aaa8b8")
    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue(), page, pages
