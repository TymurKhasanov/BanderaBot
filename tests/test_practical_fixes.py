import unittest
import subprocess
import sys
from decimal import Decimal
from datetime import datetime
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from aiogram.types import InlineKeyboardButton
from PIL import Image

from app.keyboards.dcp_rosters import rosters_keyboard
from app.keyboards.skills import (
    skill_image_keyboard,
    skill_profession_levels_keyboard,
    skill_professions_keyboard,
    sets_skills_keyboard,
)
from app.keyboards.sets import sets_list_keyboard
from app.keyboards.main import main_keyboard
from app.keyboards.admin import admin_main_keyboard
from app.handlers.dcp import (
    filtered_rosters,
    roster_detail_text,
    roster_list_text,
)
from app.handlers.auctions import auction_detail, auction_list, auctions_callback, pool_keyboard
from app.services.auction_image import _font, image_lots, render_pool_image
from app.services.skill_image import render_skill_image
from app.services.set_image import get_set_icon, render_set_image
from app.handlers.skills import (
    category_selected,
    sets_skills_menu,
    skill_image_selected,
    skill_selected,
    skills_back,
)
from app.handlers.sets import set_details_text, set_selected, sets_grades, sets_list
from app.services.armor_sets import parse_armor_sets
from app.services.prime import parse_prime_schedule
from app.services.experience import (
    calculate_remaining_exp,
    parse_level,
    parse_percent,
)
from app.services.wiki_skills import (
    _is_skill_progression,
    _is_valid_skills_cache,
    _parse_skill_level_rows,
    _parse_skill_requirements,
    _parse_skills_page,
    skill_level_for_profession,
)
from app.services.wiki_classes import FALLBACK_CLASSES
from app.services.wiki_language import _browser_page_url
from app.scheduler.jobs import get_due_prime


class AuctionPresentationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.auction = {
            "id": "12345678-1234-1234-1234-123456789012",
            "title": "AQ <test>",
            "status": "OPEN",
            "pool": "NORMAL",
            "secondsLeft": 3660,
            "lots": [
                {"title": "Ring", "bidders": 1, "topBid": 100,
                 "topBidderName": "Player", "topBidderRosterId": "r1"},
                {"title": "Ring", "bidders": 0, "topBid": None},
                {"title": "Unknown", "bidders": 1, "topBid": None},
            ],
        }

    def test_pool_selection_and_open_auction_filter(self) -> None:
        buttons = pool_keyboard().inline_keyboard
        self.assertEqual([row[0].callback_data for row in buttons],
                         ["auc:i:NORMAL:all:0", "auc:i:EPIC:all:0"])
        items = [self.auction, {**self.auction, "pool": "EPIC"},
                 {**self.auction, "status": "CLOSED"}]
        text, keyboard = auction_list(items, "NORMAL", 0)
        self.assertIn("Відкритих аукціонів: 1", text)
        self.assertEqual(keyboard.inline_keyboard[0][0].callback_data,
                         "auc:a:12345678-1234-1234-1234-123456789012:all:0")
        self.assertIn("1 год 1 хв", keyboard.inline_keyboard[0][0].text)
        text, _ = auction_list([], "EPIC", 0)
        self.assertIn("відкритих аукціонів немає", text)

    def test_details_show_bid_roster_time_and_distinct_duplicate_lots(self) -> None:
        with patch("app.handlers.auctions.dcp_api.base_url", "https://example.com/api"):
            text, keyboard = auction_detail(
                self.auction, [{"id": "r1", "name": "Team & Co"}], "all", 0
            )
        self.assertIn("AQ &lt;test&gt;", text)
        self.assertIn("1 год 1 хв", text)
        self.assertEqual(text.count("<b>Ring</b>"), 2)
        self.assertIn("Ставка: 100 DKP", text)
        self.assertIn("Ростер: Team &amp; Co", text)
        self.assertIn("Ставка: невідомо", text)
        self.assertEqual(text.count("Ставок немає"), 1)
        self.assertEqual(keyboard.inline_keyboard[1][0].url,
                         "https://example.com/auctions/12345678-1234-1234-1234-123456789012")
        for row in keyboard.inline_keyboard:
            for button in row:
                if button.callback_data:
                    self.assertLessEqual(len(button.callback_data.encode()), 64)

    def test_filter_and_pagination_clamp_after_lots_change(self) -> None:
        self.auction["lots"] = [
            {"title": f"Item {n}", "bidders": 0, "topBid": None}
            for n in range(6)
        ] + [{"title": "Bid", "bidders": 1, "topBid": 10}]
        with patch("app.handlers.auctions.dcp_api.base_url", "https://example.com/api"):
            text, keyboard = auction_detail(self.auction, [], "empty", 99)
        self.assertIn("Лоти: 6 · сторінка 2/2", text)
        self.assertIn("Item 5", text)
        self.assertNotIn("<b>Bid</b>", text)
        self.assertEqual(keyboard.inline_keyboard[1][0].callback_data,
                         "auc:a:12345678-1234-1234-1234-123456789012:empty:0")


class AuctionCallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_pool_callback_fetches_and_displays_only_selected_pool(self) -> None:
        callback = SimpleNamespace(
            data="auc:p:EPIC:0",
            message=SimpleNamespace(edit_text=AsyncMock(), photo=None),
            answer=AsyncMock(),
        )
        data = [{"id": "1", "title": "Epic", "pool": "EPIC", "status": "OPEN", "lots": []},
                {"id": "2", "title": "Normal", "pool": "NORMAL", "status": "OPEN", "lots": []}]
        with patch("app.handlers.auctions.dcp_api.get_auctions", new=AsyncMock(return_value=data)):
            await auctions_callback(callback)
        text = callback.message.edit_text.await_args.args[0]
        keyboard = callback.message.edit_text.await_args.kwargs["reply_markup"]
        self.assertIn("Епічний пул", text)
        self.assertIn("Epic", keyboard.inline_keyboard[0][0].text)
        self.assertNotIn("Normal", str(keyboard))
        callback.answer.assert_awaited_once()

    async def test_auction_callback_opens_lots_with_selected_filter(self) -> None:
        callback = SimpleNamespace(
            data="auc:a:1:empty:0",
            message=SimpleNamespace(edit_text=AsyncMock(), photo=None),
            answer=AsyncMock(),
        )
        data = [{
            "id": "1", "title": "Core", "pool": "EPIC", "status": "OPEN",
            "lots": [{"title": "Free", "bidders": 0, "topBid": None},
                     {"title": "Bid", "bidders": 1, "topBid": 10}],
        }]
        with patch("app.handlers.auctions.dcp_api.get_auctions", new=AsyncMock(return_value=data)), \
             patch("app.handlers.auctions.dcp_api.get_rosters", new=AsyncMock(return_value=[])), \
             patch("app.handlers.auctions.dcp_api.base_url", "https://example.com/api"):
            await auctions_callback(callback)
        text = callback.message.edit_text.await_args.args[0]
        self.assertIn("Епічний пул", text)
        self.assertIn("Free", text)
        self.assertNotIn("<b>Bid</b>", text)
        callback.answer.assert_awaited_once()

    async def test_closed_auction_is_not_displayed(self) -> None:
        callback = SimpleNamespace(
            data="auc:a:1:all:0",
            message=SimpleNamespace(edit_text=AsyncMock()),
            answer=AsyncMock(),
        )
        with patch("app.handlers.auctions.dcp_api.get_auctions",
                   new=AsyncMock(return_value=[{"id": "1", "status": "CLOSED"}])):
            await auctions_callback(callback)
        callback.message.edit_text.assert_not_awaited()
        self.assertTrue(callback.answer.await_args.kwargs["show_alert"])

    async def test_api_failure_is_reported(self) -> None:
        callback = SimpleNamespace(
            data="auc:p:NORMAL:0",
            message=SimpleNamespace(edit_text=AsyncMock()),
            answer=AsyncMock(),
        )
        with patch("app.handlers.auctions.dcp_api.get_auctions",
                   new=AsyncMock(side_effect=RuntimeError("unavailable"))), \
             self.assertLogs("banderabot", level="ERROR"):
            await auctions_callback(callback)
        callback.message.edit_text.assert_not_awaited()
        self.assertIn("недоступний", callback.answer.await_args.args[0])


