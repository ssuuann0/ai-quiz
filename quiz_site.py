"""Настройки Django для локального запуска сайта."""

import json
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEBUG = os.environ.get("QUIZ_DEBUG", "1") == "1"
CONFIG = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "AIQuiz" / "postgres.json"
local = json.loads(CONFIG.read_text(encoding="utf8")) if CONFIG.exists() else {}
SECRET_KEY = (
    os.environ.get("DJANGO_SECRET_KEY")
    or local.get("SECRET_KEY")
    or (secrets.token_urlsafe(56) if DEBUG else "")
)
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("PGDATABASE", "ai_quiz"),
        "USER": os.environ.get("PGUSER", local.get("USER", "ai_quiz_app")),
        "PASSWORD": os.environ.get("PGPASSWORD", local.get("PASSWORD", "")),
        "HOST": os.environ.get("PGHOST", "127.0.0.1"),
        "PORT": os.environ.get("PGPORT", "5432"),
        "OPTIONS": {"connect_timeout": 5},
    }
}
INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "attempts",
]
LANGUAGE_CODE = "ru"
TIME_ZONE = "Europe/Moscow"
USE_TZ = True
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "history"
LOGOUT_REDIRECT_URL = "home"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation." + name}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
ROOT_URLCONF = "quiz_urls"
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_NAME = "aiquiz_session"
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "quiz": {
            "()": "quiz.logging_utils.QuizFormatter",
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
            "datefmt": "%H:%M:%S",
        },
    },
    "handlers": {
        "quiz_console": {"class": "logging.StreamHandler", "formatter": "quiz"},
    },
    "loggers": {
        name: {"handlers": ["quiz_console"], "level": "INFO", "propagate": False}
        for name in ("quiz", "quiz_views")
    },
}

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates", BASE_DIR],
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
            ]
        },
    }
]
