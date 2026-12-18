from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.services.wiki_skills import SkillLevel, SkillRequirement


def sets_skills_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛡 Sets", callback_data="sets")],
        [InlineKeyboardButton(text="⚔️ Skills", callback_data="skills")],
    ])


def races_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="👤 Human", callback_data="race:human")],
            [InlineKeyboardButton(text="🧝 Elf", callback_data="race:elf")],
            [InlineKeyboardButton(text="🌑 Dark Elf", callback_data="race:dark_elf")],
            [InlineKeyboardButton(text="💪 Orc", callback_data="race:orc")],
            [InlineKeyboardButton(text="🔨 Dwarf", callback_data="race:dwarf")],
            [InlineKeyboardButton(text="⬅️ Back", callback_data="sets_skills")],
        ]
    )


def professions_keyboard(race: str, professions: list) -> InlineKeyboardMarkup:
    keyboard = []

    for profession in professions:
        keyboard.append(
            [
                InlineKeyboardButton(
                    text=profession["name"],
                    callback_data=f"class:{race}:{profession['slug']}",
                )
            ]
        )

    keyboard.append(
        [
            InlineKeyboardButton(
                text="⬅️ Back",
                callback_data="skills",
            )
        ]
    )

    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def skill_types_keyboard(race: str, slug: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🟢 Active Skills",
                    callback_data=f"type:{race}:{slug}:active",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🛡 Passive Skills",
                    callback_data=f"type:{race}:{slug}:passive",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Back",
                    callback_data=f"race:{race}",
                )
            ],
        ]
    )


def categories_keyboard(
    categories: list,
    race: str,
    slug: str,
    skill_type: str,
) -> InlineKeyboardMarkup:
    icons = {
        "Physical": "⚔️",
        "Magical": "🔮",
        "Buff": "✨",
        "Debuff": "☠️",
        "Toggle": "🔄",
        "Item": "🎒",
        "Equipment": "🗡",
        "Ability": "💎",
        "Additional": "➕",
        "Special": "⭐",
    }

    keyboard = []

    for category in categories:
        keyboard.append(
            [
                InlineKeyboardButton(
                    text=f"{icons.get(category, '📂')} {category}",
                    callback_data=f"cat:{race}:{slug}:{skill_type}:{category}",
                )
            ]
        )

    keyboard.append(
        [
            InlineKeyboardButton(
                text="⬅️ Back",
                callback_data=f"class:{race}:{slug}",
            )
        ]
    )

    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def skills_keyboard(
    skills: list,
    race: str,
    slug: str,
    skill_type: str,
) -> InlineKeyboardMarkup:
    keyboard = []

    for skill in skills:
        level = f" ({skill['level']})" if skill["level"] else ""

        callback = f"skill:{race}:{slug}:{skill['slug']}"
        if len(callback.encode("utf-8")) > 64:
            raise ValueError("Telegram callback_data exceeds 64 bytes")

        keyboard.append(
            [
                InlineKeyboardButton(
                    text=f"{skill['name']}{level}",
                    callback_data=callback,
                )
            ]
        )

    keyboard.append(
        [
            InlineKeyboardButton(
                text="⬅️ Back",
                callback_data=f"type:{race}:{slug}:{skill_type}",
            )
        ]
    )

    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def skill_keyboard(
    skill: dict,
    race: str,
    slug: str,
    skill_type: str,
    category: str,
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🌐 Open Wiki",
                    url=skill["url"],
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Back to list",
                    callback_data=f"cat:{race}:{slug}:{skill_type}:{category}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🏠 Back to races",
                    callback_data="skills",
                )
            ],
        ]
    )


