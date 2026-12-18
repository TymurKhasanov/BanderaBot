import logging
from html import escape

from aiogram import F, Router
from aiogram.types import BufferedInputFile, CallbackQuery, InputMediaPhoto, Message

from app.keyboards.skills import (
    categories_keyboard,
    professions_keyboard,
    races_keyboard,
    sets_skills_keyboard,
    skill_image_keyboard,
    skill_keyboard,
    skill_level_keyboard,
    skill_professions_keyboard,
    skill_profession_levels_keyboard,
    skill_types_keyboard,
    skills_keyboard,
)
from app.services.skill_image import skill_image
from app.services.wiki_classes import get_classes
from app.services.wiki_skills import (
    get_skill_progression,
    get_skills,
    skill_level_for_profession,
)

router = Router()
logger = logging.getLogger("banderabot")

ACTIVE_CATEGORIES = [
    "Physical",
    "Magical",
    "Buff",
    "Debuff",
    "Toggle",
    "Item",
]

RACE_TITLES = {
    "human": "👤 Human",
    "elf": "🧝 Elf",
    "dark_elf": "🌑 Dark Elf",
    "orc": "💪 Orc",
    "dwarf": "🔨 Dwarf",
}


@router.message(F.text == "⚔️ Sets / Skills")
async def sets_skills_menu(message: Message):
    await message.answer(
        "⚔️ <b>Sets / Skills</b>\n\nChoose a section:",
        reply_markup=sets_skills_keyboard(),
    )


@router.callback_query(F.data == "sets_skills")
async def sets_skills_back(callback: CallbackQuery):
    if callback.message is None:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    await callback.message.edit_text(
        "⚔️ <b>Sets / Skills</b>\n\nChoose a section:",
        reply_markup=sets_skills_keyboard(),
    )
    await callback.answer()


@router.message(F.text == "⚔️ Skills")
async def skills_menu(message: Message):
    await message.answer(
        "⚔️ <b>Choose a race</b>",
        reply_markup=races_keyboard(),
    )


@router.callback_query(F.data == "skills")
async def skills_back(callback: CallbackQuery):
    if callback.message is None:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    if callback.message.photo:
        await callback.message.answer("⚔️ <b>Choose a race</b>", reply_markup=races_keyboard())
    else:
        await callback.message.edit_text("⚔️ <b>Choose a race</b>", reply_markup=races_keyboard())
    await callback.answer()


@router.callback_query(F.data.startswith("race:"))
async def race_selected(callback: CallbackQuery):
    if callback.message is None or not callback.data:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    _, race = callback.data.split(":", 1)

    if race not in RACE_TITLES:
        await callback.answer("Unknown race.", show_alert=True)
        return
    try:
        classes = await get_classes()
    except Exception:
        logger.exception("Failed to retrieve wiki classes")
        await callback.answer("❌ Wiki is temporarily unavailable.", show_alert=True)
        return

    await callback.message.edit_text(
        f"{RACE_TITLES[race]}\n\n<b>Choose a profession</b>",
        reply_markup=professions_keyboard(
            race,
            classes[race],
        ),
    )

    await callback.answer()


@router.callback_query(F.data.startswith("class:"))
async def class_selected(callback: CallbackQuery):
    if callback.message is None or not callback.data:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    _, race, class_slug = callback.data.split(":", 2)

    try:
        await get_skills(class_slug)
    except Exception:
        logger.exception("Failed to retrieve skills for %s", class_slug)
        await callback.answer("❌ Could not load skills.", show_alert=True)
        return

    await callback.message.edit_text(
        "⚔️ <b>Choose a skill type</b>",
        reply_markup=skill_types_keyboard(
            race,
            class_slug,
        ),
    )

    await callback.answer()


