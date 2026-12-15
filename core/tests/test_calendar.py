from datetime import date
from unittest.mock import patch

import pytest
from django.urls import reverse

from core.models import Habit, HabitLog

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 15)  # вторник
YESTERDAY = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def fixed_today():
    with patch("django.utils.timezone.localdate", return_value=TODAY):
        yield


@pytest.fixture
def habit():
    return Habit.objects.create(title="Зарядка", color="#22a06b")


def cal(client, day=None):
    url = reverse("core:calendar")
    if day:
        url += f"?date={day.isoformat()}"
    return client.get(url)


def toggle(client, habit, day):
    return client.post(reverse("core:habit_toggle", args=[habit.pk]), {"date": day.isoformat()})


# --- страница ---

def test_calendar_defaults_to_today(client):
    resp = cal(client)
    assert resp.status_code == 200
    assert resp.context["selected"] == TODAY
    assert "Привычек пока нет" in resp.content.decode()


def test_calendar_selected_day_from_query(client):
    assert cal(client, date(2026, 3, 8)).context["selected"] == date(2026, 3, 8)


def test_invalid_date_param_falls_back_to_today(client):
    resp = client.get(reverse("core:calendar") + "?date=2026-02-31", follow=True)
    assert resp.context["selected"] == TODAY
    assert "Некорректная дата" in resp.content.decode()


def test_month_navigation_links(client):
    ctx = cal(client, date(2026, 1, 31)).context
    assert ctx["prev_month_url"].endswith("?date=2025-12-31")
    assert ctx["next_month_url"].endswith("?date=2026-02-28")


# --- создание ---

def test_create_habit_persists(client):
    resp = client.post(reverse("core:habit_create"), {
        "title": "  Чтение ", "color": "#4F7CFF", "schedule": ["0", "2", "4"], "date": "2026-12-10",
    })
    assert resp.status_code == 302
    assert resp.url.endswith("?date=2026-12-10")  # остаёмся на выбранном дне
    h = Habit.objects.get()
    assert (h.title, h.color, h.schedule) == ("Чтение", "#4f7cff", [0, 2, 4])
    # «после перезагрузки» — новый запрос видит привычку
    assert "Чтение" in cal(client).content.decode()


@pytest.mark.parametrize(
    "data, error",
    [
        ({"title": "", "color": "#4f7cff"}, "Введите название"),
        ({"title": "   ", "color": "#4f7cff"}, "Введите название"),
        ({"title": "Йога", "color": "red"}, "#RRGGBB"),
        ({"title": "Йога", "color": "#4f7cff", "schedule": ["9"]}, "Выберите корректный вариант"),
    ],
)
def test_create_habit_invalid(client, data, error):
    resp = client.post(reverse("core:habit_create"), data)
    assert resp.status_code == 400
    assert error in resp.content.decode()
    assert not Habit.objects.exists()


def test_duplicate_title_case_insensitive_cyrillic(client, habit):
    resp = client.post(reverse("core:habit_create"), {"title": "зАРЯДКА", "color": "#4f7cff"})
    assert resp.status_code == 400
    assert "уже есть" in resp.content.decode()


def test_duplicate_of_archived_title_allowed(client, habit):
    habit.archived = True
    habit.save()
    resp = client.post(reverse("core:habit_create"), {"title": "Зарядка", "color": "#4f7cff"})
    assert resp.status_code == 302


# --- отметки по дням ---

def test_toggle_marks_selected_day_only(client, habit):
    resp = toggle(client, habit, YESTERDAY)
    assert resp.url.endswith("?date=2026-12-14")
    assert list(HabitLog.objects.values_list("date", flat=True)) == [YESTERDAY]

    rows_yesterday = cal(client, YESTERDAY).context["habit_rows"]
    rows_today = cal(client, TODAY).context["habit_rows"]
    assert rows_yesterday[0]["done"] is True
    assert rows_today[0]["done"] is False


