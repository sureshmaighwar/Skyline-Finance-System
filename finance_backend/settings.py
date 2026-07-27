"""Django settings for Skyline Finance System."""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv
from corsheaders.defaults import default_headers

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-change-in-production")
DEBUG = os.environ.get("DJANGO_DEBUG", "true").lower() in ("1", "true", "yes")

ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "finance_backend.ip_block_middleware.IpBlockMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.model_history.ModelHistoryMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "finance_backend.security_headers_middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "finance_backend.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "finance_backend.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "skyline_new_system"),
        "USER": os.environ.get("POSTGRES_USER", "postgres"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST": os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        "OPTIONS": {"options": "-c search_path=public"},
    }
}

CACHES = {
    "default": (
        {
            "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
            "LOCATION": str(BASE_DIR / "var" / "django_cache"),
        }
        if os.environ.get("CACHE_BACKEND", "database").lower() == "file"
        else {
            "BACKEND": "django.core.cache.backends.db.DatabaseCache",
            "LOCATION": "django_cache",
        }
    )
}
(BASE_DIR / "var" / "django_cache").mkdir(parents=True, exist_ok=True)

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    {"NAME": "core.password_validators.ComplexityValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
FRONTEND_BUILD_DIR = BASE_DIR / "frontend" / "build"
STATICFILES_DIRS = [FRONTEND_BUILD_DIR] if FRONTEND_BUILD_DIR.exists() else []

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
]

AUTH_USER_MODEL = "core.User"
AUTHENTICATION_BACKENDS = ["core.auth_backends.CustomUserBackend"]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "core.jwt_cookie_auth.JWTCookieAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "EXCEPTION_HANDLER": "core.exceptions.custom_exception_handler",
    "URL_FORMAT_OVERRIDE": None,
    "DEFAULT_THROTTLE_CLASSES": ("rest_framework.throttling.UserRateThrottle",),
    "DEFAULT_THROTTLE_RATES": {
        "user": "120/minute",
        "anon": "10/minute",
        "auth_refresh": "30/minute",
        "financial_writes": "30/minute",
        "exports": "5/minute",
        "search": "60/minute",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=int(os.environ.get("JWT_ACCESS_MINUTES", "15"))),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=int(os.environ.get("JWT_REFRESH_DAYS", "7"))),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

JWT_ACCESS_COOKIE_NAME = os.environ.get("JWT_ACCESS_COOKIE_NAME", "skyline_access")
JWT_REFRESH_COOKIE_NAME = os.environ.get("JWT_REFRESH_COOKIE_NAME", "skyline_refresh")
JWT_COOKIE_PATH = "/"
JWT_COOKIE_SAMESITE = os.environ.get("JWT_COOKIE_SAMESITE", "Lax" if DEBUG else "Strict")

EXPOSE_JWT_IN_LOGIN_JSON = os.environ.get("EXPOSE_JWT_IN_LOGIN_JSON", "false").lower() in ("1", "true", "yes")

CORS_ALLOWED_ORIGINS = [
    o.strip()
    for o in os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
    if o.strip()
]
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = (*default_headers, "idempotency-key")
CORS_EXPOSE_HEADERS = ["Content-Disposition"]

CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "CSRF_TRUSTED_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:8000,http://127.0.0.1:8000",
    ).split(",")
    if o.strip()
]

CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SAMESITE = "Lax" if DEBUG else "Strict"

SESSION_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_SAMESITE = "Lax" if DEBUG else "Strict"
SESSION_COOKIE_HTTPONLY = True

if not DEBUG:
    SECURE_SSL_REDIRECT = os.environ.get("SECURE_SSL_REDIRECT", "true").lower() in ("1", "true", "yes")
    SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = False
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_BROWSER_XSS_FILTER = True
    X_FRAME_OPTIONS = "DENY"
else:
    SECURE_SSL_REDIRECT = False
    SECURE_HSTS_SECONDS = 0

DATA_UPLOAD_MAX_MEMORY_SIZE = min(int(os.environ.get("DATA_UPLOAD_MAX_MEMORY_SIZE", str(20 * 1024 * 1024))), 20 * 1024 * 1024)
FILE_UPLOAD_MAX_MEMORY_SIZE = DATA_UPLOAD_MAX_MEMORY_SIZE

