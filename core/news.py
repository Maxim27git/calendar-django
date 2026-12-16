"""Новости: загрузка из GNews, fallback на демо-данные, ранжирование по интересам.

Публичное API модуля:
- ``get_news(interests)`` → ``NewsResult`` (реальные новости или демо с ``is_mock=True``);
- ``rank_news(items, profile, weights=None)`` → список ``RankedNews`` с причинами выбора.
"""
from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from .constants import TOPIC_LABELS

logger = logging.getLogger(__name__)

INTEREST_SCORE = 2  # +2 за каждое совпадение с интересом, нейтральные — 0 (без штрафа)

# Интерес → категория GNews (у travel/games/auto своей категории нет — только ключевые слова)
TOPIC_TO_GNEWS_CATEGORY = {
    "tech": "technology",
    "science": "science",
    "business": "business",
    "sport": "sports",
    "culture": "entertainment",
    "health": "health",
    "politics": "world",
}

# Ключевые слова для поиска интереса в заголовке и описании.
# Обычное слово — основа: совпадает с началом слова («смартфон» → «смартфоны»).
# Слово с «=» на конце — только целиком: «ии=» не найдётся внутри «Италии».
TOPIC_KEYWORDS = {
    "tech": ["технолог", "смартфон", "нейросет", "искусственн", "ии=", "гаджет", "программ", "софт",
             "интернет", "кибер", "робот", "процессор", "чип", "apple", "google", "android", "iphone"],
    "science": ["наук", "науч", "учён", "учен", "исследова", "космос", "космич", "астроном", "физик",
                "биолог", "комет", "планет", "nasa", "роскосмос"],
    "business": ["бизнес", "экономи", "рынок", "рынк", "компани", "акци", "инвест", "банк", "рубл",
                 "доллар", "ставк", "инфляц", "бирж"],
    "sport": ["спорт", "футбол", "хоккей", "теннис", "матч", "чемпионат", "турнир", "олимпи",
              "сборн", "кхл=", "рпл=", "гол=", "голы="],
    "culture": ["кино", "фильм", "сериал", "театр", "музе", "выставк", "концерт", "музык",
                "книг", "писател", "актёр", "актер", "режиссёр", "режиссер", "премьер"],
    "health": ["здоров", "медицин", "врач", "болезн", "вакцин", "лечени", "минздрав", "пациент",
               "диет", "сон=", "сна="],
    "travel": ["путешеств", "туризм", "турист", "отпуск", "авиа", "перелёт", "перелет", "отел",
               "виза=", "визы=", "курорт"],
    "games": ["игр", "геймер", "киберспорт", "playstation", "xbox", "nintendo", "steam"],
    "politics": ["политик", "выбор", "президент", "правительств", "госдум", "министр", "санкци",
                 "переговор", "парламент"],
    "auto": ["автомоб", "автопром", "машин", "водител", "электромобил", "двигател", "дтп=",
             "зарядн", "tesla"],
}
def _keyword_regex(word: str) -> str:
    if word.endswith("="):
        return re.escape(word[:-1]) + r"\b"
    return re.escape(word) + r"\w*"


_TOPIC_PATTERNS = {
    topic: re.compile(r"\b(?:" + "|".join(map(_keyword_regex, words)) + r")", re.IGNORECASE)
    for topic, words in TOPIC_KEYWORDS.items()
}


@dataclass(frozen=True)
class NewsItem:
    title: str
    url: str
    source: str
    description: str = ""
    published_at: datetime | None = None
    category: str | None = None  # ключ темы из TOPICS, если источник его сообщил
    is_mock: bool = False

    @property
    def id(self) -> str:
        """Стабильный идентификатор (для отметок «интересно/не интересно» на этапе 5)."""
        return hashlib.sha1(self.url.encode("utf-8")).hexdigest()[:16]


@dataclass
class NewsResult:
    items: list[NewsItem]
    is_mock: bool = False
    error: str | None = None  # почему источник недоступен (для плашки)
    warning: str | None = None  # часть запросов не удалась, но реальные новости есть
    from_cache: bool = False


@dataclass
class RankedNews:
    item: NewsItem
    score: float = 0
    matched_topics: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)  # что именно совпало

    @property
    def reason(self) -> str:
        if not self.matched_topics:
            return "Общая лента"
        labels = ", ".join(TOPIC_LABELS[t] for t in self.matched_topics)
        noun = "интересом" if len(self.matched_topics) == 1 else "интересами"
        return f"Совпадает с {noun}: {labels}"