class AuctionImageTests(unittest.TestCase):
    def test_renderer_imports_without_initializing_handlers(self) -> None:
        result = subprocess.run(
            [sys.executable, "-c", "from app.services.auction_image import render_pool_image"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_pool_and_filter_preserve_lots_from_distinct_auctions(self) -> None:
        lot = {"title": "Ring", "bidders": 0, "topBid": None}
        auctions = [
            {"id": "1", "status": "OPEN", "pool": "NORMAL", "lots": [lot, lot]},
            {"id": "2", "status": "OPEN", "pool": "NORMAL", "lots": [lot]},
            {"id": "3", "status": "OPEN", "pool": "EPIC", "lots": [lot]},
            {"id": "4", "status": "CLOSED", "pool": "NORMAL", "lots": [lot]},
        ]
        result = image_lots(auctions, "NORMAL", "empty")
        self.assertEqual([auction["id"] for auction, _ in result], ["1", "1", "2"])

    def test_render_uses_cyrillic_font_and_paginates_without_losing_lots(self) -> None:
        font = _font(20)
        glyphs = {bytes(font.getmask(char)) for char in "Діїє"}
        self.assertEqual(len(glyphs), 4)
        auction = {
            "title": "Аукціон", "status": "OPEN", "pool": "EPIC", "secondsLeft": 90,
            "lots": [{"title": f"Лот {i}", "bidders": 0, "topBid": None}
                     for i in range(25)],
        }
        data, page, pages = render_pool_image([auction], [], "EPIC", "all", 99)
        self.assertEqual((page, pages), (1, 2))
        with Image.open(BytesIO(data)) as image:
            self.assertEqual(image.format, "PNG")
            self.assertLessEqual(sum(image.size), 10000)
        self.assertEqual(len(image_lots([auction], "EPIC", "all")), 25)

    def test_empty_pool_still_renders_image(self) -> None:
        data, page, pages = render_pool_image([], [], "NORMAL", "all", 0)
        self.assertEqual((page, pages), (0, 1))
        with Image.open(BytesIO(data)) as image:
            self.assertEqual(image.format, "PNG")


class AuctionImageCallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_pool_button_sends_image_and_photo_refresh_edits_it(self) -> None:
        message = SimpleNamespace(photo=None, answer_photo=AsyncMock(), edit_media=AsyncMock())
        callback = SimpleNamespace(data="auc:i:NORMAL:all:0", message=message, answer=AsyncMock())
        with patch("app.handlers.auctions.dcp_api.get_auctions", new=AsyncMock(return_value=[])), \
             patch("app.handlers.auctions.dcp_api.get_rosters", new=AsyncMock(return_value=[])), \
             patch("app.handlers.auctions.render_pool_image", return_value=(b"png", 0, 1)):
            await auctions_callback(callback)
            message.answer_photo.assert_awaited_once()
            message.photo = [object()]
            await auctions_callback(callback)
            message.edit_media.assert_awaited_once()

    async def test_text_navigation_from_image_sends_new_text_message(self) -> None:
        message = SimpleNamespace(photo=[object()], answer=AsyncMock(), edit_text=AsyncMock())
        callback = SimpleNamespace(data="auc:p:EPIC:0", message=message, answer=AsyncMock())
        with patch("app.handlers.auctions.dcp_api.get_auctions", new=AsyncMock(return_value=[])):
            await auctions_callback(callback)
        message.answer.assert_awaited_once()
        message.edit_text.assert_not_awaited()


class PrimeScheduleTests(unittest.TestCase):
    def test_parses_supported_days_and_valid_times(self) -> None:
        schedule = parse_prime_schedule(
            "Понеділок 20:00 - 21:30\n"
            "Неділя: 18:15-19:00\n"
            "невідомий рядок"
        )
        self.assertEqual(
            schedule,
            [(1, "20:00", "21:30"), (7, "18:15", "19:00")],
        )

    def test_ignores_invalid_times(self) -> None:
        schedule = parse_prime_schedule("Вівторок 24:00 - 26:00")
        self.assertEqual(schedule, [])

    def test_does_not_add_same_day_twice(self) -> None:
        schedule = parse_prime_schedule(
            "Середа 19:00 - 20:00\nСереда 21:00 - 22:00"
        )
        self.assertEqual(schedule, [(3, "19:00", "20:00")])


class RosterKeyboardTests(unittest.TestCase):
    def test_uses_string_callback_data(self) -> None:
        keyboard = rosters_keyboard([{"id": 12, "name": "Main"}])
        button = keyboard.inline_keyboard[0][0]
        self.assertIsInstance(button, InlineKeyboardButton)
        self.assertEqual(button.callback_data, "roster:12")

    def test_rejects_missing_id(self) -> None:
        with self.assertRaisesRegex(ValueError, "missing id"):
            rosters_keyboard([{"name": "Broken"}])

    def test_rejects_long_callback_data(self) -> None:
        with self.assertRaisesRegex(ValueError, "64 bytes"):
            rosters_keyboard(
                [{"id": "x" * 64, "name": "Too long"}],
                prefix="roster",
            )


class RosterPresentationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rosters = [
            {
                "id": "roster-1",
                "name": "Alpha",
                "packKind": "PHYS",
                "gradeApproved": False,
                "coefficient": 1,
                "screenshotRequired": False,
                "balances": {
                    "normal": {"available": 10, "reserved": 0},
                    "epic": {"available": 30, "reserved": 0},
                },
                "members": [
                    {
                        "nickname": "Archer",
                        "className": "HAWKEYE",
                        "level": 68,
                        "grade": "A",
                    },
                    {
                        "nickname": "Healer",
                        "className": "BISHOP",
                        "level": 66,
                        "grade": "B",
                    },
                ],
            },
            {
                "id": "roster-2",
                "name": "Beta",
                "packKind": "MAG",
                "balances": {
                    "normal": {"available": 20, "reserved": 0},
                    "epic": {"available": 5, "reserved": 0},
                },
                "members": [
                    {
                        "nickname": "Mage",
                        "className": "SORCERER",
                        "level": 70,
                        "grade": "A",
                    }
                ],
            },
        ]

    def test_filters_and_sorts_rosters_by_balance(self) -> None:
        result = filtered_rosters(self.rosters, "normal", "all")
        self.assertEqual([roster["name"] for roster in result], ["Beta", "Alpha"])
        self.assertEqual(
            [roster["name"] for roster in filtered_rosters(
                self.rosters,
                "name",
                "mag",
            )],
            ["Beta"],
        )

    def test_list_contains_compact_roster_metrics(self) -> None:
        text = roster_list_text(self.rosters, "name", "all")
        self.assertIn("Lv 67.0", text)
        self.assertIn("💵 10 · 💎 30", text)

    def test_detail_groups_members_by_role(self) -> None:
        text = roster_detail_text(self.rosters[0])
        self.assertIn("🏹 DD", text)
        self.assertIn("❤️ Хіл", text)
        self.assertIn("Archer</b> — Hawkeye · Lv 68 · A", text)


class PrimeReminderTests(unittest.TestCase):
    def test_finds_midnight_prime_from_previous_day(self) -> None:
        kyiv = ZoneInfo("Europe/Kyiv")
        now = datetime(2026, 11, 21, 23, 45, tzinfo=kyiv)

        def schedule(day: int):
            if day == 7:
                return {"start_time": "00:15", "end_time": "01:00"}
            return None

        with patch(
            "app.scheduler.jobs.SettingsRepository.get_today_prime",
            side_effect=schedule,
        ):
            prime_date, prime = get_due_prime(now)

        self.assertEqual(prime_date.isoformat(), "2026-11-22")
        self.assertEqual(prime["start_time"], "00:15")


class ExperienceTests(unittest.TestCase):
    def test_parses_level_and_localized_percent(self) -> None:
        self.assertEqual(parse_level(" 68 "), 68)
        self.assertEqual(parse_percent("53,5%"), Decimal("53.5"))

    def test_rejects_unsupported_level(self) -> None:
        with self.assertRaisesRegex(ValueError, "від 1 до 74"):
            parse_level("75")

    def test_calculates_remaining_exp_from_next_level_row(self) -> None:
        result = calculate_remaining_exp(68, Decimal("53.5"))
        self.assertEqual(result["required"], 236_000_000)
        self.assertEqual(result["earned"], 126_260_000)
        self.assertEqual(result["remaining"], 109_740_000)

    def test_calculates_hundred_percent_as_complete(self) -> None:
        result = calculate_remaining_exp(1, Decimal("100"))
        self.assertEqual(result["remaining"], 0)


class WikiSkillsTests(unittest.TestCase):
    def test_browser_skill_url_uses_current_wiki_host_and_server_path(self) -> None:
        self.assertEqual(
            _browser_page_url(
                "https://mw2.wiki/lu4-b-w-c/skill/16-mortal-blow/1"
            ),
            "https://masterwork.wiki/lu4-b-w-c/skill/16-mortal-blow/1",
        )
        self.assertEqual(
            _browser_page_url(
                "https://mw2.wiki/lu4/skill/16-mortal-blow/1"
            ),
            "https://masterwork.wiki/lu4-b-w-c/skill/16-mortal-blow/1",
        )

    def test_fallback_professions_cover_cached_skill_classes(self) -> None:
        slugs = [
            class_data["slug"]
            for classes in FALLBACK_CLASSES.values()
            for class_data in classes
        ]

        self.assertIn("24-silverranger", slugs)
        self.assertIn("209-geomancer", slugs)
        self.assertIn("13-necromancer", slugs)

    def test_parses_english_category_and_skill_from_class_page(self) -> None:
        html = """
        <div class="accordion-item">
          <div class="accordion-header">
            <div class="mr-auto">Magical</div>
          </div>
          <div class="accordion-body">
            <a href="/lu4-gamma/skill/1011-heal/1">
              <span class="item-name__content">
                Heal
                <span class="item-name__additional">Lv. 1</span>
              </span>
              <span class="skill_description">Restores HP.</span>
            </a>
          </div>
        </div>
        """

        skills = _parse_skills_page(html)

        self.assertIn("Magical", skills)
        self.assertEqual(skills["Magical"][0]["name"], "Heal")
        self.assertEqual(
            skills["Magical"][0]["url"],
            "https://mw2.wiki/lu4-gamma/skill/1011-heal/1",
        )

    def test_rejects_empty_or_non_english_skill_cache(self) -> None:
        self.assertFalse(_is_valid_skills_cache({}))
        self.assertFalse(_is_valid_skills_cache({"Магическое": []}))

    def test_parses_all_skill_levels_and_descriptions(self) -> None:
        html = """
        <div class="item_title">
          <span class="item-name__content">Heal</span>
        </div>
        <div id="levels">
          <div class="skill_table">
            <div class="flex-row">
              <div class="flex-cell">
                <a href="/lu4-gamma/skill/1011-heal/1">
                  <span class="item-name__additional">Ур. 1</span>
                </a>
              </div>
              <div class="flex-cell">Restores HP with 50 Power.</div>
            </div>
            <div class="flex-row">
              <div class="flex-cell">
                <a href="/lu4-gamma/skill/1011-heal/2">
                  <span class="item-name__additional">Ур. 2</span>
                </a>
              </div>
              <div class="flex-cell">Restores HP with 58 Power.</div>
            </div>
          </div>
        </div>
        """

        name, levels = _parse_skill_level_rows(
            BeautifulSoup(html, "html.parser")
        )

        self.assertEqual(name, "Heal")
        self.assertEqual(
            levels,
            [
                (
                    1,
                    "Restores HP with 50 Power.",
                    "https://mw2.wiki/lu4-gamma/skill/1011-heal/1",
                ),
                (
                    2,
                    "Restores HP with 58 Power.",
                    "https://mw2.wiki/lu4-gamma/skill/1011-heal/2",
                ),
            ],
        )

    def test_parses_single_level_skill_without_level_table(self) -> None:
        html = """
        <div class="item_part">
          <div class="item_head">
            <div class="item_title"><span class="item-name__content">
              Death Shot <span class="item-name__additional">Lv. 1</span>
            </span></div>
          </div>
          <div class="stat_line">Power: 11440.<br>Ignores Shield Defence.</div>
        </div>
        """
        url = "https://mw2.wiki/lu4-b-w-c/skill/990-death-shot/1"
        name, levels = _parse_skill_level_rows(BeautifulSoup(html, "html.parser"), url)
        self.assertEqual(name, "Death Shot")
        self.assertEqual(levels, [(1, "Power: 11440. Ignores Shield Defence.", url)])

    def test_missing_table_and_description_is_not_a_valid_single_level_skill(self) -> None:
        html = '<div class="item_title"><span class="item-name__content">Test</span></div>'
        with self.assertRaises(ValueError):
            _parse_skill_level_rows(BeautifulSoup(html, "html.parser"), "https://mw2.wiki/skill/1")

    def test_parses_profession_and_character_level_requirement(self) -> None:
        html = """
        <div id="result-stats">
          <div class="stat_line">
            <div class="stat_name">Доступно для</div>
            <span>
              <a href="/lu4-gamma/class/28-silverranger">
                Silver Ranger
                <span class="item-name__additional">Ур. 68</span>
              </a>
            </span>
          </div>
        </div>
        """

        requirements = _parse_skill_requirements(html)

        self.assertEqual(
            requirements,
            [
                {
                    "class_name": "Silver Ranger",
                    "class_slug": "28-silverranger",
                    "class_id": "28",
                    "character_level": 68,
                }
            ],
        )

    def test_rejects_cached_skill_details_from_non_english_language(self) -> None:
        cached_progression = {
            "name": "Heal",
            "levels": [
                {
                    "level": 1,
                    "description": "Restores HP.",
                    "url": "https://mw2.wiki/lu4/skill/1011-heal/1",
                    "requirements": [],
                }
            ],
        }

        self.assertFalse(_is_skill_progression(cached_progression))

    def test_selects_highest_rank_available_at_profession_level(self) -> None:
        levels = [
            {
                "level": 1,
                "description": "First rank",
                "url": "https://mw2.wiki/skill/1",
                "requirements": [
                    {
                        "class_name": "Silver Ranger",
                        "class_slug": "28-silverranger",
                        "class_id": "28",
                        "character_level": 20,
                    }
                ],
            },
            {
                "level": 2,
                "description": "Second rank",
                "url": "https://mw2.wiki/skill/2",
                "requirements": [
                    {
                        "class_name": "Silver Ranger",
                        "class_slug": "28-silverranger",
                        "class_id": "28",
                        "character_level": 40,
                    }
                ],
            },
        ]

        selected = skill_level_for_profession(levels, "28", 35)
        selected_at_level_68 = skill_level_for_profession(levels, "28", 68)

        self.assertIsNotNone(selected)
        self.assertEqual(selected["level"], 1)
        self.assertIsNotNone(selected_at_level_68)
        self.assertEqual(selected_at_level_68["level"], 2)

    def test_profession_button_opens_profession_levels(self) -> None:
        skill = {
            "name": "Heal",
            "slug": "1011-heal",
            "level": "Lv. 1",
            "description": "Restores HP.",
            "url": "https://mw2.wiki/lu4/skill/1011-heal/1",
        }
        requirement = {
            "class_name": "Silver Ranger",
            "class_slug": "28-silverranger",
            "class_id": "28",
            "character_level": 68,
        }
        keyboard = skill_professions_keyboard(
            [
                {
                    "level": 1,
                    "description": "Restores HP.",
                    "url": skill["url"],
                    "requirements": [requirement],
                },
                {
                    "level": 2,
                    "description": "Restores more HP.",
                    "url": "https://mw2.wiki/lu4/skill/1011-heal/2",
                    "requirements": [requirement],
                },
            ],
            skill,
            "elf",
            "16-silverranger",
            "active",
            "Magical",
        )

        button = keyboard.inline_keyboard[0][0]
        self.assertEqual(button.text, "Silver Ranger")
        self.assertEqual(
            button.callback_data,
            "sklevels:elf:16-silverranger:1011:28:0",
        )

    def test_profession_levels_show_character_level_choices(self) -> None:
        skill = {
            "name": "Heal",
            "slug": "1011-heal",
            "level": "Lv. 1",
            "description": "Restores HP.",
            "url": "https://mw2.wiki/lu4/skill/1011-heal/1",
        }
        requirement = {
            "class_name": "Silver Ranger",
            "class_slug": "28-silverranger",
            "class_id": "28",
            "character_level": 68,
        }
        keyboard = skill_profession_levels_keyboard(
            [
                {
                    "level": 1,
                    "description": "Restores HP.",
                    "url": skill["url"],
                    "requirements": [requirement],
                },
                {
                    "level": 2,
                    "description": "Restores more HP.",
                    "url": "https://mw2.wiki/lu4/skill/1011-heal/2",
                    "requirements": [requirement],
                },
            ],
            skill,
            "elf",
            "16-silverranger",
            "28",
            "active",
            "Magical",
        )

        button = keyboard.inline_keyboard[0][0]
        self.assertEqual(button.text, "Level 68")
        self.assertEqual(
            button.callback_data,
            "sklv:elf:16-silverranger:1011:28:68:0",
        )


class SkillImageTests(unittest.TestCase):
    def test_long_progression_is_paginated_without_losing_text(self) -> None:
        icon = BytesIO()
        Image.new("RGB", (64, 64), "red").save(icon, format="PNG")
        levels = [
            (number, f"LEVEL{number} " + "effect " * 400, f"https://example.com/{number}")
            for number in range(1, 5)
        ]
        from PIL import ImageDraw
        original_text = ImageDraw.ImageDraw.text
        rendered_text = []

        def capture(draw, xy, text, *args, **kwargs):
            rendered_text.append(text)
            return original_text(draw, xy, text, *args, **kwargs)

        with patch.object(ImageDraw.ImageDraw, "text", new=capture):
            data, page, pages = render_skill_image("Heal", levels, icon.getvalue(), 0)
            self.assertGreater(pages, 1)
            for index in range(1, pages):
                data, page, total = render_skill_image("Heal", levels, icon.getvalue(), index)
                self.assertEqual((page, total), (index, pages))
                with Image.open(BytesIO(data)) as image:
                    self.assertLessEqual(image.height, 1800)
        for number in range(1, 5):
            self.assertTrue(any(f"LEVEL{number}" in text for text in rendered_text))
        self.assertEqual(sum(text.count("effect") for text in rendered_text), 1600)

    def test_image_navigation_and_profession_button(self) -> None:
        skill = {"slug": "1011-heal", "url": "https://mw2.wiki/skill/1011-heal/1"}
        keyboard = skill_image_keyboard(skill, "elf", "24-silverranger", "active", "Magical", 1, 3)
        self.assertEqual(
            [button.callback_data for button in keyboard.inline_keyboard[0]],
            ["skimage:elf:24-silverranger:1011:0", "skimage:elf:24-silverranger:1011:2"],
        )
        self.assertEqual(keyboard.inline_keyboard[1][0].callback_data,
                         "skprofs:elf:24-silverranger:1011")


class SkillImageCallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_selection_sends_image_and_page_edits_photo(self) -> None:
        skill = {"name": "Heal", "slug": "1011-heal", "level": "Lv. 1",
                 "description": "Heal", "url": "https://mw2.wiki/skill/1011-heal/1"}
        message = SimpleNamespace(photo=None, answer_photo=AsyncMock(), edit_media=AsyncMock(),
                                  answer=AsyncMock())
        callback = SimpleNamespace(data="skill:elf:24-silverranger:1011-heal",
                                   message=message, answer=AsyncMock())
        with patch("app.handlers.skills.get_skills", new=AsyncMock(return_value={"Magical": [skill]})), \
             patch("app.handlers.skills.skill_image", new=AsyncMock(return_value=(b"png", 0, 2))):
            await skill_selected(callback)
            message.answer_photo.assert_awaited_once()
            message.photo = [object()]
            callback.data = "skimage:elf:24-silverranger:1011:1"
            await skill_image_selected(callback)
            message.edit_media.assert_awaited_once()

    async def test_image_failure_preserves_profession_navigation(self) -> None:
        skill = {"name": "Heal", "slug": "1011-heal", "level": "Lv. 1",
                 "description": "Heal", "url": "https://mw2.wiki/skill/1011-heal/1"}
        message = SimpleNamespace(photo=None, answer=AsyncMock())
        callback = SimpleNamespace(data="skill:elf:24-silverranger:1011-heal",
                                   message=message, answer=AsyncMock())
        with patch("app.handlers.skills.get_skills", new=AsyncMock(return_value={"Magical": [skill]})), \
             patch("app.handlers.skills.skill_image", new=AsyncMock(side_effect=RuntimeError("unavailable"))), \
             self.assertLogs("banderabot", level="ERROR"):
            await skill_selected(callback)
        keyboard = message.answer.await_args.kwargs["reply_markup"]
        self.assertEqual(keyboard.inline_keyboard[0][0].callback_data,
                         "skprofs:elf:24-silverranger:1011")

    async def test_back_to_skills_from_photo_sends_text(self) -> None:
        message = SimpleNamespace(photo=[object()], answer=AsyncMock(), edit_text=AsyncMock())
        callback = SimpleNamespace(data="cat:elf:24-silverranger:active:Magical",
                                   message=message, answer=AsyncMock())
        with patch("app.handlers.skills.get_skills", new=AsyncMock(return_value={"Magical": []})):
            await category_selected(callback)
        message.answer.assert_awaited_once()
        message.edit_text.assert_not_awaited()


class ArmorSetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.payload = {
            "ok": True,
            "rows": [{
                "id": "13",
                "name": "Chain <Mail>",
                "grade": "C",
                "effects": [
                    {"name": "Armor & Set", "descriptionEn": "DEX +2\nP. Def. +6%."},
                    {"name": "Shield", "descriptionEn": "Max HP +200."},
                ],
            }],
        }

    def test_parser_keeps_armor_and_shield_effects(self) -> None:
        item = parse_armor_sets(self.payload)[0]
        text = set_details_text(item)
        self.assertIn("Chain &lt;Mail&gt;", text)
        self.assertIn("Armor &amp; Set", text)
        self.assertIn("DEX +2\nP. Def. +6%.", text)
        self.assertIn("Shield", text)
        self.assertIn("Max HP +200.", text)

    def test_invalid_or_duplicate_sets_fail_explicitly(self) -> None:
        self.payload["rows"][0]["effects"][0]["descriptionEn"] = ""
        with self.assertRaises(ValueError):
            parse_armor_sets(self.payload)
        self.payload["rows"][0]["effects"][0]["descriptionEn"] = "Valid"
        self.payload["rows"].append(self.payload["rows"][0])
        with self.assertRaises(ValueError):
            parse_armor_sets(self.payload)

    def test_menu_links_and_paginated_sets(self) -> None:
        for keyboard in (main_keyboard, admin_main_keyboard):
            self.assertTrue(any(button.text == "⚔️ Sets / Skills"
                                for row in keyboard.keyboard for button in row))
        menu = sets_skills_keyboard()
        self.assertEqual([row[0].callback_data for row in menu.inline_keyboard],
                         ["sets", "skills"])
        item = parse_armor_sets(self.payload)[0]
        items = [{**item, "id": str(i), "name": f"Set {i:02}"} for i in range(10)]
        keyboard, page, pages = sets_list_keyboard(items, "C", 1)
        self.assertEqual((page, pages), (1, 2))
        self.assertEqual(keyboard.inline_keyboard[0][0].callback_data, "sets:s:C:1:8")
        self.assertEqual(keyboard.inline_keyboard[-2][0].callback_data, "sets:g:C:0")
        self.assertEqual(keyboard.inline_keyboard[-1][0].callback_data, "sets")

    def test_set_image_includes_all_effects_and_wraps_long_lines(self) -> None:
        item = parse_armor_sets(self.payload)[0]
        item["effects"][0]["description"] += "\n" + "longword" * 100
        icon = BytesIO()
        Image.new("RGB", (64, 64), "red").save(icon, format="PNG")
        from PIL import ImageDraw
        original_text = ImageDraw.ImageDraw.text
        drawn = []

        def capture(draw, xy, text, *args, **kwargs):
            drawn.append(text)
            return original_text(draw, xy, text, *args, **kwargs)

        with patch.object(ImageDraw.ImageDraw, "text", new=capture):
            result = render_set_image(item, icon.getvalue())
        with Image.open(BytesIO(result)) as image:
            self.assertEqual(image.format, "PNG")
            self.assertLessEqual(sum(image.size), 10000)
        self.assertIn("DEX +2", drawn)
        self.assertIn("P. Def. +6%.", drawn)
        self.assertIn("Shield", drawn)
        self.assertIn("Max HP +200.", drawn)
        self.assertIn("longword" * 100, "".join(drawn))


class ArmorSetCallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_main_menu_opens_both_sections_and_skills_remains_available(self) -> None:
        message = SimpleNamespace(answer=AsyncMock(), edit_text=AsyncMock(), photo=None)
        await sets_skills_menu(message)
        menu = message.answer.await_args.kwargs["reply_markup"]
        self.assertEqual([row[0].callback_data for row in menu.inline_keyboard],
                         ["sets", "skills"])
        callback = SimpleNamespace(message=message, answer=AsyncMock())
        await skills_back(callback)
        self.assertIn("Choose a race", message.edit_text.await_args.args[0])

    async def test_sets_section_displays_catalog_grades(self) -> None:
        items = [
            {"id": "1", "name": "First", "grade": "C",
             "effects": [{"name": "Bonus", "description": "DEX +2"}]},
            {"id": "2", "name": "Second", "grade": "A",
             "effects": [{"name": "Bonus", "description": "CON +2"}]},
        ]
        message = SimpleNamespace(edit_text=AsyncMock())
        callback = SimpleNamespace(message=message, answer=AsyncMock())
        with patch("app.handlers.sets.get_armor_sets", new=AsyncMock(return_value=items)):
            await sets_grades(callback)
        keyboard = message.edit_text.await_args.kwargs["reply_markup"]
        self.assertEqual([row[0].callback_data for row in keyboard.inline_keyboard],
                         ["sets:g:A:0", "sets:g:C:0", "sets_skills"])

    async def test_set_detail_and_back_to_same_page(self) -> None:
        item = {"id": "13", "name": "Chain Mail", "grade": "C",
                "effects": [{"name": "Shield", "description": "Max HP +200."}]}
        message = SimpleNamespace(answer_photo=AsyncMock(), answer=AsyncMock(), photo=None)
        callback = SimpleNamespace(data="sets:s:C:1:13", message=message, answer=AsyncMock())
        with patch("app.handlers.sets.get_armor_sets", new=AsyncMock(return_value=[item])), \
             patch("app.handlers.sets.set_image", new=AsyncMock(return_value=b"png")):
            await set_selected(callback)
        keyboard = message.answer_photo.await_args.kwargs["reply_markup"]
        self.assertEqual(keyboard.inline_keyboard[0][0].callback_data, "sets:g:C:1")
        callback.answer.assert_awaited_once()

    async def test_back_from_photo_sends_set_list(self) -> None:
        item = {"id": "13", "name": "Chain Mail", "grade": "C",
                "effects": [{"name": "Shield", "description": "Max HP +200."}]}
        message = SimpleNamespace(photo=[object()], answer=AsyncMock(), edit_text=AsyncMock())
        callback = SimpleNamespace(data="sets:g:C:0", message=message, answer=AsyncMock())
        with patch("app.handlers.sets.get_armor_sets", new=AsyncMock(return_value=[item])):
            await sets_list(callback)
        message.answer.assert_awaited_once()
        message.edit_text.assert_not_awaited()

    async def test_image_failure_reports_error_and_keeps_text(self) -> None:
        item = {"id": "13", "name": "Chain Mail", "grade": "C",
                "effects": [{"name": "Shield", "description": "Max HP +200."}]}
        message = SimpleNamespace(answer=AsyncMock(), answer_photo=AsyncMock())
        callback = SimpleNamespace(data="sets:s:C:0:13", message=message, answer=AsyncMock())
        with patch("app.handlers.sets.get_armor_sets", new=AsyncMock(return_value=[item])), \
             patch("app.handlers.sets.set_image", new=AsyncMock(side_effect=RuntimeError())), \
             self.assertLogs("banderabot", level="ERROR"):
            await set_selected(callback)
        text = message.answer.await_args.args[0]
        self.assertIn("Could not create", text)
        self.assertIn("Max HP +200.", text)
        message.answer_photo.assert_not_awaited()

    async def test_invalid_icon_is_rejected(self) -> None:
        item = {"id": "13", "name": "Chain Mail", "grade": "C", "icon": "../other",
                "effects": [{"name": "Shield", "description": "Max HP +200."}]}
        with self.assertRaises(ValueError):
            await get_set_icon(item)

    async def test_unavailable_catalog_is_reported(self) -> None:
        message = SimpleNamespace(edit_text=AsyncMock())
        callback = SimpleNamespace(data="sets:g:C:0", message=message, answer=AsyncMock())
        with patch("app.handlers.sets.get_armor_sets", new=AsyncMock(side_effect=RuntimeError())), \
             self.assertLogs("banderabot", level="ERROR"):
            await sets_list(callback)
        self.assertTrue(callback.answer.await_args.kwargs["show_alert"])
        message.edit_text.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