IP_BLOCK_FAIL_THRESHOLD = int(os.environ.get("IP_BLOCK_FAIL_THRESHOLD", "20"))
IP_BLOCK_FAIL_WINDOW_SECONDS = int(os.environ.get("IP_BLOCK_FAIL_WINDOW_SECONDS", "900"))
IP_BLOCK_AUTO_DURATION_HOURS = int(os.environ.get("IP_BLOCK_AUTO_DURATION_HOURS", "24"))
APP_VERSION = os.environ.get("APP_VERSION", "2.0")
FINANCE_COMPANY_NAME = os.getenv("FINANCE_COMPANY_NAME", "SkyLine Tours")
FINANCE_COMPANY_ADDRESS_LINE1 = os.getenv(
    "FINANCE_COMPANY_ADDRESS_LINE1",
    "انقرة شارع الفرسان عمارات 5 تورز لاين سكاي شركة",
)
FINANCE_COMPANY_ADDRESS_LINE2 = os.getenv("FINANCE_COMPANY_ADDRESS_LINE2", "cairo, Cairo 02002 EGY")
FINANCE_REPORT_BASIS = os.getenv("FINANCE_REPORT_BASIS", "Accrual")
FINANCE_REPORT_TIMEZONE = os.getenv("FINANCE_REPORT_TIMEZONE", "Africa/Cairo")

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "var" / "media"
MEDIA_ROOT.mkdir(parents=True, exist_ok=True)

REPORT_COLUMN_PREFS_DIR = BASE_DIR / "var" / "report_column_prefs"
REPORT_COLUMN_PREFS_DIR.mkdir(parents=True, exist_ok=True)

# QuickBooks GL CSV dir for project transaction index/backfill (override via .env on X:\ etc.).
PROJECT_GL_CSV_DIR = os.environ.get("PROJECT_GL_CSV_DIR", r"X:\QB-Data")
PROJECT_GL_CACHE_DIR = BASE_DIR / "data" / "project_gl_cache"

# GL all-accounts importer stop/go + lock policy defaults.
GL_IMPORT_LOCK_DATE = os.environ.get("GL_IMPORT_LOCK_DATE", "")
GL_IMPORT_COUNT_MISMATCH_HALT_PCT = float(os.environ.get("GL_IMPORT_COUNT_MISMATCH_HALT_PCT", "1.0"))
GL_IMPORT_MAX_QUARANTINE_PCT = float(os.environ.get("GL_IMPORT_MAX_QUARANTINE_PCT", "50.0"))
GL_IMPORT_AMOUNT_TOLERANCE = os.environ.get("GL_IMPORT_AMOUNT_TOLERANCE", "0.01")
GL_IMPORT_FATAL_ALWAYS_HALT = (
    "DUPLICATE_RAW_FINGERPRINT",
    "DB_ERROR",
    "COA_GUARD",
)

DEFAULT_ORGANIZATION_ID = int(os.environ.get("DEFAULT_ORGANIZATION_ID", "1"))
GL_IMPORT_LOCK_DATE = os.environ.get("GL_IMPORT_LOCK_DATE", "2026-01-01")
GL_IMPORT_COUNT_MISMATCH_HALT_PCT = float(os.environ.get("GL_IMPORT_COUNT_MISMATCH_HALT_PCT", "1.0"))
GL_IMPORT_MAX_QUARANTINE_PCT = float(os.environ.get("GL_IMPORT_MAX_QUARANTINE_PCT", "50.0"))
GL_IMPORT_AMOUNT_TOLERANCE = os.environ.get("GL_IMPORT_AMOUNT_TOLERANCE", "0.01")
GL_IMPORT_FATAL_ALWAYS_HALT = tuple(
    item.strip()
    for item in os.environ.get(
        "GL_IMPORT_FATAL_ALWAYS_HALT",
        "duplicate_raw_fingerprint,db_error,coa_guard,parser_fatal",
    ).split(",")
    if item.strip()
)
