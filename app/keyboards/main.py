from aiogram.types import KeyboardButton, ReplyKeyboardMarkup


main_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(text="📅 Прайм"),
            KeyboardButton(text="👹 Епіки"),
        ],
        [
            KeyboardButton(text="⚔️ Sets / Skills"),
            KeyboardButton(text="📈 EXP"),
        ],
        [
            KeyboardButton(text="📢 Оголошення"),
            KeyboardButton(text="📊 ДЦП"),
        ],
    ],
    resize_keyboard=True,
    input_field_placeholder="Оберіть дію...",
)