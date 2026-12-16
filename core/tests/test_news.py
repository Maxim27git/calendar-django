from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests
from django.core.cache import cache
from django.urls import reverse

from core.models import Profile
from core.news import NewsItem, NewsSourceError, fetch_gnews, get_news, mock_news, parse_gnews, rank_news

FRAGMENT = {"HTTP_X_REQUESTED_WITH": "fetch"}


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api_key(settings):
    settings.NEWS_API_KEY = "test-key"
    settings.NEWS_FORCE_MOCK = False
    return settings


@pytest.fixture
def no_key(settings):
    settings.NEWS_API_KEY = ""
    settings.NEWS_FORCE_MOCK = False
    return settings


def article(title, url=None, desc="", source="Тестовый источник", published="2026-12-16T09:00:00Z"):
    return {
        "title": title,
        "description": desc,
        "url": url or f"https://news.example.com/{abs(hash(title))}",
        "publishedAt": published,
        "source": {"name": source, "url": "https://news.example.com"},
    }


def response(status=200, payload=None, json_error=False):
    resp = MagicMock(status_code=status)
    if json_error:
        resp.json.side_effect = ValueError("not json")
    else:
        resp.json.return_value = payload
    return resp


def profile(*interests):
    return SimpleNamespace(interests=list(interests))


# ============================ Источник (мок API) ============================

class TestFetch:
    def test_success(self, api_key):
        payload = {"totalArticles": 2, "articles": [
            article("Первая", url="https://a.example/1", published="2026-12-16T10:00:00Z"),
            article("Вторая", url="https://a.example/2", published=None),
        ]}
        with patch("core.news.requests.get", return_value=response(payload=payload)) as get:
            items = fetch_gnews()
        assert [i.title for i in items] == ["Первая", "Вторая"]
        assert items[0].source == "Тестовый источник"
        assert items[0].published_at == datetime(2026, 12, 16, 10, tzinfo=dt_timezone.utc)
        assert items[1].published_at is None
        assert not items[0].is_mock
        # ключ, язык, таймаут из settings
        _, kwargs = get.call_args
        assert kwargs["params"]["apikey"] == "test-key"
        assert kwargs["params"]["lang"] == "ru"
        assert kwargs["timeout"] == api_key.NEWS_TIMEOUT

    def test_category_request_marks_items(self, api_key):
        payload = {"articles": [article("Что-то", url="https://a.example/x")]}
        with patch("core.news.requests.get", return_value=response(payload=payload)) as get:
            items = fetch_gnews("tech")
        assert get.call_args.kwargs["params"]["category"] == "technology"
        assert items[0].category == "tech"

    def test_timeout(self, api_key):
        with patch("core.news.requests.get", side_effect=requests.Timeout()):
            with pytest.raises(NewsSourceError, match="не ответил за 5 с"):
                fetch_gnews()

    def test_connection_error(self, api_key):
        with patch("core.news.requests.get", side_effect=requests.ConnectionError()):
            with pytest.raises(NewsSourceError, match="Не удалось подключиться"):
                fetch_gnews()

    @pytest.mark.parametrize("status, message", [
        (500, "ошибку 500"),
        (503, "ошибку 503"),
        (401, "отклонил ключ"),
        (403, "отклонил ключ"),
        (429, "лимит запросов"),
    ])
    def test_http_errors(self, api_key, status, message):
        with patch("core.news.requests.get", return_value=response(status=status, payload={})):
            with pytest.raises(NewsSourceError, match=message):
                fetch_gnews()

    def test_empty_list(self, api_key):
        with patch("core.news.requests.get", return_value=response(payload={"totalArticles": 0, "articles": []})):
            assert fetch_gnews() == []

    @pytest.mark.parametrize("payload", [None, [], {"foo": 1}, {"articles": "nope"}])
    def test_unexpected_format(self, api_key, payload):
        with patch("core.news.requests.get", return_value=response(payload=payload)):
            with pytest.raises(NewsSourceError, match="неожиданном формате"):
                fetch_gnews()

    def test_not_json(self, api_key):
        with patch("core.news.requests.get", return_value=response(json_error=True)):
            with pytest.raises(NewsSourceError, match="неожиданном формате"):
                fetch_gnews()

    def test_broken_articles_skipped(self):
        items = parse_gnews({"articles": [
            "мусор",
            {"title": "", "url": "https://a.example/1"},
            {"title": "Без ссылки"},
            {"title": "Плохая ссылка", "url": "javascript:alert(1)"},
            {"title": "Нормальная", "url": "https://a.example/ok", "source": "строка вместо объекта"},
        ]})
        assert [i.title for i in items] == ["Нормальная"]
        assert items[0].source == "Источник не указан"


