"""Настройки проекта «Личный календарь и новости»."""
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, True),
    SECRET_KEY=(str, "dev-insecure-secret-key-change-me"),
    ALLOWED_HOSTS=(list, ["127.0.0.1", "localhost", "testserver"]),
    TIME_ZONE=(str, "Europe/Moscow"),
    NEWS_API_KEY=(str, ""),
    NEWS_API_URL=(str, "https://gnews.io/api/v4/top-headlines"),
    NEWS_LANG=(str, "ru"),
    NEWS_TIMEOUT=(float, 5.0),
    NEWS_CACHE_SECONDS=(int, 900),
    NEWS_FORCE_MOCK=(bool, False),
    SQLITE_PATH=(str, ""),
)
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.static_version",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": env("SQLITE_PATH") or BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "ru"
TIME_ZONE = env("TIME_ZONE")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Внешний источник новостей (GNews). Без ключа или при ошибке — демо-новости (is_mock=True).
NEWS_API_KEY = env("NEWS_API_KEY")
NEWS_API_URL = env("NEWS_API_URL")
NEWS_LANG = env("NEWS_LANG")
NEWS_TIMEOUT = env("NEWS_TIMEOUT")            # секунд на один запрос
NEWS_CACHE_SECONDS = env("NEWS_CACHE_SECONDS")  # кеш успешного ответа (15 мин)
NEWS_ERROR_CACHE_SECONDS = 60                 # кеш ошибки, чтобы не ждать таймаут на каждом открытии
NEWS_MAX_ITEMS = 10                           # статей на запрос (максимум бесплатного тарифа GNews)
NEWS_MAX_CATEGORY_REQUESTS = 3                # доп. запросов по категориям интересов
NEWS_FORCE_MOCK = env("NEWS_FORCE_MOCK")      # принудительный демо-режим

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "news",
    }
}
