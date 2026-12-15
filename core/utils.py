"""Чистые функции: возраст, знак зодиака, валидация даты рождения.

Все функции принимают необязательный ``today`` — это упрощает тестирование границ.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from django.core.exceptions import ValidationError
from django.utils import timezone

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