# ============================ Fallback ============================

class TestFallback:
    def test_no_key_gives_mock_without_request(self, no_key):
        with patch("core.news.requests.get") as get:
            result = get_news(["tech"])
        get.assert_not_called()
        assert result.is_mock
        assert "NEWS_API_KEY" in result.error
        assert result.items and all(i.is_mock for i in result.items)

    def test_force_mock(self, api_key):
        api_key.NEWS_FORCE_MOCK = True
        with patch("core.news.requests.get") as get:
            result = get_news()
        get.assert_not_called()
        assert result.is_mock

    @pytest.mark.parametrize("effect", [requests.Timeout(), requests.ConnectionError()])
    def test_api_error_gives_mock(self, api_key, effect):
        with patch("core.news.requests.get", side_effect=effect):
            result = get_news(["tech"])
        assert result.is_mock
        assert result.error
        assert all(i.is_mock for i in result.items)

    def test_http_500_gives_mock(self, api_key):
        with patch("core.news.requests.get", return_value=response(status=500, payload={})):
            result = get_news()
        assert result.is_mock and "500" in result.error

    def test_empty_real_list_is_not_replaced_by_mock(self, api_key):
        with patch("core.news.requests.get", return_value=response(payload={"articles": []})):
            result = get_news()
        assert not result.is_mock
        assert result.items == []

    def test_partial_failure_keeps_real_news(self, api_key):
        ok = response(payload={"articles": [article("Реальная", url="https://a.example/1")]})
        with patch("core.news.requests.get", side_effect=[ok, requests.Timeout()]):
            result = get_news(["tech"])
        assert not result.is_mock
        assert [i.title for i in result.items] == ["Реальная"]
        assert "Часть подборки недоступна" in result.warning

    def test_requests_general_plus_interest_categories(self, api_key):
        ok = response(payload={"articles": []})
        with patch("core.news.requests.get", return_value=ok) as get:
            # travel без категории GNews, дубли игнорируются, максимум 3 категории
            get_news(["tech", "travel", "tech", "sport", "science", "health"])
        cats = [c.kwargs["params"]["category"] for c in get.call_args_list]
        assert cats == ["general", "technology", "sports", "science"]

    def test_duplicates_across_feeds_removed(self, api_key):
        same = article("Одна и та же", url="https://a.example/same")
        ok = response(payload={"articles": [same]})
        with patch("core.news.requests.get", return_value=ok):
            result = get_news(["tech"])
        assert len(result.items) == 1

    def test_success_is_cached(self, api_key):
        ok = response(payload={"articles": [article("Кеш", url="https://a.example/c")]})
        with patch("core.news.requests.get", return_value=ok) as get:
            first = get_news()
            second = get_news()
        assert get.call_count == 1
        assert not first.from_cache and second.from_cache

    def test_error_cached_briefly(self, api_key):
        with patch("core.news.requests.get", side_effect=requests.Timeout()) as get:
            get_news()
            get_news()
        assert get.call_count == 1  # второй раз не ждём таймаут снова

    def test_mock_items_are_clearly_fake(self):
        for item in mock_news():
            assert item.is_mock
            assert item.title.startswith("Демо:")
            assert item.source == "Демо-данные"
            assert ".invalid/" in item.url  # несуществующий домен


