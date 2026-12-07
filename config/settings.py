import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def env_flag(name: str) -> bool:
    return env(name, "false").strip().lower() == "true"


SECRET_KEY = env("DJANGO_SECRET_KEY", "") or secrets.token_urlsafe(50)
DEBUG = env_flag("DJANGO_DEBUG")
ALLOWED_HOSTS = [
    host.strip() for host in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
]
if env_flag("DJANGO_BEHIND_TLS_PROXY"):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "rest_framework",
    "places",
    "stations",
    "trips",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
SILENCED_SYSTEM_CHECKS = ["security.W003"]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": env("DATABASE_PATH", str(BASE_DIR / "db.sqlite3")),
    }
}

CACHE_DIR = Path(env("CACHE_DIR", str(BASE_DIR / ".cache")))
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": str(CACHE_DIR / "default"),
        "OPTIONS": {"MAX_ENTRIES": 10_000},
    },
    "external": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": str(CACHE_DIR / "external"),
        "TIMEOUT": int(env("EXTERNAL_CACHE_SECONDS", str(7 * 24 * 3600))),
        "OPTIONS": {"MAX_ENTRIES": int(env("EXTERNAL_CACHE_MAX_ENTRIES", "20000"))},
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "core": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_TZ = True
STATIC_URL = "static/"

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    "EXCEPTION_HANDLER": "core.exception_handlers.api_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": env("API_RATE_LIMIT", "60/minute")},
    "NUM_PROXIES": int(env("TRUSTED_PROXY_COUNT", "0")),
}

VEHICLE_RANGE_MILES = float(env("VEHICLE_RANGE_MILES", "500"))
VEHICLE_MILES_PER_GALLON = float(env("VEHICLE_MILES_PER_GALLON", "10"))
FUEL_CORRIDOR_MILES = float(env("FUEL_CORRIDOR_MILES", "10"))
FUEL_STOP_OVERHEAD_DOLLARS = float(env("FUEL_STOP_OVERHEAD_DOLLARS", "25"))
ROUTE_SAMPLE_MILES = float(env("ROUTE_SAMPLE_MILES", "1"))

OSRM_BASE_URL = env("OSRM_BASE_URL", "https://router.project-osrm.org")
NOMINATIM_BASE_URL = env("NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org")
HTTP_CONNECT_TIMEOUT_SECONDS = float(env("HTTP_CONNECT_TIMEOUT_SECONDS", "3.05"))
HTTP_READ_TIMEOUT_SECONDS = float(env("HTTP_READ_TIMEOUT_SECONDS", "15"))
UPSTREAM_MIN_INTERVAL_SECONDS = float(env("UPSTREAM_MIN_INTERVAL_SECONDS", "1"))
UPSTREAM_QUEUE_SECONDS = float(env("UPSTREAM_QUEUE_SECONDS", "1.5"))
HTTP_USER_AGENT = env(
    "HTTP_USER_AGENT", "fuel-route-api/1.0 (+https://github.com/kunalgoesbyken/fuel-route-api)"
)

PLACES_FILE = BASE_DIR / "data" / "us_places.csv.gz"
FUEL_PRICES_FILE = BASE_DIR / "data" / "fuel-prices.csv"