def skill_image_keyboard(
    skill: dict[str, str],
    race: str,
    source_class_slug: str,
    skill_type: str,
    category: str,
    page: int,
    pages: int,
) -> InlineKeyboardMarkup:
    skill_id = skill["slug"].split("-", 1)[0]
    keyboard = []
    navigation = []
    for label, target in (("⬅️", page - 1), ("➡️", page + 1)):
        if 0 <= target < pages:
            data = f"skimage:{race}:{source_class_slug}:{skill_id}:{target}"
            if len(data.encode("utf-8")) > 64:
                raise ValueError("Telegram callback_data exceeds 64 bytes")
            navigation.append(InlineKeyboardButton(text=label, callback_data=data))
    if navigation:
        keyboard.append(navigation)
    keyboard.extend([
        [InlineKeyboardButton(
            text="🧝 Professions and learning levels",
            callback_data=f"skprofs:{race}:{source_class_slug}:{skill_id}",
        )],
        [InlineKeyboardButton(text="🌐 Open Wiki", url=skill["url"])],
        [InlineKeyboardButton(
            text="⬅️ Back to skills",
            callback_data=f"cat:{race}:{source_class_slug}:{skill_type}:{category}",
        )],
    ])
    for row in keyboard:
        for button in row:
            if button.callback_data and len(button.callback_data.encode("utf-8")) > 64:
                raise ValueError("Telegram callback_data exceeds 64 bytes")
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def skill_professions_keyboard(
    levels: list[SkillLevel],
    skill: dict[str, str],
    race: str,
    source_class_slug: str,
    skill_type: str,
    category: str,
    page: int = 0,
) -> InlineKeyboardMarkup:
    entries: dict[str, SkillRequirement] = {}
    for level in levels:
        for requirement in level["requirements"]:
            entries.setdefault(requirement["class_slug"], requirement)

    ordered_entries = sorted(
        entries.values(),
        key=lambda requirement: requirement["class_name"].casefold(),
    )
    page_size = 8
    page_count = max(1, (len(ordered_entries) + page_size - 1) // page_size)
    page = max(0, min(page, page_count - 1))
    skill_id = skill["slug"].split("-", 1)[0]
    keyboard = []

    for requirement in ordered_entries[page * page_size : (page + 1) * page_size]:
        callback = (
            f"sklevels:{race}:{source_class_slug}:{skill_id}:"
            f"{requirement['class_id']}:0"
        )
        if len(callback.encode("utf-8")) > 64:
            raise ValueError("Telegram callback_data exceeds 64 bytes")
        keyboard.append(
            [
                InlineKeyboardButton(
                    text=requirement["class_name"],
                    callback_data=callback,
                )
            ]
        )

    if page_count > 1:
        navigation = []
        if page > 0:
            navigation.append(
                InlineKeyboardButton(
                    text="⬅️",
                    callback_data=(
                        f"skpage:{race}:{source_class_slug}:{skill_id}:{page - 1}"
                    ),
                )
            )
        navigation.append(
            InlineKeyboardButton(text=f"{page + 1}/{page_count}", callback_data="noop")
        )
        if page < page_count - 1:
            navigation.append(
                InlineKeyboardButton(
                    text="➡️",
                    callback_data=(
                        f"skpage:{race}:{source_class_slug}:{skill_id}:{page + 1}"
                    ),
                )
            )
        keyboard.append(navigation)

    keyboard.append(
        [
            InlineKeyboardButton(
                text="🌐 Open Wiki",
                url=skill["url"],
            )
        ]
    )
    keyboard.append(
        [
            InlineKeyboardButton(
                text="⬅️ Back to skills",
                callback_data=f"cat:{race}:{source_class_slug}:{skill_type}:{category}",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def skill_profession_levels_keyboard(
    levels: list[SkillLevel],
    skill: dict[str, str],
    race: str,
    source_class_slug: str,
    class_id: str,
    skill_type: str,
    category: str,
    page: int = 0,
) -> InlineKeyboardMarkup:
    character_levels = sorted(
        {
            requirement["character_level"]
            for level in levels
            for requirement in level["requirements"]
            if requirement["class_id"] == class_id
        }
    )
    page_size = 8
    page_count = max(1, (len(character_levels) + page_size - 1) // page_size)
    page = max(0, min(page, page_count - 1))
    skill_id = skill["slug"].split("-", 1)[0]
    keyboard = []

    for character_level in character_levels[page * page_size : (page + 1) * page_size]:
        callback = (
            f"sklv:{race}:{source_class_slug}:{skill_id}:{class_id}:"
            f"{character_level}:{page}"
        )
        if len(callback.encode("utf-8")) > 64:
            raise ValueError("Telegram callback_data exceeds 64 bytes")
        keyboard.append(
            [
                InlineKeyboardButton(
                    text=f"Level {character_level}",
                    callback_data=callback,
                )
            ]
        )

    if page_count > 1:
        navigation = []
        if page > 0:
            navigation.append(
                InlineKeyboardButton(
                    text="⬅️",
                    callback_data=(
                        f"sklevels:{race}:{source_class_slug}:"
                        f"{skill_id}:{class_id}:{page - 1}"
                    ),
                )
            )
        navigation.append(
            InlineKeyboardButton(text=f"{page + 1}/{page_count}", callback_data="noop")
        )
        if page < page_count - 1:
            navigation.append(
                InlineKeyboardButton(
                    text="➡️",
                    callback_data=(
                        f"sklevels:{race}:{source_class_slug}:"
                        f"{skill_id}:{class_id}:{page + 1}"
                    ),
                )
            )
        keyboard.append(navigation)

    keyboard.extend(
        [
            [
                InlineKeyboardButton(
                    text="⬅️ Back to professions",
                    callback_data=(
                        f"skprofs:{race}:{source_class_slug}:"
                        f"{skill['slug'].split('-', 1)[0]}"
                    ),
                )
            ],
            [
                InlineKeyboardButton(
                    text="📚 Back to skills",
                    callback_data=(
                        f"cat:{race}:{source_class_slug}:{skill_type}:{category}"
                    ),
                )
            ],
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def skill_level_keyboard(
    skill: dict[str, str],
    level: SkillLevel,
    race: str,
    source_class_slug: str,
    class_id: str,
    profession_page: int,
    skill_type: str,
    category: str,
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🌐 Open Wiki",
                    url=level["url"],
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Back to profession levels",
                    callback_data=(
                        f"sklevels:{race}:{source_class_slug}:"
                        f"{skill['slug'].split('-', 1)[0]}:"
                        f"{class_id}:{profession_page}"
                    ),
                )
            ],
            [
                InlineKeyboardButton(
                    text="📚 Back to skills",
                    callback_data=(
                        f"cat:{race}:{source_class_slug}:{skill_type}:{category}"
                    ),
                )
            ],
            [
                InlineKeyboardButton(
                    text="🏠 Back to races",
                    callback_data="skills",
                )
            ],
        ]
    )