@router.callback_query(F.data.startswith("type:"))
async def type_selected(callback: CallbackQuery):
    if callback.message is None or not callback.data:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    _, race, class_slug, skill_type = callback.data.split(":", 3)

    try:
        skills = await get_skills(class_slug)
    except Exception:
        logger.exception("Failed to retrieve skills for %s", class_slug)
        await callback.answer("❌ Could not load skills.", show_alert=True)
        return

    if skill_type == "active":
        categories = [
            category
            for category in skills.keys()
            if category in ACTIVE_CATEGORIES
        ]

        title = "🟢 <b>Active Skills</b>\n\nChoose a category:"

    else:
        categories = [
            category
            for category in skills.keys()
            if category not in ACTIVE_CATEGORIES
        ]

        title = "🛡 <b>Passive Skills</b>\n\nChoose a category:"

    await callback.message.edit_text(
        title,
        reply_markup=categories_keyboard(
            categories,
            race,
            class_slug,
            skill_type,
        ),
    )

    await callback.answer()


@router.callback_query(F.data.startswith("cat:"))
async def category_selected(callback: CallbackQuery):
    if callback.message is None or not callback.data:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    _, race, class_slug, skill_type, category = callback.data.split(":", 4)

    try:
        skills = await get_skills(class_slug)
    except Exception:
        logger.exception("Failed to retrieve skills for %s", class_slug)
        await callback.answer("❌ Could not load skills.", show_alert=True)
        return

    text = f"📚 <b>{escape(category)}</b>\n\nChoose a skill:"
    keyboard = skills_keyboard(skills.get(category, []), race, class_slug, skill_type)
    if callback.message.photo:
        await callback.message.answer(text, reply_markup=keyboard)
    else:
        await callback.message.edit_text(text, reply_markup=keyboard)

    await callback.answer()


def _find_skill(
    skills: dict[str, list[dict[str, str]]],
    identifier: str,
) -> tuple[dict[str, str] | None, str | None]:
    for category, items in skills.items():
        for skill in items:
            if skill["slug"].split("-", 1)[0] == identifier:
                return skill, category
    return None, None


async def _show_skill_professions(
    message: Message,
    race: str,
    class_slug: str,
    skill: dict[str, str],
    category: str,
    page: int = 0,
) -> None:
    skill_type = "active" if category in ACTIVE_CATEGORIES else "passive"
    try:
        progression = await get_skill_progression(skill["url"])
    except Exception:
        logger.exception("Failed to retrieve skill levels for %s", skill["slug"])
        text = "❌ Could not load skill levels from Wiki."
        keyboard = skill_keyboard(skill, race, class_slug, skill_type, category)
        if message.photo:
            await message.answer(text, reply_markup=keyboard)
        else:
            await message.edit_text(text, reply_markup=keyboard)
        return

    has_requirements = any(
        level["requirements"] for level in progression["levels"]
    )
    text = (
        f"⚔️ <b>{escape(progression['name'])}</b>\n\n"
        "Choose a profession:"
        if has_requirements
        else (
            f"⚔️ <b>{escape(progression['name'])}</b>\n\n"
            "Wiki does not list professions or learning levels for this skill."
        )
    )
    keyboard = skill_professions_keyboard(
        progression["levels"],
        skill,
        race,
        class_slug,
        skill_type,
        category,
        page,
    )
    if message.photo:
        await message.answer(text, reply_markup=keyboard)
    else:
        await message.edit_text(text, reply_markup=keyboard)


async def _show_skill_image(
    message: Message,
    race: str,
    class_slug: str,
    skill: dict[str, str],
    category: str,
    page: int,
) -> None:
    image, page, pages = await skill_image(skill["url"], page)
    keyboard = skill_image_keyboard(
        skill, race, class_slug,
        "active" if category in ACTIVE_CATEGORIES else "passive",
        category, page, pages,
    )
    photo = BufferedInputFile(image, filename="skill.png")
    caption = f"⚔️ {skill['name']} · {page + 1}/{pages}"
    if message.photo:
        await message.edit_media(
            InputMediaPhoto(media=photo, caption=caption, parse_mode=None),
            reply_markup=keyboard,
        )
    else:
        await message.answer_photo(photo, caption=caption, parse_mode=None, reply_markup=keyboard)