# ============================ Ранжирование ============================

def item(title, desc="", category=None, hours_ago=0):
    return NewsItem(
        title=title, url=f"https://a.example/{abs(hash(title))}", source="S", description=desc,
        category=category, published_at=datetime(2026, 12, 16, 12, tzinfo=dt_timezone.utc) - timedelta(hours=hours_ago),
    )


class TestRanking:
    def test_interest_match_above_neutral(self):
        items = [
            item("Погода на выходные", hours_ago=0),          # свежая, нейтральная
            item("Новый смартфон представлен", hours_ago=5),  # старее, но совпадает
        ]
        ranked = rank_news(items, profile("tech"))
        assert ranked[0].item.title == "Новый смартфон представлен"
        assert ranked[0].score == 2 and ranked[1].score == 0

    def test_reason_texts(self):
        ranked = rank_news([item("Новый смартфон"), item("Погода")], profile("tech"))
        assert ranked[0].reason == "Совпадает с интересом: Технологии"
        assert ranked[1].reason == "Общая лента"

    def test_multiple_interests(self):
        ranked = rank_news([item("Футбольный клуб купил акции банка")], profile("sport", "business"))
        assert ranked[0].score == 4
        assert ranked[0].reason == "Совпадает с интересами: Спорт, Бизнес и экономика"

    def test_category_match_and_evidence(self):
        r = rank_news([item("Без ключевых слов", category="science")], profile("science"))[0]
        assert r.matched_topics == ["science"]
        assert "категория источника" in r.evidence[0]

    def test_keyword_evidence(self):
        r = rank_news([item("Что-то", desc="Рынок смартфонов вырос")], profile("tech"))[0]
        assert r.evidence == ["слово «смартфонов» в тексте"]

    def test_neutral_not_penalized_and_sorted_by_date(self):
        ranked = rank_news([item("Старая", hours_ago=3), item("Свежая", hours_ago=1)], profile("tech"))
        assert [r.item.title for r in ranked] == ["Свежая", "Старая"]
        assert all(r.score == 0 for r in ranked)

    def test_no_interests_general_feed(self):
        ranked = rank_news([item("Новый смартфон")], profile())
        assert ranked[0].reason == "Общая лента"

    def test_profile_none_interests(self):
        assert rank_news([item("Х")], SimpleNamespace(interests=None))[0].score == 0

    def test_whole_word_keywords(self):
        # «ии» не должно находиться внутри «Италии», «автор» — не «авто»
        assert rank_news([item("Новости из Италии")], profile("tech"))[0].score == 0
        assert rank_news([item("ИИ пишет код")], profile("tech"))[0].score == 2
        assert rank_news([item("Автор новой книги")], profile("auto"))[0].score == 0

    def test_category_only_counts_for_users_interests(self):
        r = rank_news([item("Х", category="sport")], profile("tech"))[0]
        assert r.score == 0

    def test_weights_hook_for_stage_5(self):
        items = [item("Новый смартфон", hours_ago=0), item("Матч года", hours_ago=0)]
        ranked = rank_news(items, profile("tech", "sport"), weights={"tech": -3})
        assert [r.item.title for r in ranked] == ["Матч года", "Новый смартфон"]
        assert ranked[1].score == -1

    def test_mock_news_ranked_too(self):
        ranked = rank_news(mock_news(), profile("games"))
        assert ranked[0].matched_topics == ["games"]

    def test_item_id_stable(self):
        assert item("A").id == item("A").id
        assert len(item("A").id) == 16


# ============================ Страница ============================

