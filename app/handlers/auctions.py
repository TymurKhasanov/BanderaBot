import asyncio
import logging
from html import escape
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    Message,
)

from app.keyboards.dcp_rosters import callback_data
from app.services.auction_image import render_pool_image, time_left
from app.services.dcp_api import dcp_api
from app.utils.formatting import balance_value


router = Router()
logger = logging.getLogger("banderabot")

POOLS = {"NORMAL": "💵 Звичайний пул", "EPIC": "💎 Епічний пул"}
PAGE_SIZE = 5


def pool_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=f"auc:i:{pool}:all:0")]
        for pool, label in POOLS.items()
    ])


def page_slice(items: list[dict[str, Any]], page: int) -> tuple[list[dict[str, Any]], int, int]:
    pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, pages - 1))
    return items[page * PAGE_SIZE:(page + 1) * PAGE_SIZE], page, pages


def page_buttons(prefix: str, page: int, pages: int) -> list[InlineKeyboardButton]:
    buttons = []
    if page > 0:
        buttons.append(InlineKeyboardButton(text="⬅️", callback_data=f"{prefix}:{page - 1}"))
    if page + 1 < pages:
        buttons.append(InlineKeyboardButton(text="➡️", callback_data=f"{prefix}:{page + 1}"))
    return buttons


def auction_list(
    auctions: list[dict[str, Any]], pool: str, page: int
) -> tuple[str, InlineKeyboardMarkup]:
    selected = [
        auction for auction in auctions
        if auction.get("status") == "OPEN" and auction.get("pool") == pool
    ]
    visible, page, pages = page_slice(selected, page)
    text = f"🏷️ <b>{POOLS[pool]}</b>\n\n"
    text += f"Відкритих аукціонів: {len(selected)}"
    if not selected:
        text += "\nЗараз відкритих аукціонів немає."
    elif pages > 1:
        text += f"\nСторінка {page + 1}/{pages}"

    keyboard = []
    for auction in visible:
        auction_id = auction.get("id")
        if auction_id is None:
            raise ValueError("DCP auction is missing id")
        title = str(auction.get("title") or "Без назви")[:80]
        count = len(auction.get("lots") or [])
        remaining = time_left(auction)
        keyboard.append([InlineKeyboardButton(
            text=f"{title} · {count} лотів" + (f" · {remaining}" if remaining else ""),
            callback_data=callback_data("auc:a", f"{auction_id}:all:0"),
        )])
    navigation = page_buttons(f"auc:p:{pool}", page, pages)
    if navigation:
        keyboard.append(navigation)
    keyboard.append([
        InlineKeyboardButton(text="🔄 Оновити", callback_data=f"auc:p:{pool}:{page}"),
        InlineKeyboardButton(text="⬅️ Пули", callback_data="auc:menu"),
    ])
    return text, InlineKeyboardMarkup(inline_keyboard=keyboard)


def auction_url(auction_id: str) -> str:
    base = urlsplit(dcp_api.base_url)
    if base.scheme not in {"http", "https"} or not base.netloc:
        raise ValueError("DCP API URL must be an absolute HTTP URL")
    return urlunsplit((base.scheme, base.netloc, f"/auctions/{quote(auction_id, safe='')}", "", ""))


def auction_detail(
    auction: dict[str, Any],
    rosters: list[dict[str, Any]],
    lot_filter: str,
    page: int,
) -> tuple[str, InlineKeyboardMarkup]:
    auction_id = str(auction["id"])
    pool = str(auction["pool"])
    lots = auction.get("lots") or []
    selected = [lot for lot in lots if lot.get("bidders") == 0] if lot_filter == "empty" else lots
    visible, page, pages = page_slice(selected, page)
    roster_names = {str(roster.get("id")): roster.get("name") for roster in rosters}
    title = escape(str(auction.get("title") or "Без назви")[:120])
    lines = [f"🏷️ <b>{title}</b>", POOLS[pool]]
    remaining = time_left(auction)
    if remaining:
        lines.append(f"⏳ Залишилось: {remaining} (на момент оновлення)")
    lines.append(f"Лоти: {len(selected)} · сторінка {page + 1}/{pages}")
    if not visible:
        lines.extend(("", "Лотів без ставок немає." if lot_filter == "empty" else "Лотів немає."))
    for lot in visible:
        lines.extend(("", f"💎 <b>{escape(str(lot.get('title') or 'Без назви')[:120])}</b>"))
        bidders = lot.get("bidders")
        top_bid = lot.get("topBid")
        if top_bid is not None:
            lines.append(f"💰 Ставка: {balance_value(top_bid)} DKP")
        elif bidders == 0:
            lines.append("💰 Ставок немає")
        else:
            lines.append("💰 Ставка: невідомо")
        if bidders is not None:
            lines.append(f"👥 Учасників: {escape(str(bidders))}")
        bidder = lot.get("topBidderName")
        if bidder:
            lines.append(f"🏆 Лідер: {escape(str(bidder)[:100])}")
        roster_name = roster_names.get(str(lot.get("topBidderRosterId")))
        if roster_name:
            lines.append(f"👥 Ростер: {escape(str(roster_name)[:100])}")

    prefix = f"auc:a:{auction_id}:{lot_filter}"
    navigation = page_buttons(prefix, page, pages)
    keyboard = [[
        InlineKeyboardButton(text=("✓ " if lot_filter == "all" else "") + "Усі",
                             callback_data=callback_data("auc:a", f"{auction_id}:all:0")),
        InlineKeyboardButton(text=("✓ " if lot_filter == "empty" else "") + "Без ставок",
                             callback_data=callback_data("auc:a", f"{auction_id}:empty:0")),
    ]]
    if navigation:
        keyboard.append(navigation)
    keyboard.extend([
        [InlineKeyboardButton(text="🌐 Відкрити на сайті", url=auction_url(auction_id))],
        [
            InlineKeyboardButton(text="🔄 Оновити", callback_data=callback_data(prefix, page)),
            InlineKeyboardButton(text="⬅️ Аукціони", callback_data=f"auc:p:{pool}:0"),
        ],
    ])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=keyboard)


