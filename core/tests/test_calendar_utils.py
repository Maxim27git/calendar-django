from datetime import date, timedelta

import pytest

from core.utils import current_streak, month_grid, parse_date_param, shift_month

DEFAULT = date(2026, 12, 15)


class TestParseDateParam:
    def test_iso(self):
        assert parse_date_param("2026-03-01", DEFAULT) == date(2026, 3, 1)

    @pytest.mark.parametrize("value", [None, "", "abc", "2026-02-30", "15.12.2026"])
    def test_fallback(self, value):
        assert parse_date_param(value, DEFAULT) == DEFAULT


class TestShiftMonth:
    @pytest.mark.parametrize(
        "d, delta, expected",
        [
            (date(2026, 12, 15), 1, date(2027, 1, 15)),  # через Новый год вперёд
            (date(2027, 1, 15), -1, date(2026, 12, 15)),  # и назад
            (date(2026, 1, 31), 1, date(2026, 2, 28)),
            (date(2028, 1, 31), 1, date(2028, 2, 29)),  # високосный
            (date(2026, 3, 31), -1, date(2026, 2, 28)),
            (date(2026, 5, 10), 12, date(2027, 5, 10)),
        ],
    )
    def test_shift(self, d, delta, expected):
        assert shift_month(d, delta) == expected


class TestMonthGrid:
    def test_weeks_start_monday_and_cover_month(self):
        weeks = month_grid(2026, 12)
        assert all(len(w) == 7 for w in weeks)
        assert all(w[0].weekday() == 0 for w in weeks)
        days = [d for w in weeks for d in w]
        assert date(2026, 12, 1) in days and date(2026, 12, 31) in days

    def test_feb_2027_starts_on_monday(self):
        # 01.02.2027 — понедельник, лишних дней января нет
        assert month_grid(2027, 2)[0][0] == date(2027, 2, 1)


class TestCurrentStreak:
    END = date(2026, 12, 15)  # вторник

    def days(self, *offsets):
        return {self.END - timedelta(days=o) for o in offsets}

    def test_empty(self):
        assert current_streak(set(), [], self.END) == 0

    def test_daily_including_today(self):
        assert current_streak(self.days(0, 1, 2), [], self.END) == 3

    def test_today_not_done_yet_does_not_break(self):
        assert current_streak(self.days(1, 2), [], self.END) == 2

    def test_gap_breaks(self):
        assert current_streak(self.days(0, 1, 3, 4), [], self.END) == 2

    def test_unscheduled_days_skipped(self):
        # Расписание Пн/Ср/Пт. 15.12 — Вт (не по расписанию), 14 — Пн, 12 — Пт, 10 — Ср
        done = {date(2026, 12, 14), date(2026, 12, 11), date(2026, 12, 9)}
        assert current_streak(done, [0, 2, 4], self.END) == 3

    def test_missed_scheduled_day_breaks(self):
        done = {date(2026, 12, 14), date(2026, 12, 9)}  # пропущена пятница 11.12
        assert current_streak(done, [0, 2, 4], self.END) == 1