@pytest.mark.django_db
class TestNewsPage:
    def test_shell_has_skeleton_and_loader(self, client, no_key):
        html = client.get(reverse("core:news")).content.decode()
        assert "news-skeleton" in html           # loading
        assert "data-news-error" in html         # error-блок для сбоя загрузки
        assert reverse("core:news_feed") in html
        assert "js/news.js" in html

    def test_get_without_key_does_not_fail_and_shows_demo(self, client, no_key):
        resp = client.get(reverse("core:news_feed"), **FRAGMENT)
        assert resp.status_code == 200
        html = resp.content.decode()
        assert "Демо-режим: источник новостей недоступен" in html
        assert "а не реальные новости" in html
        assert "Не задан ключ NEWS_API_KEY" in html
        assert 'data-state="mock"' in html

    def test_mock_items_have_no_external_links(self, client, no_key):
        html = client.get(reverse("core:news_feed"), **FRAGMENT).content.decode()
        assert "example.invalid" not in html
        assert "mock-tag" in html

    def test_why_block_in_html(self, client, api_key):
        Profile.objects.create(pk=1, interests=["tech"])
        payload = {"articles": [
            article("Погода", url="https://a.example/1"),
            article("Новый смартфон", url="https://a.example/2"),
        ]}
        with patch("core.news.requests.get", return_value=response(payload=payload)):
            html = client.get(reverse("core:news_feed"), **FRAGMENT).content.decode()
        assert html.count("Почему выбрано") == 2
        assert "Совпадает с интересом: Технологии" in html
        assert "Общая лента" in html
        assert html.index("Новый смартфон") < html.index("Погода")
        assert "Демо-режим" not in html

    def test_real_item_fields(self, client, api_key):
        payload = {"articles": [article("Заголовок", url="https://a.example/x", source="РИА Тест",
                                        published="2026-12-16T09:30:00Z")]}
        with patch("core.news.requests.get", return_value=response(payload=payload)):
            html = client.get(reverse("core:news_feed"), **FRAGMENT).content.decode()
        assert 'href="https://a.example/x" target="_blank" rel="noopener noreferrer"' in html
        assert "РИА Тест" in html
        assert "<time" in html

    def test_error_state_api_down(self, client, api_key):
        with patch("core.news.requests.get", side_effect=requests.Timeout()):
            resp = client.get(reverse("core:news_feed"), **FRAGMENT)
        assert resp.status_code == 200
        html = resp.content.decode()
        assert "Демо-режим" in html and "не ответил" in html

    def test_empty_state(self, client, api_key):
        with patch("core.news.requests.get", return_value=response(payload={"articles": []})):
            html = client.get(reverse("core:news_feed"), **FRAGMENT).content.decode()
        assert 'data-state="empty"' in html
        assert "не вернул ни одной новости" in html
        assert "Демо-режим" not in html

    def test_interests_change_reorders(self, client, api_key):
        payload = {"articles": [
            article("Новый смартфон", url="https://a.example/1", published="2026-12-16T10:00:00Z"),
            article("Финал чемпионата по футболу", url="https://a.example/2", published="2026-12-16T09:00:00Z"),
        ]}
        p = Profile.objects.create(pk=1, interests=["tech"])
        with patch("core.news.requests.get", return_value=response(payload=payload)):
            first = client.get(reverse("core:news_feed"), **FRAGMENT).context["ranked"]
            p.interests = ["sport"]
            p.save()
            cache.clear()
            second = client.get(reverse("core:news_feed"), **FRAGMENT).context["ranked"]
        assert first[0].item.title == "Новый смартфон"
        assert second[0].item.title == "Финал чемпионата по футболу"

    def test_fragment_vs_full_page(self, client, no_key):
        fragment = client.get(reverse("core:news_feed"), **FRAGMENT)
        full = client.get(reverse("core:news_feed"))
        assert "<html" not in fragment.content.decode()
        assert "<html" in full.content.decode()  # без JS — целая страница
        assert "X-Requested-With" in fragment["Vary"]

    def test_no_interests_hint(self, client, no_key):
        html = client.get(reverse("core:news_feed"), **FRAGMENT).content.decode()
        assert "Интересы не выбраны" in html

    def test_nav_has_news_link(self, client):
        assert 'href="/news/"' in client.get(reverse("core:profile")).content.decode()
