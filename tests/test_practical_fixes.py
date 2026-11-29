import unittest
from decimal import Decimal
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from aiogram.types import InlineKeyboardButton

from app.keyboards.dcp_rosters import rosters_keyboard
from app.keyboards.skills import (
    skill_profession_levels_keyboard,
    skill_professions_keyboard,
)
from app.handlers.dcp import (
    filtered_rosters,
    roster_detail_text,
    roster_list_text,
)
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
from app.scheduler.jobs import get_due_prime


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


if __name__ == "__main__":
    unittest.main()
