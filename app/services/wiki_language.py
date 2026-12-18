import aiohttp
from bs4 import BeautifulSoup
from playwright.async_api import async_playwright


BASE_URL = "https://mw2.wiki"
BROWSER_BASE_URL = "https://masterwork.wiki"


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


def _browser_page_url(page_url: str) -> str:
    page_url = page_url.replace(
        "https://mw2.wiki/lu4-gamma/",
        "https://masterwork.wiki/lu4-b-w-c/",
    )
    page_url = page_url.replace(
        "https://mw2.wiki/lu4/",
        "https://masterwork.wiki/lu4-b-w-c/",
    )
    page_url = page_url.replace(
        "https://masterwork.wiki/lu4-gamma/",
        "https://masterwork.wiki/lu4-b-w-c/",
    )
    page_url = page_url.replace(
        "https://masterwork.wiki/lu4/",
        "https://masterwork.wiki/lu4-b-w-c/",
    )
    return page_url


async def load_page_with_browser(
    page_url: str,
    wait_for_selector: str,
    timeout_ms: int = 30_000,
) -> str:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--disable-extensions",
                "--disable-background-networking",
                "--disable-renderer-backgrounding",
                "--disable-background-timer-throttling",
                "--single-process",
                "--no-zygote",
                "--renderer-process-limit=1",
            ],
        )
        try:
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/141.0.0.0 Safari/537.36"
                ),
                viewport={"width": 800, "height": 600},
            )
            try:
                page = await context.new_page()
                response = None
                last_error: Exception | None = None
                for _ in range(3):
                    try:
                        response = await page.goto(
                            _browser_page_url(page_url),
                            wait_until="domcontentloaded",
                            timeout=timeout_ms,
                        )
                        break
                    except Exception as exc:
                        last_error = exc
                        await page.wait_for_timeout(1_000)
                if response is None and last_error is not None:
                    raise last_error
                if response is not None and response.status >= 500:
                    raise RuntimeError(f"Wiki returned HTTP {response.status}")

                await page.wait_for_selector(wait_for_selector, timeout=20_000)
                html = await page.content()
                soup = BeautifulSoup(html, "html.parser")
                html_tag = soup.select_one("html")
                if html_tag is not None and html_tag.get("lang") != "en":
                    csrf_param = soup.select_one('meta[name="csrf-param"]')
                    csrf_token = soup.select_one('meta[name="csrf-token"]')
                    param = csrf_param.get("content") if csrf_param else None
                    token = csrf_token.get("content") if csrf_token else None
                    if isinstance(param, str) and isinstance(token, str):
                        await page.evaluate(
                            """async ([param, token]) => {
                                const body = new URLSearchParams();
                                body.set(param, token);
                                body.set("language", "en");
                                await fetch("/main/language", {
                                    method: "POST",
                                    headers: {
                                        "Content-Type": "application/x-www-form-urlencoded",
                                        "X-CSRF-Token": token,
                                    },
                                    body,
                                });
                            }""",
                            [param, token],
                        )
                        await page.reload(
                            wait_until="domcontentloaded",
                            timeout=timeout_ms,
                        )
                        await page.wait_for_selector(
                            wait_for_selector,
                            timeout=20_000,
                        )
                        html = await page.content()
                return html
            finally:
                await context.close()
        finally:
            await browser.close()


async def load_pages_with_browser(
    page_urls: list[str],
    wait_for_selector: str,
    timeout_ms: int = 30_000,
) -> list[str]:
    if not page_urls:
        return []

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-gpu",
            ],
        )
        try:
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/141.0.0.0 Safari/537.36"
                ),
                viewport={"width": 800, "height": 600},
            )
            try:
                page = await context.new_page()
                result: list[str] = []
                for page_url in page_urls:
                    response = None
                    last_error: Exception | None = None
                    for _ in range(3):
                        try:
                            response = await page.goto(
                                _browser_page_url(page_url),
                                wait_until="domcontentloaded",
                                timeout=timeout_ms,
                            )
                            break
                        except Exception as exc:
                            last_error = exc
                            await page.wait_for_timeout(1_000)
                    if response is None and last_error is not None:
                        raise last_error
                    if response is not None and response.status >= 500:
                        raise RuntimeError(f"Wiki returned HTTP {response.status}")
                    await page.wait_for_selector(
                        wait_for_selector,
                        timeout=20_000,
                    )
                    html = await page.content()
                    soup = BeautifulSoup(html, "html.parser")
                    html_tag = soup.select_one("html")
                    if html_tag is not None and html_tag.get("lang") != "en":
                        csrf_param = soup.select_one('meta[name="csrf-param"]')
                        csrf_token = soup.select_one('meta[name="csrf-token"]')
                        param = csrf_param.get("content") if csrf_param else None
                        token = csrf_token.get("content") if csrf_token else None
                        if isinstance(param, str) and isinstance(token, str):
                            await page.evaluate(
                                """async ([param, token]) => {
                                    const body = new URLSearchParams();
                                    body.set(param, token);
                                    body.set("language", "en");
                                    await fetch("/main/language", {
                                        method: "POST",
                                        headers: {
                                            "Content-Type": "application/x-www-form-urlencoded",
                                            "X-CSRF-Token": token,
                                        },
                                        body,
                                    });
                                }""",
                                [param, token],
                            )
                            await page.reload(
                                wait_until="domcontentloaded",
                                timeout=timeout_ms,
                            )
                            await page.wait_for_selector(
                                wait_for_selector,
                                timeout=20_000,
                            )
                            html = await page.content()
                    result.append(html)
                return result
            finally:
                await context.close()
        finally:
            await browser.close()
