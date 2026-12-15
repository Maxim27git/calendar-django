from datetime import date
from unittest.mock import patch

import pytest
from django.urls import reverse

from core.models import Profile

pytestmark = pytest.mark.django_db

FIXED_TODAY = date(2026, 12, 15)


@pytest.fixture(autouse=True)
def fixed_today():
    with patch("core.utils.timezone.localdate", return_value=FIXED_TODAY):
        yield


def post_profile(client, **data):
    payload = {"name": "Анна", "birth_date": "1995-01-10", "interests": ["tech", "science"]}
    payload.update(data)
    return client.post(reverse("core:profile"), payload)


def test_empty_profile_page(client):
    resp = client.get(reverse("core:profile"))
    assert resp.status_code == 200
    assert "Профиль пока не заполнен" in resp.content.decode()


def test_save_profile_and_show_age_zodiac(client):
    resp = post_profile(client)
    assert resp.status_code == 302

    p = Profile.get_solo()
    assert p.name == "Анна"
    assert p.birth_date == date(1995, 1, 10)
    assert p.interests == ["tech", "science"]

    html = client.get(reverse("core:profile")).content.decode()
    assert "31" in html  # возраст на 15.12.2026
    assert "Козерог" in html
    assert "Технологии" in html


def test_profile_persists_single_row(client):
    post_profile(client)
    post_profile(client, name="Борис", interests=["sport"])
    assert Profile.objects.count() == 1
    assert Profile.get_solo().interests == ["sport"]


def test_dotted_date_format_accepted(client):
    post_profile(client, birth_date="29.02.2000")
    assert Profile.get_solo().birth_date == date(2000, 2, 29)


@pytest.mark.parametrize(
    "bad_date, message",
    [
        ("2023-02-29", "Такой даты не существует"),
        ("2001-02-31", "Такой даты не существует"),
        ("abc", "Такой даты не существует"),
        ("2026-12-16", "не может быть в будущем"),
        ("1900-01-01", "не может превышать 120"),
        ("", "Укажите дату рождения"),
    ],
)
def test_invalid_birth_date(client, bad_date, message):
    resp = post_profile(client, birth_date=bad_date)
    assert resp.status_code == 200
    assert message in resp.content.decode()
    assert Profile.get_solo().birth_date is None


def test_unknown_interest_rejected(client):
    resp = post_profile(client, interests=["hacking"])
    assert resp.status_code == 200
    assert Profile.get_solo().interests == []
