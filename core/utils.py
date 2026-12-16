"""Чистые функции: возраст, знак зодиака, валидация даты рождения.

Все функции принимают необязательный ``today`` — это упрощает тестирование границ.
"""
from __future__ import annotations

import calendar as _calendar
import hashlib
from dataclasses import dataclass
from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.utils import timezone

from .fun_content import AFFIRMATIONS, HOROSCOPE_AREAS, HOROSCOPE_MOODS, HOROSCOPE_TIPS

MAX_AGE = 120


def _today(today: date | None) -> date:
    return today or timezone.localdate()


def calculate_age(birth_date: date, today: date | None = None) -> int:
    """Полных лет на дату ``today``.

    Рождённые 29.02 в невисокосный год становятся на год старше 01.03
    (28.02 день рождения ещё не наступил).
    """
    today = _today(today)
    had_birthday = (today.month, today.day) >= (birth_date.month, birth_date.day)
    return today.year - birth_date.year - (0 if had_birthday else 1)


@dataclass(frozen=True)
class ZodiacSign:
    key: str
    name: str
    symbol: str


# (месяц, день начала знака, знак). Отсортировано по дате начала внутри года.
_ZODIAC_STARTS = [
    (1, 20, ZodiacSign("aquarius", "Водолей", "♒")),
    (2, 19, ZodiacSign("pisces", "Рыбы", "♓")),
    (3, 21, ZodiacSign("aries", "Овен", "♈")),
    (4, 20, ZodiacSign("taurus", "Телец", "♉")),
    (5, 21, ZodiacSign("gemini", "Близнецы", "♊")),
    (6, 21, ZodiacSign("cancer", "Рак", "♋")),
    (7, 23, ZodiacSign("leo", "Лев", "♌")),
    (8, 23, ZodiacSign("virgo", "Дева", "♍")),
    (9, 23, ZodiacSign("libra", "Весы", "♎")),
    (10, 23, ZodiacSign("scorpio", "Скорпион", "♏")),
    (11, 22, ZodiacSign("sagittarius", "Стрелец", "♐")),
    (12, 22, ZodiacSign("capricorn", "Козерог", "♑")),
]
CAPRICORN = _ZODIAC_STARTS[-1][2]


def zodiac_sign(birth_date: date) -> ZodiacSign:
    """Знак зодиака (тропический). Козерог длится с 22.12 по 19.01 — через Новый год."""
    md = (birth_date.month, birth_date.day)
    sign = CAPRICORN  # 01.01–19.01 — продолжение Козерога с прошлого года
    for month, day, candidate in _ZODIAC_STARTS:
        if md >= (month, day):
            sign = candidate
        else:
            break
    return sign


def validate_birth_date(value: date, today: date | None = None) -> None:
    """Дата рождения не в будущем и возраст не больше MAX_AGE.

    Корректность самой даты (например, 31.02) проверяет парсер формы:
    объект ``date`` с несуществующим днём создать нельзя.
    """
    today = _today(today)
    if value > today:
        raise ValidationError("Дата рождения не может быть в будущем.", code="future")
    if calculate_age(value, today) > MAX_AGE:
        raise ValidationError(
            f"Возраст не может превышать {MAX_AGE} лет. Проверьте год рождения.",
            code="too_old",
        )


# ---------------------------------------------------------------------------
# Календарь
# ---------------------------------------------------------------------------
def today() -> date:
    """Текущая дата в часовом поясе проекта."""
    return timezone.localdate()


def parse_date_param(value: str | None, default: date | None = None) -> date | None:
    """Разбирает ``YYYY-MM-DD`` из query/POST. Пусто или мусор → ``default``."""
    if not value:
        return default
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return default


def shift_month(d: date, delta: int) -> date:
    """Сдвиг на ``delta`` месяцев с сохранением дня, насколько это возможно
    (31.01 + 1 месяц → 28/29.02)."""
    month_index = d.year * 12 + (d.month - 1) + delta
    year, month = divmod(month_index, 12)
    month += 1
    last_day = _calendar.monthrange(year, month)[1]
    return date(year, month, min(d.day, last_day))


def month_grid(year: int, month: int) -> list[list[date]]:
    """Недели месяца (Пн–Вс), включая хвосты соседних месяцев."""
    return _calendar.Calendar(firstweekday=0).monthdatescalendar(year, month)


def current_streak(done_dates: set[date], schedule: list[int], end: date) -> int:
    """Серия подряд выполненных дней по расписанию, заканчивающаяся ``end``.

    Дни вне расписания пропускаются. Если ``end`` ещё не отмечен, серия
    считается с предыдущего запланированного дня — день ещё не закончился.
    """
    if not done_dates:
        return 0
    earliest = min(done_dates)
    streak = 0
    day = end
    while day >= earliest:
        scheduled = not schedule or day.weekday() in schedule
        if scheduled:
            if day in done_dates:
                streak += 1
            elif day != end:
                break
        day -= timedelta(days=1)
    return streak


# ---------------------------------------------------------------------------
# Развлекательный контент (детерминированно от даты)
# ---------------------------------------------------------------------------

def stable_index(key: str, n: int) -> int:
    """Индекс 0..n-1, стабильный между запусками и процессами.

    Встроенный ``hash()`` для строк рандомизирован (PYTHONHASHSEED),
    поэтому используется sha256.
    """
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % n


def stable_choice(items, key: str):
    return items[stable_index(key, len(items))]


def horoscope_for(day: date, sign_key: str) -> str:
    """Гороскоп на день для знака: одинаков для одной пары (дата, знак)."""
    base = f"{day.isoformat()}:{sign_key}"
    return " ".join([
        stable_choice(HOROSCOPE_MOODS, base + ":mood"),
        stable_choice(HOROSCOPE_AREAS, base + ":area"),
        stable_choice(HOROSCOPE_TIPS, base + ":tip"),
    ])


def affirmation_for(day: date) -> str:
    """Установка дня: одна на дату для всех."""
    return stable_choice(AFFIRMATIONS, f"{day.isoformat()}:affirmation")