class NewsSourceError(Exception):
    """Источник недоступен или ответил неожиданно. Текст — для пользователя."""


# ---------------------------------------------------------------------------
# Источник: GNews
# ---------------------------------------------------------------------------

def _parse_datetime(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if timezone.is_aware(dt) else dt.replace(tzinfo=dt_timezone.utc)


def parse_gnews(payload, category: str | None = None) -> list[NewsItem]:
    """Разбирает ответ GNews. Битые статьи пропускает, неверную структуру — отвергает."""
    if not isinstance(payload, dict) or not isinstance(payload.get("articles"), list):
        raise NewsSourceError("Источник вернул ответ в неожиданном формате.")
    items = []
    for art in payload["articles"]:
        if not isinstance(art, dict):
            continue
        title, url = art.get("title"), art.get("url")
        if not (isinstance(title, str) and title.strip() and isinstance(url, str)
                and url.startswith(("http://", "https://"))):
            continue
        source = art.get("source") if isinstance(art.get("source"), dict) else {}
        items.append(NewsItem(
            title=title.strip(),
            url=url,
            source=str(source.get("name") or "Источник не указан"),
            description=str(art.get("description") or "").strip(),
            published_at=_parse_datetime(art.get("publishedAt")),
            category=category,
        ))
    return items


def fetch_gnews(category: str | None = None) -> list[NewsItem]:
    """Один запрос к GNews. Все ошибки сети/HTTP/формата → NewsSourceError."""
    params = {"lang": settings.NEWS_LANG, "max": settings.NEWS_MAX_ITEMS, "apikey": settings.NEWS_API_KEY}
    gnews_category = TOPIC_TO_GNEWS_CATEGORY.get(category) if category else "general"
    params["category"] = gnews_category
    timeout = settings.NEWS_TIMEOUT
    try:
        resp = requests.get(settings.NEWS_API_URL, params=params, timeout=timeout)
    except requests.Timeout as exc:
        raise NewsSourceError(f"Источник не ответил за {timeout:g} с.") from exc
    except requests.RequestException as exc:
        raise NewsSourceError("Не удалось подключиться к источнику новостей.") from exc

    if resp.status_code in (401, 403):
        raise NewsSourceError("Источник отклонил ключ API (проверьте NEWS_API_KEY).")
    if resp.status_code == 429:
        raise NewsSourceError("Исчерпан лимит запросов бесплатного тарифа.")
    if resp.status_code >= 400:
        raise NewsSourceError(f"Источник вернул ошибку {resp.status_code}.")
    try:
        payload = resp.json()
    except ValueError as exc:
        raise NewsSourceError("Источник вернул ответ в неожиданном формате.") from exc
    return parse_gnews(payload, category=category)


def _cached_fetch(category: str | None) -> tuple[list[NewsItem] | None, str | None, bool]:
    """(items, error, from_cache). Успех кешируется на NEWS_CACHE_SECONDS, ошибка — на минуту."""
    key = f"news:gnews:{settings.NEWS_LANG}:{category or 'general'}"
    cached = cache.get(key)
    if cached is not None:
        return cached["items"], cached["error"], True
    try:
        items, error = fetch_gnews(category), None
        ttl = settings.NEWS_CACHE_SECONDS
    except NewsSourceError as exc:
        logger.warning("Источник новостей недоступен (%s): %s", category or "general", exc)
        items, error = None, str(exc)
        ttl = settings.NEWS_ERROR_CACHE_SECONDS
    cache.set(key, {"items": items, "error": error}, ttl)
    return items, error, False


def get_news(interests: list[str] | None = None) -> NewsResult:
    """Общая лента + ленты категорий интересов. При полной недоступности — демо."""
    if settings.NEWS_FORCE_MOCK:
        return NewsResult(items=mock_news(), is_mock=True, error="Включён демо-режим (NEWS_FORCE_MOCK).")
    if not settings.NEWS_API_KEY:
        return NewsResult(items=mock_news(), is_mock=True, error="Не задан ключ NEWS_API_KEY.")

    categories = [None]
    for topic in interests or []:
        if topic in TOPIC_TO_GNEWS_CATEGORY and topic not in categories:
            categories.append(topic)
    categories = categories[: 1 + settings.NEWS_MAX_CATEGORY_REQUESTS]

    items, errors, seen, all_cached = [], [], set(), True
    successes = 0
    for category in categories:
        fetched, error, from_cache = _cached_fetch(category)
        all_cached &= from_cache
        if fetched is None:
            errors.append(error)
            continue
        successes += 1
        for item in fetched:
            if item.url not in seen:  # одна статья может прийти и в общей ленте, и в категории
                seen.add(item.url)
                items.append(item)

    if successes == 0:
        return NewsResult(items=mock_news(), is_mock=True, error=errors[0])
    warning = "Часть подборки недоступна: " + errors[0] if errors else None
    return NewsResult(items=items, warning=warning, from_cache=all_cached)


# ---------------------------------------------------------------------------
# Демо-данные: явно помечены, без ссылок на реальные сайты
# ---------------------------------------------------------------------------

_MOCK = [
    ("tech", "Демо: новый смартфон получил экран, который не бликует на солнце",
     "Пример новости о технологиях для проверки подборки."),
    ("science", "Демо: учёные описали необычный способ наблюдать за кометами",
     "Пример научной новости."),
    ("business", "Демо: небольшие компании чаще переходят на четырёхдневную неделю",
     "Пример новости об экономике."),
    ("sport", "Демо: в финале турнира по хоккею победила команда-дебютант",
     "Пример спортивной новости."),
    ("culture", "Демо: в музее открылась выставка о истории кино",
     "Пример новости о культуре."),
    ("health", "Демо: врачи напомнили, почему важен регулярный сон",
     "Пример новости о здоровье."),
    ("travel", "Демо: туристы всё чаще выбирают путешествия на поезде",
     "Пример новости о путешествиях."),
    ("games", "Демо: инди-игра о садоводстве стала хитом сезона",
     "Пример новости об играх."),
    ("auto", "Демо: электромобили получили новую сеть зарядных станций",
     "Пример новости об авто."),
    (None, "Демо: в городе прошёл первый снегопад этой зимы",
     "Пример новости общей ленты."),
]


def mock_news() -> list[NewsItem]:
    now = timezone.now()
    return [
        NewsItem(
            title=title,
            url=f"https://example.invalid/demo/{i}",  # .invalid — гарантированно несуществующий домен
            source="Демо-данные",
            description=description,
            published_at=now - timedelta(hours=i),
            category=topic,
            is_mock=True,
        )
        for i, (topic, title, description) in enumerate(_MOCK)
    ]


# ---------------------------------------------------------------------------
# Ранжирование
# ---------------------------------------------------------------------------

def match_topics(item: NewsItem, topics: list[str]) -> list[tuple[str, str]]:
    """[(тема, доказательство)] для тем из ``topics``, которым соответствует новость."""
    text = f"{item.title} {item.description}"
    found = []
    for topic in topics:
        if topic not in TOPIC_LABELS:
            continue
        if item.category == topic:
            found.append((topic, f"категория источника «{TOPIC_LABELS[topic]}»"))
            continue
        pattern = _TOPIC_PATTERNS.get(topic)
        m = pattern.search(text) if pattern else None
        if m:
            found.append((topic, f"слово «{m.group(0).lower()}» в тексте"))
    return found


def rank_news(items: list[NewsItem], profile, weights: dict[str, float] | None = None) -> list[RankedNews]:
    """Сортирует новости: совпадения с интересами выше, внутри — свежие выше.

    score = +INTEREST_SCORE за каждый совпавший интерес (+ ``weights[topic]`` —
    поправки адаптации с этапа 5). Нейтральные новости получают 0, не штрафуются.
    """
    interests = list(getattr(profile, "interests", None) or [])
    weights = weights or {}
    ranked = []
    for item in items:
        matches = match_topics(item, interests)
        topics = [t for t, _ in matches]
        score = sum(INTEREST_SCORE + weights.get(t, 0) for t in topics)
        ranked.append(RankedNews(
            item=item,
            score=score,
            matched_topics=topics,
            evidence=[e for _, e in matches],
        ))
    oldest = datetime.min.replace(tzinfo=dt_timezone.utc)
    ranked.sort(key=lambda r: (r.score, r.item.published_at or oldest), reverse=True)
    return ranked