def test_second_toggle_removes_mark(client, habit):
    toggle(client, habit, TODAY)
    toggle(client, habit, TODAY)
    assert not HabitLog.objects.exists()


def test_cannot_mark_future_day(client, habit):
    resp = client.post(
        reverse("core:habit_toggle", args=[habit.pk]), {"date": "2026-12-16"}, follow=True
    )
    assert not HabitLog.objects.exists()
    assert "будущий день" in resp.content.decode()


def test_toggle_without_valid_date(client, habit):
    toggle_url = reverse("core:habit_toggle", args=[habit.pk])
    client.post(toggle_url, {"date": "garbage"})
    assert not HabitLog.objects.exists()


def test_toggle_requires_post(client, habit):
    assert client.get(reverse("core:habit_toggle", args=[habit.pk])).status_code == 405


def test_streak_and_month_counts(client, habit):
    for d in (date(2026, 12, 13), YESTERDAY, TODAY):
        toggle(client, habit, d)
    ctx = cal(client).context
    row = ctx["habit_rows"][0]
    assert row["streak"] == 3
    assert row["total"] == 3
    assert sum(h["done"] for h in row["history"]) == 3
    counts = {c["date"]: c["count"] for w in ctx["weeks"] for c in w}
    assert counts[TODAY] == 1 and counts[date(2026, 12, 12)] == 0
    assert (ctx["done_count"], ctx["scheduled_count"]) == (1, 1)


def test_unscheduled_habit_shown_after_scheduled(client):
    Habit.objects.create(title="По понедельникам", schedule=[0])
    Habit.objects.create(title="Ежедневно")
    rows = cal(client).context["habit_rows"]  # вторник
    assert [r["habit"].title for r in rows] == ["Ежедневно", "По понедельникам"]
    assert rows[1]["scheduled"] is False


# --- архив ---

def test_archive_and_restore(client, habit):
    toggle(client, habit, TODAY)
    client.post(reverse("core:habit_archive", args=[habit.pk]), {"date": TODAY.isoformat()})
    habit.refresh_from_db()
    assert habit.archived
    ctx = cal(client).context
    assert ctx["habit_rows"] == []
    assert ctx["archived"] == [habit]

    # отметить архивную нельзя, история при этом не теряется
    toggle(client, habit, YESTERDAY)
    assert HabitLog.objects.count() == 1

    client.post(reverse("core:habit_archive", args=[habit.pk]))
    habit.refresh_from_db()
    assert not habit.archived
    assert cal(client).context["habit_rows"][0]["done"] is True


# --- видимость кнопки отметки ---

def test_check_button_always_has_visible_mark(client, habit):
    html = cal(client).content.decode()
    assert 'class="check"' in html
    assert 'aria-pressed="false"' in html
    assert 'class="check__mark"' in html  # галочка есть и в неотмеченном состоянии
    toggle(client, habit, TODAY)
    assert 'aria-pressed="true"' in cal(client).content.decode()


def test_habit_style_has_contrast_color(client):
    Habit.objects.create(title="Светлая", color="#4df3ff")
    html = cal(client).content.decode()
    assert "--habit: #4df3ff; --habit-contrast: #1d2433" in html


@pytest.mark.parametrize(
    "color, expected",
    [
        ("#4df3ff", "#1d2433"),  # светло-голубой → тёмная галочка
        ("#ffffff", "#1d2433"),
        ("#f5a524", "#1d2433"),  # жёлто-оранжевый
        ("#000000", "#ffffff"),
        ("#4f7cff", "#1d2433"),  # контраст с тёмным 5.7:1, с белым 3.7:1
        ("#3a63d8", "#ffffff"),
        ("#8e4ec6", "#ffffff"),
        ("broken", "#ffffff"),
    ],
)
def test_contrast_color(color, expected):
    assert Habit(title="x", color=color).contrast_color == expected


def test_css_link_has_version_for_cache_busting(client):
    html = cal(client).content.decode()
    assert "/static/core/css/style.css?v=" in html
    assert "style.css?v=0" not in html
