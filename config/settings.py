"""
Django settings for the Fuel Route Optimizer project.

All configuration is defined here. Sensitive and environment-specific values
are loaded from the .env file (see .env.example).

The default settings are configured so the project can run immediately with
`runserver` without any additional setup (SQLite + LocMem cache).
"""

from __future__ import annotations

import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Lightweight .env loader (no external dependencies required). Loads values
# from the .env file into os.environ if python-decouple/dotenv is not installed.
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")


def env(key: str, default: str) -> str:
    return os.environ.get(key, default)


def env_bool(key: str, default: bool) -> bool:
    return env(key, str(default)).lower() in {"1", "true", "yes", "on"}


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-insecure-key-change-me-in-prod")
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,0.0.0.0").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party applications
    "rest_framework",
    "corsheaders",
    # Local applications
    "fuelroute",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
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
        "DIRS": [BASE_DIR / "frontend" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ---------------------------------------------------------------------------
# Database — SQLite (zero-configuration, copy-paste-and-run friendly)
# ---------------------------------------------------------------------------
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

# ---------------------------------------------------------------------------
# Cache — in-process LocMem cache. Geocoding and routing responses are cached
# here to avoid repeatedly calling external free APIs.
# ---------------------------------------------------------------------------
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "fuel-route-cache",
        "TIMEOUT": int(env("CACHE_TTL_SECONDS", "86400")),  # 24 hours
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "UserAttributeSimilarityValidator"
        )
    },
    {"NAME": ("django.contrib.auth.password_validation." "MinimumLengthValidator")},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Static files
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "frontend" / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": env("API_THROTTLE_RATE", "60/min")},
    "EXCEPTION_HANDLER": "fuelroute.views.api_exception_handler",
}

# CORS — the frontend is typically served from the same origin, but this is
# kept open for development and standalone clients.
CORS_ALLOW_ALL_ORIGINS = env_bool("CORS_ALLOW_ALL", True)

# ---------------------------------------------------------------------------
# Domain / business configuration (vehicle + external services)
# ---------------------------------------------------------------------------
VEHICLE_RANGE_MILES = float(env("VEHICLE_RANGE_MILES", "500"))
VEHICLE_MPG = float(env("VEHICLE_MPG", "10"))

# OSRM public demo server — free and requires no API key.
# Exactly one routing call is made per request.
# Comma-separated list: first URL is the primary endpoint, the rest are
# fallback endpoints that will be tried in order.
OSRM_BASE_URL = env("OSRM_BASE_URL", "https://router.project-osrm.org")

OSRM_FALLBACK_URLS = [
    u.strip()
    for u in env(
        "OSRM_FALLBACK_URLS", "https://routing.openstreetmap.de/routed-car"
    ).split(",")
    if u.strip()
]

# Number of retry attempts for each routing server before giving up.
OSRM_RETRIES = int(env("OSRM_RETRIES", "2"))

# Nominatim — free geocoding service (used only for origin and destination).
# Requires a descriptive User-Agent.
NOMINATIM_BASE_URL = env("NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org")

NOMINATIM_USER_AGENT = env(
    "NOMINATIM_USER_AGENT", "fuel-route-optimizer/1.0 (assessment)"
)

# The public OSRM demo server is shared and may occasionally be slow.
# A generous timeout helps prevent unnecessary "Read timed out" errors.
HTTP_TIMEOUT_SECONDS = float(env("HTTP_TIMEOUT_SECONDS", "20"))

# Corridor: maximum distance from the route for a station to be considered
# "on the way" (miles).
ROUTE_CORRIDOR_MILES = float(env("ROUTE_CORRIDOR_MILES", "8"))

# Route polyline is downsampled to this many points for faster matching.
MAX_ROUTE_SAMPLES = int(env("MAX_ROUTE_SAMPLES", "1200"))

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {
            "format": "[{levelname}] {asctime} {name}: {message}",
            "style": "{",
        }
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "simple",
        }
    },
    "root": {
        "handlers": ["console"],
        "level": env("LOG_LEVEL", "INFO"),
    },
}