async def _show_skill_profession_levels(
    message: Message,
    race: str,
    source_class_slug: str,
    skill: dict[str, str],
    category: str,
    class_id: str,
    page: int = 0,
) -> None:
    skill_type = "active" if category in ACTIVE_CATEGORIES else "passive"
    try:
        progression = await get_skill_progression(skill["url"])
    except Exception:
        logger.exception("Failed to retrieve skill levels for %s", skill["slug"])
        await message.edit_text(
            "❌ Could not load profession levels from Wiki.",
            reply_markup=skill_keyboard(
                skill,
                race,
                source_class_slug,
                skill_type,
                category,
            ),
        )
        return

    profession = next(
        (
            requirement
            for level in progression["levels"]
            for requirement in level["requirements"]
            if requirement["class_id"] == class_id
        ),
        None,
    )
    if profession is None:
        await message.edit_text(
            "Wiki did not list levels for this profession.",
            reply_markup=skill_professions_keyboard(
                progression["levels"],
                skill,
                race,
                source_class_slug,
                skill_type,
                category,
            ),
        )
        return

    await message.edit_text(
        f"⚔️ <b>{escape(progression['name'])}</b>\n"
        f"🧝 <b>{escape(profession['class_name'])}</b>\n\n"
        "Choose a profession level:",
        reply_markup=skill_profession_levels_keyboard(
            progression["levels"],
            skill,
            race,
            source_class_slug,
            class_id,
            skill_type,
            category,
            page,
        ),
    )


@router.callback_query(F.data.startswith("skill:"))
async def skill_selected(callback: CallbackQuery):
    if callback.message is None or not callback.data:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    _, race, class_slug, skill_slug = callback.data.split(":", 3)

    try:
        skills = await get_skills(class_slug)
    except Exception:
        logger.exception("Failed to retrieve skills for %s", class_slug)
        await callback.answer("❌ Could not load skill.", show_alert=True)
        return

    skill, category = next(
        (
            (item, cat)
            for cat, items in skills.items()
            for item in items
            if item["slug"] == skill_slug
        ),
        (None, None),
    )

    if skill is None or category is None:
        await callback.answer(
            "Skill not found.",
            show_alert=True,
        )
        return

    await callback.answer("Loading skill levels from Wiki…")
    try:
        await _show_skill_image(callback.message, race, class_slug, skill, category, 0)
    except Exception:
        logger.exception("Failed to render skill image for %s", skill_slug)
        await callback.message.answer(
            "❌ Could not create the skill image from Wiki.",
            reply_markup=skill_image_keyboard(
                skill, race, class_slug,
                "active" if category in ACTIVE_CATEGORIES else "passive",
                category, 0, 1,
            ),
        )


@router.callback_query(F.data.startswith("skimage:"))
async def skill_image_selected(callback: CallbackQuery):
    if callback.message is None or not callback.data:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    _, race, class_slug, skill_id, page_text = callback.data.split(":", 4)
    if race not in RACE_TITLES or not page_text.isdigit():
        await callback.answer("Invalid page.", show_alert=True)
        return
    await callback.answer()
    try:
        skills = await get_skills(class_slug)
        skill, category = _find_skill(skills, skill_id)
        if skill is None or category is None:
            await callback.message.answer("Skill not found.")
            return
        await _show_skill_image(callback.message, race, class_slug, skill, category, int(page_text))
    except Exception:
        logger.exception("Failed to display skill image for %s", skill_id)
        await callback.message.answer("❌ Could not create the skill image from Wiki.")


@router.callback_query(F.data.startswith("skprofs:"))
async def skill_professions_selected(callback: CallbackQuery):
    if callback.message is None or not callback.data:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    _, race, class_slug, skill_id = callback.data.split(":", 3)
    if race not in RACE_TITLES:
        await callback.answer("Invalid race.", show_alert=True)
        return
    try:
        skills = await get_skills(class_slug)
    except Exception:
        logger.exception("Failed to retrieve skills for %s", class_slug)
        await callback.answer("❌ Could not load skill.", show_alert=True)
        return
    skill, category = _find_skill(skills, skill_id)
    if skill is None or category is None:
        await callback.answer("Skill not found.", show_alert=True)
        return
    await callback.answer("Loading skill levels from Wiki…")
    await _show_skill_professions(callback.message, race, class_slug, skill, category)


