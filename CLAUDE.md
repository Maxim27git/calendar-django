# CLAUDE.md

Личный кабинет «Мой день»: профиль, календарь привычек, новости с адаптацией, развлечения (гороскоп, Таро, кубик). ТЗ — `TASK.md`.

## Стек
Python 3.12 (venv `.venv`), Django 5.2, SQLite, шаблоны Django + один CSS (`core/static/core/css/style.css`). Vanilla JS — только где нужно (переворот карты, фидбек через fetch). Без сборщиков и Tailwind.

## Команды
- Тесты: `.venv/Scripts/python -m pytest -q`
- Сервер: `.venv/Scripts/python manage.py runserver`
- Миграции: `.venv/Scripts/python manage.py makemigrations core && .venv/Scripts/python manage.py migrate`

## Устройство
- Проект `config/`, единственное приложение `core/`.
- Однопользовательский режим без авторизации: `Profile.get_solo()` (pk=1).
- Чистая логика — в `core/utils.py`, функции принимают `today=` для тестов.
- Справочник тем — `core/constants.py` (`TOPICS`), ключи общие для профиля, новостей и адаптации.
- Новости — `core/news.py` (`get_news`, `rank_news`); в тестах мокать `core.news.requests.get`, кеш чистить `cache.clear()`.
- Секреты — только в `.env` (django-environ), образец — `.env.example`.

## Правила
- Маленькие коммиты; после каждого этапа — тесты и отчёт; к следующему этапу — только после «ок» пользователя.
- Вести `AI_HISTORY.md` по ходу работы.
- Гороскоп, установка, Таро, кубик — с бейджем «Развлекательный контент, не прогноз».
- Демо-новости помечаются `is_mock=True` и плашкой «демо-режим, источник недоступен».
- Bash в этом окружении портит обратные слэши даже в heredoc — код с регулярками и `\b` писать через Write, а не через heredoc.
