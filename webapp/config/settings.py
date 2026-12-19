import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def required_env(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise ImproperlyConfigured(f"{name} must be set")
    return value


def database_settings():
    engine = os.environ.get("ABOUTS_DB_ENGINE", "sqlite")
    if engine == "sqlite":
        return {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "local.sqlite3",
        }
    if engine == "postgresql":
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": required_env("ABOUTS_DB_NAME"),
            "USER": required_env("ABOUTS_DB_USER"),
            "PASSWORD": required_env("ABOUTS_DB_PASSWORD"),
            "HOST": required_env("ABOUTS_DB_HOST"),
            "PORT": os.environ.get("ABOUTS_DB_PORT", "5432"),
        }
    raise ImproperlyConfigured("ABOUTS_DB_ENGINE must be sqlite or postgresql")


def maintenance_mode_enabled():
    value = os.environ.get("ABOUTS_MAINTENANCE_MODE", "0")
    if value not in ("0", "1"):
        raise ImproperlyConfigured("ABOUTS_MAINTENANCE_MODE must be 0 or 1")
    return value == "1"


SECRET_KEY = required_env("ABOUTS_SECRET_KEY")
DEBUG = os.environ.get("ABOUTS_DEBUG") == "1"
ABOUTS_MAINTENANCE_MODE = maintenance_mode_enabled()
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get(
        "ABOUTS_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]"
    ).split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "identity",
    "core",
]
AUTH_USER_MODEL = "identity.User"
ABOUTS_MFA_ENCRYPTION_KEY = os.environ.get("ABOUTS_MFA_ENCRYPTION_KEY")
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "core.middleware.MaintenanceModeMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
    }
]
DATABASES = {"default": database_settings()}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
WSGI_APPLICATION = "config.wsgi.application"
