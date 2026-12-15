from datetime import date

import pytest
from django.core.exceptions import ValidationError

from core.utils import MAX_AGE, calculate_age, validate_birth_date, zodiac_sign


class TestCalculateAge:
    def test_before_birthday(self):
        assert calculate_age(date(1990, 6, 15), today=date(2026, 6, 14)) == 35

    def test_on_birthday(self):
        assert calculate_age(date(1990, 6, 15), today=date(2026, 6, 15)) == 36

    def test_after_birthday(self):
        assert calculate_age(date(1990, 6, 15), today=date(2026, 6, 16)) == 36

    def test_born_today(self):
        assert calculate_age(date(2026, 12, 15), today=date(2026, 12, 15)) == 0

    # --- 29 февраля ---
    def test_leap_day_on_28_feb_non_leap_year(self):
        # 28.02 невисокосного года день рождения ещё не наступил
        assert calculate_age(date(2000, 2, 29), today=date(2001, 2, 28)) == 0

    def test_leap_day_on_1_mar_non_leap_year(self):
        assert calculate_age(date(2000, 2, 29), today=date(2001, 3, 1)) == 1

    def test_leap_day_on_29_feb_leap_year(self):
        assert calculate_age(date(2000, 2, 29), today=date(2004, 2, 29)) == 4

    def test_leap_day_on_28_feb_leap_year(self):
        assert calculate_age(date(2000, 2, 29), today=date(2004, 2, 28)) == 3

    # --- Новый год ---
    def test_new_year_eve_birthday(self):
        assert calculate_age(date(2000, 12, 31), today=date(2026, 12, 30)) == 25
        assert calculate_age(date(2000, 12, 31), today=date(2026, 12, 31)) == 26

    def test_new_year_birthday(self):
        assert calculate_age(date(2000, 1, 1), today=date(2025, 12, 31)) == 25
        assert calculate_age(date(2000, 1, 1), today=date(2026, 1, 1)) == 26


class TestZodiacSign:
    @pytest.mark.parametrize(
        "d, expected",
        [
            # Козерог через Новый год: 22.12 — 19.01
            (date(1999, 12, 21), "sagittarius"),
            (date(1999, 12, 22), "capricorn"),
            (date(1999, 12, 31), "capricorn"),
            (date(2000, 1, 1), "capricorn"),
            (date(2000, 1, 19), "capricorn"),
            (date(2000, 1, 20), "aquarius"),
            # 29.02 — Рыбы
            (date(2000, 2, 29), "pisces"),
            # Границы всех знаков
            (date(2000, 2, 18), "aquarius"),
            (date(2000, 2, 19), "pisces"),
            (date(2000, 3, 20), "pisces"),
            (date(2000, 3, 21), "aries"),
            (date(2000, 4, 19), "aries"),
            (date(2000, 4, 20), "taurus"),
            (date(2000, 5, 20), "taurus"),
            (date(2000, 5, 21), "gemini"),
            (date(2000, 6, 20), "gemini"),
            (date(2000, 6, 21), "cancer"),
            (date(2000, 7, 22), "cancer"),
            (date(2000, 7, 23), "leo"),
            (date(2000, 8, 22), "leo"),
            (date(2000, 8, 23), "virgo"),
            (date(2000, 9, 22), "virgo"),
            (date(2000, 9, 23), "libra"),
            (date(2000, 10, 22), "libra"),
            (date(2000, 10, 23), "scorpio"),
            (date(2000, 11, 21), "scorpio"),
            (date(2000, 11, 22), "sagittarius"),
        ],
    )
    def test_boundaries(self, d, expected):
        assert zodiac_sign(d).key == expected

    def test_has_russian_name_and_symbol(self):
        sign = zodiac_sign(date(2000, 1, 5))
        assert sign.name == "Козерог"
        assert sign.symbol == "♑"


class TestValidateBirthDate:
    TODAY = date(2026, 12, 15)

    def test_valid_date(self):
        validate_birth_date(date(1990, 5, 5), today=self.TODAY)  # не бросает

    def test_today_is_valid(self):
        validate_birth_date(self.TODAY, today=self.TODAY)

    def test_tomorrow_is_future(self):
        with pytest.raises(ValidationError) as exc:
            validate_birth_date(date(2026, 12, 16), today=self.TODAY)
        assert exc.value.code == "future"

    def test_far_future(self):
        with pytest.raises(ValidationError):
            validate_birth_date(date(2100, 1, 1), today=self.TODAY)

    def test_exactly_max_age_is_valid(self):
        validate_birth_date(date(2026 - MAX_AGE, 12, 15), today=self.TODAY)

    def test_older_than_max_age(self):
        # 121 год исполнился сегодня
        with pytest.raises(ValidationError) as exc:
            validate_birth_date(date(2026 - MAX_AGE - 1, 12, 15), today=self.TODAY)
        assert exc.value.code == "too_old"

    def test_max_age_boundary_day_before_birthday(self):
        # Завтра исполнится 121, сегодня ещё 120 — допустимо
        validate_birth_date(date(2026 - MAX_AGE - 1, 12, 16), today=self.TODAY)

    def test_leap_day_birth_valid(self):
        validate_birth_date(date(2000, 2, 29), today=self.TODAY)
