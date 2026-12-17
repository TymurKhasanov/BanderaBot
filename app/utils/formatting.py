from html import escape


def balance_value(value: object) -> str:
    if value is None:
        return "0"
    if isinstance(value, float) and value.is_integer():
        return f"{int(value):,}".replace(",", " ")
    if isinstance(value, int):
        return f"{value:,}".replace(",", " ")
    return escape(str(value))