@router.callback_query(F.data.startswith("sklevels:"))
async def skill_profession_selected(callback: CallbackQuery):
    if callback.message is None or not callback.data:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    _, race, class_slug, skill_id, class_id, page_text = callback.data.split(":", 5)
    if (
        race not in RACE_TITLES
        or not class_id.isdigit()
        or not page_text.isdigit()
    ):
        await callback.answer("Invalid profession or page.", show_alert=True)
        return

    try:
        skills = await get_skills(class_slug)
    except Exception:
        logger.exception("Failed to retrieve skills for %s", class_slug)
        await callback.answer("❌ Could not load skill.", show_alert=True)
        return

    skill, category = _find_skill(skills, skill_id)
    if skill is None or category is None:
        await callback.answer("Skill not found.", show_alert=True)
        return

    await callback.answer()
    await _show_skill_profession_levels(
        callback.message,
        race,
        class_slug,
        skill,
        category,
        class_id,
        int(page_text),
    )


@router.callback_query(F.data.startswith("skpage:"))
async def skill_page_selected(callback: CallbackQuery):
    if callback.message is None or not callback.data:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    _, race, class_slug, skill_id, page_text = callback.data.split(":", 4)
    if race not in RACE_TITLES or not page_text.isdigit():
        await callback.answer("Invalid page.", show_alert=True)
        return

    try:
        skills = await get_skills(class_slug)
    except Exception:
        logger.exception("Failed to retrieve skills for %s", class_slug)
        await callback.answer("❌ Could not load skill.", show_alert=True)
        return

    skill, category = _find_skill(skills, skill_id)
    if skill is None or category is None:
        await callback.answer("Skill not found.", show_alert=True)
        return

    await callback.answer()
    await _show_skill_professions(
        callback.message,
        race,
        class_slug,
        skill,
        category,
        int(page_text),
    )


@router.callback_query(F.data.startswith("sklv:"))
async def skill_level_selected(callback: CallbackQuery):
    if callback.message is None or not callback.data:
        await callback.answer("Message unavailable.", show_alert=True)
        return
    (
        _,
        race,
        source_class_slug,
        skill_id,
        class_id,
        character_level_text,
        profession_page_text,
    ) = (
        callback.data.split(":", 6)
    )
    if (
        race not in RACE_TITLES
        or not class_id.isdigit()
        or not character_level_text.isdigit()
        or not profession_page_text.isdigit()
    ):
        await callback.answer("Invalid profession level.", show_alert=True)
        return
    character_level = int(character_level_text)
    profession_page = int(profession_page_text)

    try:
        skills = await get_skills(source_class_slug)
        skill, category = _find_skill(skills, skill_id)
        if skill is None or category is None:
            await callback.answer("Skill not found.", show_alert=True)
            return
        progression = await get_skill_progression(skill["url"])
    except Exception:
        logger.exception("Failed to load skill level %s", skill_id)
        await callback.answer("❌ Could not load skill level.", show_alert=True)
        return

    selected_level = skill_level_for_profession(
        progression["levels"],
        class_id,
        character_level,
    )
    if selected_level is None:
        await callback.answer(
            "Wiki did not find a skill level available to this profession.",
            show_alert=True,
        )
        return

    requirement = next(
        requirement
        for requirement in selected_level["requirements"]
        if requirement["class_id"] == class_id
        and requirement["character_level"] <= character_level
    )
    skill_type = "active" if category in ACTIVE_CATEGORIES else "passive"
    await callback.message.edit_text(
        f"🧝 <b>{escape(requirement['class_name'])} · Character Lv. {character_level}</b>\n"
        f"⚔️ <b>{escape(progression['name'])}</b>\n"
        f"📈 Skill level: <b>{selected_level['level']}</b>\n\n"
        f"{escape(selected_level['description'])}",
        reply_markup=skill_level_keyboard(
            skill,
            selected_level,
            race,
            source_class_slug,
            class_id,
            profession_page,
            skill_type,
            category,
        ),
    )
    await callback.answer()


@router.callback_query(F.data == "noop")
async def skill_pagination_noop(callback: CallbackQuery):
    await callback.answer()