import logging
from html import escape

from aiogram import F, Router
from aiogram.types import BufferedInputFile, CallbackQuery

from app.keyboards.sets import set_details_keyboard, sets_grades_keyboard, sets_list_keyboard
from app.services.armor_sets import ArmorSet, get_armor_sets
from app.services.set_image import set_image


router = Router()
logger = logging.getLogger("banderabot")


def set_details_text(item: ArmorSet) -> str:
    lines = [f"🛡 <b>{escape(item['name'])}</b> · Grade {escape(item['grade'])}"]
    for effect in item["effects"]:
        lines.extend(("", f"<b>{escape(effect['name'])}</b>", escape(effect["description"])))
    return "\n".join(lines)


@router.callback_query(F.data == "sets")
async def sets_grades(callback: CallbackQuery) -> None:
    if callback.message is None:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    await callback.answer("Loading sets…")
    try:
        items = await get_armor_sets()
    except Exception:
        logger.exception("Failed to load armor sets")
        await callback.message.answer("❌ Could not load sets from Planner.")
        return
    await callback.message.edit_text(
        "🛡 <b>Sets</b>\n\nChoose a grade:",
        reply_markup=sets_grades_keyboard(items),
    )


@router.callback_query(F.data.startswith("sets:g:"))
async def sets_list(callback: CallbackQuery) -> None:
    if callback.message is None or not callback.data:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    parts = callback.data.split(":")
    if len(parts) != 4 or not parts[3].isdigit():
        await callback.answer("Invalid page.", show_alert=True)
        return
    grade = parts[2]
    try:
        items = await get_armor_sets()
        if not any(item["grade"] == grade for item in items):
            await callback.answer("Grade not found.", show_alert=True)
            return
        keyboard, page, pages = sets_list_keyboard(items, grade, int(parts[3]))
    except Exception:
        logger.exception("Failed to load armor set list")
        await callback.answer("❌ Could not load sets from Planner.", show_alert=True)
        return
    text = f"🛡 <b>Grade {escape(grade)} sets</b> · {page + 1}/{pages}\n\nChoose a set:"
    if callback.message.photo:
        await callback.message.answer(text, reply_markup=keyboard)
    else:
        await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()


@router.callback_query(F.data.startswith("sets:s:"))
async def set_selected(callback: CallbackQuery) -> None:
    if callback.message is None or not callback.data:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    parts = callback.data.split(":")
    if len(parts) != 5 or not parts[3].isdigit() or not parts[4].isdigit():
        await callback.answer("Invalid set.", show_alert=True)
        return
    grade, page, set_id = parts[2], int(parts[3]), parts[4]
    try:
        items = await get_armor_sets()
    except Exception:
        logger.exception("Failed to load armor set details")
        await callback.answer("❌ Could not load sets from Planner.", show_alert=True)
        return
    item = next((item for item in items if item["id"] == set_id and item["grade"] == grade), None)
    if item is None:
        await callback.answer("Set not found.", show_alert=True)
        return
    await callback.answer("Creating set image…")
    keyboard = set_details_keyboard(grade, page)
    try:
        image = await set_image(item)
    except Exception:
        logger.exception("Failed to render armor set image for %s", set_id)
        await callback.message.answer(
            "❌ Could not create the set image.\n\n" + set_details_text(item),
            reply_markup=keyboard,
        )
        return
    await callback.message.answer_photo(
        BufferedInputFile(image, filename="set.png"),
        caption=f"🛡 {item['name']} · Grade {item['grade']}",
        parse_mode=None,
        reply_markup=keyboard,
    )