def image_keyboard(pool: str, lot_filter: str, page: int, pages: int) -> InlineKeyboardMarkup:
    keyboard = [[
        InlineKeyboardButton(
            text=("✓ " if lot_filter == "all" else "") + "Усі",
            callback_data=f"auc:i:{pool}:all:0",
        ),
        InlineKeyboardButton(
            text=("✓ " if lot_filter == "empty" else "") + "Без ставок",
            callback_data=f"auc:i:{pool}:empty:0",
        ),
    ]]
    navigation = page_buttons(f"auc:i:{pool}:{lot_filter}", page, pages)
    if navigation:
        keyboard.append(navigation)
    other_pool = "EPIC" if pool == "NORMAL" else "NORMAL"
    keyboard.extend([
        [InlineKeyboardButton(text="📋 Аукціони та посилання", callback_data=f"auc:p:{pool}:0")],
        [
            InlineKeyboardButton(text="🔄 Оновити", callback_data=f"auc:i:{pool}:{lot_filter}:{page}"),
            InlineKeyboardButton(text=POOLS[other_pool], callback_data=f"auc:i:{other_pool}:all:0"),
        ],
    ])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


async def show_pool_image(callback: CallbackQuery, parts: list[str]) -> None:
    if (
        callback.message is None
        or len(parts) != 5
        or parts[2] not in POOLS
        or parts[3] not in {"all", "empty"}
        or not parts[4].isdigit()
    ):
        await callback.answer("Некоректний запит.", show_alert=True)
        return
    pool, lot_filter = parts[2], parts[3]
    try:
        items = await dcp_api.get_auctions()
        rosters = await dcp_api.get_rosters()
        image, page, pages = await asyncio.to_thread(
            render_pool_image, items, rosters, pool, lot_filter, int(parts[4])
        )
    except Exception:
        logger.exception("Failed to render DCP auction image")
        await callback.answer("❌ Не вдалося створити зображення лотів.", show_alert=True)
        return
    photo = BufferedInputFile(image, filename="auctions.png")
    keyboard = image_keyboard(pool, lot_filter, page, pages)
    caption = f"🏷️ {POOLS[pool]} · сторінка {page + 1}/{pages}"
    try:
        if callback.message.photo:
            await callback.message.edit_media(
                InputMediaPhoto(media=photo, caption=caption), reply_markup=keyboard
            )
        else:
            await callback.message.answer_photo(photo, caption=caption, reply_markup=keyboard)
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise
    await callback.answer()


@router.message(F.text == "🏷️ Лоти")
async def auctions(message: Message) -> None:
    await message.answer("🏷️ <b>Оберіть пул</b>", reply_markup=pool_keyboard())


@router.callback_query(F.data.startswith("auc:"))
async def auctions_callback(callback: CallbackQuery) -> None:
    if callback.message is None or not callback.data:
        await callback.answer("Повідомлення недоступне.", show_alert=True)
        return

    parts = callback.data.split(":")
    if len(parts) > 1 and parts[1] == "i":
        await show_pool_image(callback, parts)
        return
    if parts == ["auc", "menu"]:
        text, keyboard = "🏷️ <b>Оберіть пул</b>", pool_keyboard()
    else:
        valid_pool = len(parts) == 4 and parts[1] == "p" and parts[2] in POOLS
        valid_auction = len(parts) == 5 and parts[1] == "a" and parts[3] in {"all", "empty"}
        if not (valid_pool or valid_auction) or not parts[-1].isdigit():
            await callback.answer("Некоректний запит.", show_alert=True)
            return
        try:
            items = await dcp_api.get_auctions()
            if valid_pool:
                text, keyboard = auction_list(items, parts[2], int(parts[-1]))
            else:
                auction = next(
                    (item for item in items if str(item.get("id")) == parts[2]
                     and item.get("status") == "OPEN" and item.get("pool") in POOLS),
                    None,
                )
                if auction is None:
                    await callback.answer("Аукціон вже закрито або не знайдено.", show_alert=True)
                    return
                rosters = await dcp_api.get_rosters()
                text, keyboard = auction_detail(auction, rosters, parts[3], int(parts[-1]))
        except Exception:
            logger.exception("Failed to retrieve DCP auctions")
            await callback.answer("❌ Сервіс лотів тимчасово недоступний.", show_alert=True)
            return

    try:
        if callback.message.photo:
            await callback.message.answer(text, reply_markup=keyboard)
        else:
            await callback.message.edit_text(text, reply_markup=keyboard)
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise
    await callback.answer()
