import os
import subprocess
import sys
from datetime import date, timedelta
from unittest.mock import patch

import pytest
from django.conf import settings
from django.db import IntegrityError
from django.urls import reverse

from core.fun_content import (
    AFFIRMATIONS,
    HOROSCOPE_AREAS,
    HOROSCOPE_MOODS,
    HOROSCOPE_TIPS,
    TAROT_BY_KEY,
    TAROT_DECK,
)
from core.models import DiceRoll, Profile, TarotDraw
from core.utils import affirmation_for, horoscope_for, stable_index

TODAY = date(2026, 12, 16)
BADGE = "Развлекательный контент, не прогноз"


@pytest.fixture
def fixed_today():
    with patch("django.utils.timezone.localdate", return_value=TODAY):
        yield


def fun(client, day=None):
    url = reverse("core:fun")
    if day:
        url += f"?date={day.isoformat()}"
    return client.get(url)


def draw(client, day):
    return client.post(reverse("core:tarot_draw"), {"date": day.isoformat()})


def roll(client, day):
    return client.post(reverse("core:dice_roll"), {"date": day.isoformat()})


# ===================== Гороскоп и установка: детерминированность =====================

class TestDeterminism:
    def test_horoscope_same_for_same_day_and_sign(self):
        assert horoscope_for(TODAY, "leo") == horoscope_for(TODAY, "leo")

    def test_horoscope_consists_of_three_parts(self):
        text = horoscope_for(TODAY, "leo")
        assert any(m in text for m in HOROSCOPE_MOODS)
        assert any(a in text for a in HOROSCOPE_AREAS)
        assert any(t in text for t in HOROSCOPE_TIPS)

    def test_horoscope_varies_by_day_and_sign(self):
        days = [TODAY + timedelta(days=i) for i in range(30)]
        assert len({horoscope_for(d, "leo") for d in days}) > 10
        signs = ["aries", "taurus", "gemini", "cancer", "leo", "virgo",
                 "libra", "scorpio", "sagittarius", "capricorn", "aquarius", "pisces"]
        assert len({horoscope_for(TODAY, s) for s in signs}) > 5

    def test_affirmation_same_for_same_day(self):
        assert affirmation_for(TODAY) == affirmation_for(TODAY)
        assert affirmation_for(TODAY) in AFFIRMATIONS

    def test_affirmation_varies_by_day(self):
        days = [TODAY + timedelta(days=i) for i in range(60)]
        assert len({affirmation_for(d) for d in days}) > 6

    def test_snapshot_does_not_drift(self):
        # Фиксированный результат: ловит смену алгоритма (например, переход на hash())
        assert horoscope_for(TODAY, "capricorn") == " ".join(
            [HOROSCOPE_MOODS[2], HOROSCOPE_AREAS[7], HOROSCOPE_TIPS[0]]
        )
        assert affirmation_for(TODAY) == AFFIRMATIONS[2]

    def test_stable_across_processes_with_different_hash_seeds(self):
        code = "from core.utils import stable_index; print(stable_index('2026-12-16:affirmation', 12))"
        outputs = set()
        for seed in ("1", "2", "random"):
            result = subprocess.run(
                [sys.executable, "-c", code], capture_output=True, text=True, check=True,
                cwd=settings.BASE_DIR, env={"PYTHONHASHSEED": seed, "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
                                            "DJANGO_SETTINGS_MODULE": "config.settings"},
            )
            outputs.add(result.stdout.strip())
        assert outputs == {str(stable_index("2026-12-16:affirmation", 12))}


# ===================== Страница /fun/ =====================

@pytest.mark.django_db
class TestFunPage:
    def test_badge_on_all_four_tiles(self, client, fixed_today):
        html = fun(client).content.decode()
        assert html.count(BADGE) == 4
        for tile_id in ("horoscope", "affirmation", "tarot", "dice"):
            assert f'id="{tile_id}"' in html

    def test_no_zodiac_without_birth_date(self, client, fixed_today):
        html = fun(client).content.decode()
        assert "Укажите дату рождения" in html

    def test_horoscope_for_profile_sign_and_selected_day(self, client, fixed_today):
        Profile.objects.create(pk=1, birth_date=date(1995, 1, 10))  # Козерог
        day = date(2026, 12, 1)
        html = fun(client, day).content.decode()
        assert "Козерог" in html
        assert horoscope_for(day, "capricorn") in html
        assert affirmation_for(day) in html

    def test_same_horoscope_on_reopen(self, client, fixed_today):
        Profile.objects.create(pk=1, birth_date=date(1995, 1, 10))
        first = fun(client).context["horoscope"]
        second = fun(client).context["horoscope"]
        assert first == second

    def test_invalid_date_falls_back_to_today(self, client, fixed_today):
        resp = client.get(reverse("core:fun") + "?date=31.02")
        assert resp.context["selected"] == TODAY


# ===================== Таро =====================

