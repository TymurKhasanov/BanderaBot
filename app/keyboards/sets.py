from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.services.armor_sets import ArmorSet


PAGE_SIZE = 8


def sets_grades_keyboard(sets: list[ArmorSet]) -> InlineKeyboardMarkup:
    grades = sorted({item["grade"] for item in sets})
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"Grade {grade}", callback_data=f"sets:g:{grade}:0")]
        for grade in grades
    ] + [[InlineKeyboardButton(text="⬅️ Back", callback_data="sets_skills")]])


def sets_list_keyboard(
    sets: list[ArmorSet], grade: str, page: int
) -> tuple[InlineKeyboardMarkup, int, int]:
    items = sorted(
        (item for item in sets if item["grade"] == grade),
        key=lambda item: item["name"].casefold(),
    )
    pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, pages - 1))
    keyboard = []
    for item in items[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]:
        data = f"sets:s:{grade}:{page}:{item['id']}"
        if len(data.encode("utf-8")) > 64:
            raise ValueError("Telegram callback_data exceeds 64 bytes")
        keyboard.append([InlineKeyboardButton(text=item["name"], callback_data=data)])
    navigation = []
    if page > 0:
        navigation.append(InlineKeyboardButton(text="⬅️", callback_data=f"sets:g:{grade}:{page - 1}"))
    if page + 1 < pages:
        navigation.append(InlineKeyboardButton(text="➡️", callback_data=f"sets:g:{grade}:{page + 1}"))
    if navigation:
        keyboard.append(navigation)
    keyboard.append([InlineKeyboardButton(text="⬅️ Grades", callback_data="sets")])
    return InlineKeyboardMarkup(inline_keyboard=keyboard), page, pages


def set_details_keyboard(grade: str, page: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ Back to sets", callback_data=f"sets:g:{grade}:{page}")],
        [InlineKeyboardButton(text="🌐 Open Planner", url="https://access.112312312.xyz/combat/?lang=ru")],
    ])
