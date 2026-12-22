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


def customer_sign_in_enabled():
    value = os.environ.get("ABOUTS_CUSTOMER_SIGN_IN_ENABLED", "0")
    if value not in ("0", "1"):
        raise ImproperlyConfigured("ABOUTS_CUSTOMER_SIGN_IN_ENABLED must be 0 or 1")
    return value == "1"


def health_endpoints_enabled():
    value = os.environ.get("ABOUTS_HEALTH_ENDPOINTS_ENABLED", "0")
    if value not in ("0", "1"):
        raise ImproperlyConfigured("ABOUTS_HEALTH_ENDPOINTS_ENABLED must be 0 or 1")
    return value == "1"


def address_availability_enabled():
    value = os.environ.get("ABOUTS_ADDRESS_AVAILABILITY_ENABLED", "0")
    if value not in ("0", "1"):
        raise ImproperlyConfigured("ABOUTS_ADDRESS_AVAILABILITY_ENABLED must be 0 or 1")
    return value == "1"


def guest_support_test_enabled():
    value = os.environ.get("ABOUTS_GUEST_SUPPORT_TEST_ENABLED", "0")
    if value not in ("0", "1"):
        raise ImproperlyConfigured("ABOUTS_GUEST_SUPPORT_TEST_ENABLED must be 0 or 1")
    return value == "1"


def feedback_test_enabled():
    value = os.environ.get("ABOUTS_FEEDBACK_TEST_ENABLED", "0")
    if value not in ("0", "1"):
        raise ImproperlyConfigured("ABOUTS_FEEDBACK_TEST_ENABLED must be 0 or 1")
    return value == "1"


def profile_report_test_enabled():
    value = os.environ.get("ABOUTS_PROFILE_REPORT_TEST_ENABLED", "0")
    if value not in ("0", "1"):
        raise ImproperlyConfigured("ABOUTS_PROFILE_REPORT_TEST_ENABLED must be 0 or 1")
    return value == "1"


SECRET_KEY = required_env("ABOUTS_SECRET_KEY")
DEBUG = os.environ.get("ABOUTS_DEBUG") == "1"
ABOUTS_MAINTENANCE_MODE = maintenance_mode_enabled()
ABOUTS_CUSTOMER_SIGN_IN_ENABLED = customer_sign_in_enabled()
ABOUTS_HEALTH_ENDPOINTS_ENABLED = health_endpoints_enabled()
ABOUTS_ADDRESS_AVAILABILITY_ENABLED = address_availability_enabled()
ABOUTS_GUEST_SUPPORT_TEST_ENABLED = guest_support_test_enabled()
ABOUTS_FEEDBACK_TEST_ENABLED = feedback_test_enabled()
ABOUTS_PROFILE_REPORT_TEST_ENABLED = profile_report_test_enabled()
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
    "django.contrib.sessions",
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
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "config.context_processors.customer_sign_in",
            ]
        },
    }
]
DATABASES = {"default": database_settings()}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
WSGI_APPLICATION = "config.wsgi.application"