@pytest.mark.django_db
class TestTarot:
    def test_no_card_before_action(self, client, fixed_today):
        resp = fun(client)
        assert resp.context["tarot"] is None
        assert "Вытянуть карту" in resp.content.decode()
        assert not TarotDraw.objects.exists()  # открытие страницы ничего не создаёт

    def test_draw_creates_card_and_shows_it(self, client, fixed_today):
        resp = draw(client, TODAY)
        assert resp.status_code == 302
        assert resp.url.endswith("?date=2026-12-16#tarot")
        d = TarotDraw.objects.get()
        assert d.date == TODAY and d.card in TAROT_BY_KEY
        html = fun(client).content.decode()
        assert TAROT_BY_KEY[d.card]["name"] in html
        assert "Вытянуть карту" not in html

    def test_repeat_draw_returns_same_card(self, client, fixed_today):
        draw(client, TODAY)
        card = TarotDraw.objects.get().card
        # Даже если генератор «выдал бы» другую карту — сохранённая не меняется
        other = next(c for c in TAROT_DECK if c["key"] != card)
        with patch("core.views._random_card_key", return_value=other["key"]):
            resp = client.post(reverse("core:tarot_draw"), {"date": TODAY.isoformat()}, follow=True)
        assert TarotDraw.objects.count() == 1
        assert TarotDraw.objects.get().card == card
        assert "уже вытянута" in resp.content.decode()

    def test_reopen_page_shows_same_card(self, client, fixed_today):
        draw(client, TODAY)
        card = TarotDraw.objects.get().card
        for _ in range(3):
            assert fun(client).context["tarot"].card == card

    def test_different_days_have_separate_cards(self, client, fixed_today):
        draw(client, TODAY)
        draw(client, TODAY - timedelta(days=1))
        assert TarotDraw.objects.count() == 2
        assert fun(client, TODAY - timedelta(days=2)).context["tarot"] is None

    def test_db_unique_profile_and_date(self):
        profile = Profile.get_solo()
        TarotDraw.objects.create(profile=profile, date=TODAY, card="sun")
        with pytest.raises(IntegrityError):
            TarotDraw.objects.create(profile=profile, date=TODAY, card="moon")

    def test_cannot_draw_for_future(self, client, fixed_today):
        resp = client.post(
            reverse("core:tarot_draw"), {"date": (TODAY + timedelta(days=1)).isoformat()}, follow=True
        )
        assert not TarotDraw.objects.exists()
        assert "будущего дня" in resp.content.decode()

    def test_reveal_animation_only_right_after_draw(self, client, fixed_today):
        draw(client, TODAY)
        assert "tarot-card--reveal" in fun(client).content.decode()
        assert "tarot-card--reveal" not in fun(client).content.decode()

    def test_draw_requires_post(self, client):
        assert client.get(reverse("core:tarot_draw")).status_code == 405


# ===================== Кубик =====================

@pytest.mark.django_db
class TestDice:
    def test_no_result_before_action(self, client, fixed_today):
        resp = fun(client)
        assert resp.context["last_roll"] is None
        assert "Бросить кубик" in resp.content.decode()

    def test_every_roll_saved_to_history(self, client, fixed_today):
        values = [3, 6, 1, 6, 2]
        with patch("core.views._roll_die", side_effect=values):
            for _ in values:
                assert roll(client, TODAY).status_code == 302
        assert DiceRoll.objects.count() == 5
        assert list(DiceRoll.objects.order_by("id").values_list("value", flat=True)) == values

        ctx = fun(client).context
        assert ctx["last_roll"].value == 2  # последний бросок
        assert ctx["day_rolls_count"] == 5
        assert [r.value for r in ctx["day_rolls"]] == list(reversed(values))

    def test_values_in_range(self, client, fixed_today):
        for _ in range(30):
            roll(client, TODAY)
        assert set(DiceRoll.objects.values_list("value", flat=True)) <= {1, 2, 3, 4, 5, 6}

    def test_history_is_per_selected_day(self, client, fixed_today):
        roll(client, TODAY)
        roll(client, TODAY - timedelta(days=1))
        roll(client, TODAY - timedelta(days=1))
        assert fun(client).context["day_rolls_count"] == 1
        assert fun(client, TODAY - timedelta(days=1)).context["day_rolls_count"] == 2

    def test_history_limited_to_last_ten(self, client, fixed_today):
        for _ in range(12):
            roll(client, TODAY)
        ctx = fun(client).context
        assert len(ctx["day_rolls"]) == 10
        assert ctx["day_rolls_count"] == 12
        assert "Показаны последние 10" in fun(client).content.decode()

    def test_cannot_roll_for_future(self, client, fixed_today):
        roll(client, TODAY + timedelta(days=1))
        assert not DiceRoll.objects.exists()

    def test_db_rejects_invalid_value(self):
        with pytest.raises(IntegrityError):
            DiceRoll.objects.create(date=TODAY, value=7)

    def test_face(self):
        assert [DiceRoll(date=TODAY, value=v).face for v in range(1, 7)] == list("⚀⚁⚂⚃⚄⚅")
