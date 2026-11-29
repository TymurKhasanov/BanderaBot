import aiohttp
from bs4 import BeautifulSoup


BASE_URL = "https://mw2.wiki"


async def set_english_language(
    session: aiohttp.ClientSession,
    page_url: str,
    page_html: str,
) -> bool:
    soup = BeautifulSoup(page_html, "html.parser")
    page = soup.select_one("html")
    if page is not None and page.get("lang") == "en":
        return False

    csrf_param = soup.select_one('meta[name="csrf-param"]')
    csrf_token = soup.select_one('meta[name="csrf-token"]')
    param = csrf_param.get("content") if csrf_param else None
    token = csrf_token.get("content") if csrf_token else None
    if not isinstance(param, str) or not isinstance(token, str):
        raise ValueError("Wiki page is missing CSRF metadata")

    async with session.post(
        f"{BASE_URL}/main/language",
        data={param: token, "language": "en"},
        headers={"Referer": page_url, "X-CSRF-Token": token},
    ) as response:
        response.raise_for_status()
    return True
