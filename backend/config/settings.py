"""
Django settings for the Exam Portal project.
All secrets and environment-specific values are read from .env via python-decouple.
"""

import sys
from pathlib import Path
from decouple import config, Csv
from datetime import timedelta

BASE_DIR = Path(__file__).resolve().parent.parent

# ─── Security ────────────────────────────────────────────────────────────────
SECRET_KEY = config("SECRET_KEY", default="insecure-placeholder-for-build-only")
DEBUG = config("DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="localhost,127.0.0.1", cast=Csv())

# In production runtime, enforce non-placeholder secret key
if not DEBUG and SECRET_KEY == "insecure-placeholder-for-build-only":
    import sys
    if "collectstatic" not in sys.argv and "check" not in sys.argv:
        raise ValueError("Production SECRET_KEY must be set in the environment.")

# ─── Applications ─────────────────────────────────────────────────────────────
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "django_filters",
    "drf_spectacular",
]

LOCAL_APPS = [
    "accounts",
    "academic",
    "exams",
    "sessions.apps.ExamSessionsConfig",
    "submissions",
    "execution",
    "security",
    "grading",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# ─── Middleware ───────────────────────────────────────────────────────────────
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "config.middleware.ContentSecurityPolicyMiddleware",
]

ROOT_URLCONF = "config.urls"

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

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ─── Database ─────────────────────────────────────────────────────────────────
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config("DB_NAME", default="examportal"),
        "USER": config("DB_USER", default="examportal"),
        "PASSWORD": config("DB_PASSWORD", default="examportal" if DEBUG else ""),
        "HOST": config("DB_HOST", default="localhost"),
        "PORT": config("DB_PORT", default="5432"),
        "OPTIONS": {
            # psycopg3-specific: use server-side binding for better performance
            "prepare_threshold": 0,
        },
        "CONN_MAX_AGE": config("CONN_MAX_AGE", default=60, cast=int),
    }
}

# ─── Cache / Redis ────────────────────────────────────────────────────────────
REDIS_URL = config("REDIS_URL", default="redis://localhost:6379/0")

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    }
}

# ─── Celery ───────────────────────────────────────────────────────────────────
CELERY_BROKER_URL = config("CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = config("CELERY_RESULT_BACKEND", default="redis://localhost:6379/1")
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TIMEZONE = "UTC"
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 60  # hard limit per task (seconds)
CELERY_TASK_SOFT_TIME_LIMIT = 45  # soft limit — allows graceful shutdown
CELERY_TASK_ALWAYS_EAGER = config("CELERY_TASK_ALWAYS_EAGER", default=False, cast=bool)
CELERY_TASK_EAGER_PROPAGATES = config("CELERY_TASK_EAGER_PROPAGATES", default=False, cast=bool)

# Periodic tasks (Celery Beat)
from celery.schedules import crontab  # noqa: E402  (after decouple imports)
CELERY_BEAT_SCHEDULE = {
    # Sweep expired/idle Django preview containers every 60 seconds.
    "cleanup-expired-previews": {
        "task": "execution.tasks.cleanup_expired_previews",
        "schedule": 60.0,  # seconds
        "options": {"queue": "execution"},
    },
    # Sweep expired/orphaned VS Code workspace containers every 120 seconds.
    "cleanup-vscode-containers": {
        "task": "execution.vscode_tasks.cleanup_vscode_containers",
        "schedule": 120.0,  # seconds
        "options": {"queue": "execution"},
    },
}

# Maximum concurrent preview containers across the platform
PREVIEW_MAX_CONCURRENT_CONTAINERS = config("PREVIEW_MAX_CONCURRENT_CONTAINERS", default=30, cast=int)

# ─── Authentication ───────────────────────────────────────────────────────────
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ─── REST Framework ───────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "config.exceptions.custom_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": config("THROTTLE_RATE_ANON", default="60/minute"),
        "user": config("THROTTLE_RATE_USER", default="600/minute"),
        "login": config("THROTTLE_RATE_LOGIN", default="10/minute"),
        "login_ip": config("THROTTLE_RATE_LOGIN_IP", default="30/minute"),
        "password_reset": config("THROTTLE_RATE_PASSWORD_RESET", default="5/minute"),
        "otp_request": config("THROTTLE_RATE_OTP_REQUEST", default="5/minute"),
        "otp_verify": config("THROTTLE_RATE_OTP_VERIFY", default="5/minute"),
        "code_run": config("THROTTLE_RATE_CODE_RUN", default="30/minute"),
        "submission": config("THROTTLE_RATE_SUBMISSION", default="15/minute"),
        "preview_start": config("THROTTLE_RATE_PREVIEW_START", default="10/minute"),
        "heartbeat": config("THROTTLE_RATE_HEARTBEAT", default="120/minute"),
        "autosave": config("THROTTLE_RATE_AUTOSAVE", default="120/minute"),
        "results": config("THROTTLE_RATE_RESULTS", default="60/minute"),
        "device_enrollment": config("THROTTLE_RATE_DEVICE_ENROLLMENT", default="30/minute"),
    },
}

# ─── JWT ──────────────────────────────────────────────────────────────────────
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=config("JWT_ACCESS_TOKEN_LIFETIME_MINUTES", default=60, cast=int)
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(
        days=config("JWT_REFRESH_TOKEN_LIFETIME_DAYS", default=7, cast=int)
    ),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_HEADER_NAME": "HTTP_AUTHORIZATION",
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
    "TOKEN_OBTAIN_SERIALIZER": "accounts.serializers.CustomTokenObtainPairSerializer",
}

# ─── CORS ─────────────────────────────────────────────────────────────────────
CORS_ALLOWED_ORIGINS = config(
    "CORS_ALLOWED_ORIGINS",
    default="http://localhost:3000,http://127.0.0.1:3000,http://localhost:8000,http://127.0.0.1:8000",
    cast=Csv(),
)
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOWED_ORIGIN_REGEXES = [
    r"^http://localhost:[0-9]+$",
    r"^http://127\.0\.0\.1:[0-9]+$",
] if DEBUG else []

# ─── Production Proxy & Security Configuration ──────────────────────────────
# When running behind a reverse proxy that terminates TLS (e.g. Nginx, ALB),
# the proxy forwards the original protocol in X-Forwarded-Proto.
SECURE_PROXY_SSL_HEADER_ENABLED = config("SECURE_PROXY_SSL_HEADER_ENABLED", default=False, cast=bool)
if SECURE_PROXY_SSL_HEADER_ENABLED:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

USE_X_FORWARDED_HOST = config("USE_X_FORWARDED_HOST", default=False, cast=bool)
USE_X_FORWARDED_PORT = config("USE_X_FORWARDED_PORT", default=False, cast=bool)

# SSL Redirect & Secure Cookies (default to True in production)
SECURE_SSL_REDIRECT = config("SECURE_SSL_REDIRECT", default=not DEBUG, cast=bool)
SECURE_REDIRECT_EXEMPT = [r"^healthz"]
SESSION_COOKIE_SECURE = config("SESSION_COOKIE_SECURE", default=not DEBUG, cast=bool)
CSRF_COOKIE_SECURE = config("CSRF_COOKIE_SECURE", default=not DEBUG, cast=bool)
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False

# HTTP Strict Transport Security (HSTS)
ENABLE_HSTS = config("ENABLE_HSTS", default=not DEBUG, cast=bool)
if ENABLE_HSTS:
    SECURE_HSTS_SECONDS = config("SECURE_HSTS_SECONDS", default=31536000, cast=int)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = config("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=True, cast=bool)
    SECURE_HSTS_PRELOAD = config("SECURE_HSTS_PRELOAD", default=False, cast=bool)
else:
    SECURE_HSTS_SECONDS = 0
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False

# Production Security Headers
SECURE_CONTENT_TYPE_NOSNIFF = config("SECURE_CONTENT_TYPE_NOSNIFF", default=True, cast=bool)
SECURE_BROWSER_XSS_FILTER = config("SECURE_BROWSER_XSS_FILTER", default=True, cast=bool)
SECURE_REFERRER_POLICY = config("SECURE_REFERRER_POLICY", default="strict-origin-when-cross-origin")
# SAMEORIGIN required for Django admin and student live preview iframe workspace
X_FRAME_OPTIONS = config("X_FRAME_OPTIONS", default="SAMEORIGIN")
SILENCED_SYSTEM_CHECKS = ["security.W019"]

# Content Security Policy (Route-specific selective enforcement)
ENABLE_CSP = config("ENABLE_CSP", default=True, cast=bool)
CSP_ADMIN_POLICY = config(
    "CSP_ADMIN_POLICY",
    default=(
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "font-src 'self' data:; "
        "frame-ancestors 'self'; "
        "object-src 'none'; "
        "base-uri 'self';"
    ),
)
CSP_API_POLICY = config("CSP_API_POLICY", default="default-src 'none'; frame-ancestors 'none';")
CSP_PREVIEW_PROXY_POLICY = config("CSP_PREVIEW_PROXY_POLICY", default="frame-ancestors 'self';")

# Trusted Origins for CSRF
CSRF_TRUSTED_ORIGINS = config(
    "CSRF_TRUSTED_ORIGINS",
    default="",
    cast=lambda v: [origin.strip() for origin in v.split(",") if origin.strip()],
)

# Enforce strict origin sanitization in production (wildcards impossible)
if not DEBUG:
    CORS_ALLOW_ALL_ORIGINS = False
    CORS_ALLOWED_ORIGIN_REGEXES = []
    CORS_ALLOWED_ORIGINS = [o for o in CORS_ALLOWED_ORIGINS if o and o != "*"]
    CSRF_TRUSTED_ORIGINS = [o for o in CSRF_TRUSTED_ORIGINS if o and o != "*"]

# ─── Request Body & Payload Limits ──────────────────────────────────────────
DATA_UPLOAD_MAX_MEMORY_SIZE = config("DATA_UPLOAD_MAX_MEMORY_SIZE", default=10485760, cast=int)  # 10 MB
FILE_UPLOAD_MAX_MEMORY_SIZE = config("FILE_UPLOAD_MAX_MEMORY_SIZE", default=10485760, cast=int)  # 10 MB
DATA_UPLOAD_MAX_NUMBER_FIELDS = config("DATA_UPLOAD_MAX_NUMBER_FIELDS", default=2000, cast=int)


# ─── API Docs ─────────────────────────────────────────────────────────────────
SPECTACULAR_SETTINGS = {
    "TITLE": "Exam Portal API",
    "DESCRIPTION": "Production coding examination platform API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

# ─── Internationalization ─────────────────────────────────────────────────────
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# ─── Static files ─────────────────────────────────────────────────────────────
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
if DEBUG or "test" in sys.argv:
    STATICFILES_STORAGE = "whitenoise.storage.CompressedStaticFilesStorage"
else:
    STATICFILES_STORAGE = config("STATICFILES_STORAGE", default="whitenoise.storage.CompressedManifestStaticFilesStorage")

# ─── Default primary key ──────────────────────────────────────────────────────
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ─── Environment & Code execution ─────────────────────────────────────────────
ENVIRONMENT = config("ENVIRONMENT", default="development")
EXECUTION_BACKEND = config("EXECUTION_BACKEND", default="subprocess" if DEBUG else "docker")
EXECUTION_TIMEOUT_SECONDS = config("EXECUTION_TIMEOUT_SECONDS", default=10, cast=int)
EXECUTION_MEMORY_LIMIT_MB = config("EXECUTION_MEMORY_LIMIT_MB", default=256, cast=int)
EXECUTION_OUTPUT_LIMIT_BYTES = config("EXECUTION_OUTPUT_LIMIT_BYTES", default=1048576, cast=int)
JUDGE_MAX_CONCURRENCY = config("JUDGE_MAX_CONCURRENCY", default=4, cast=int)

# ─── Django Preview Container Settings ────────────────────────────────────────
PREVIEW_DOCKER_IMAGE = config("PREVIEW_DOCKER_IMAGE", default="examportal-django:5.0")
# Max CPU share per preview container (Docker --cpus fraction)
PREVIEW_CPU_QUOTA = config("PREVIEW_CPU_QUOTA", default="0.5")
# RAM limit per preview container in MB
PREVIEW_MEMORY_MB = config("PREVIEW_MEMORY_MB", default=384, cast=int)
# Max PIDs per preview container
PREVIEW_PIDS_LIMIT = config("PREVIEW_PIDS_LIMIT", default=64, cast=int)
# Seconds to wait for dev-server health before declaring FAILED
PREVIEW_STARTUP_TIMEOUT_SECONDS = config("PREVIEW_STARTUP_TIMEOUT_SECONDS", default=60, cast=int)
# Seconds of heartbeat silence before cleanup task stops the container
PREVIEW_HEARTBEAT_TIMEOUT_SECONDS = config("PREVIEW_HEARTBEAT_TIMEOUT_SECONDS", default=120, cast=int)
# Absolute maximum wall-clock lifetime of a preview session (seconds)
PREVIEW_MAX_LIFETIME_SECONDS = config("PREVIEW_MAX_LIFETIME_SECONDS", default=3600, cast=int)


# ─── Logging ──────────────────────────────────────────────────────────────────
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "[{levelname}] {asctime} {name} {process:d} {thread:d} {message}",
            "style": "{",
        },
        "simple": {
            "format": "[{levelname}] {name}: {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
    "loggers": {
        "django": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "accounts": {"handlers": ["console"], "level": "DEBUG" if DEBUG else "INFO", "propagate": False},
        "exams": {"handlers": ["console"], "level": "DEBUG", "propagate": False},
        "sessions": {"handlers": ["console"], "level": "DEBUG", "propagate": False},
        "submissions": {"handlers": ["console"], "level": "DEBUG", "propagate": False},
        "execution": {"handlers": ["console"], "level": "DEBUG", "propagate": False},
        "security": {"handlers": ["console"], "level": "DEBUG", "propagate": False},
    },
}

# ─── University Enrollment ID Configuration ────────────────────────────────────
# Standard verified structure: 10-digit string
# XXX (3 digits: year_code) | YYY (3 digits: Program.code) | ZZZZ (4 digits: student serial)
ENROLLMENT_ID_CONFIG = {
    "TOTAL_LENGTH": 10,
    "YEAR_CODE_SLICE": (0, 3),
    "PROGRAM_CODE_SLICE": (3, 6),
    "STUDENT_SERIAL_SLICE": (6, 10),
    "YEAR_CODE_MAP": {
        "250": 2025,
        "260": 2026,
        "270": 2027,
    },
}

# ─── macOS Native Lockdown Cryptographic Attestation ───────────────────────────
# Whitelist of approved ECDSA P-256 public keys (uncompressed hex: 04 || X || Y)
LOCKDOWN_APPROVED_PUBLIC_KEYS = [
    "04591910a186b58780ac91848c57cb2c5d225a0ea2dfaf7b406ff1de76c271ac23f5b93769d6de96a3d00c5265b1fff476db2aa50d8fb5a60bf4f6523f0179a777",
]

# ─── Exam Client Distribution & Version Verification (P5) ─────────────────────
MIN_EXAM_CLIENT_VERSION = config("MIN_EXAM_CLIENT_VERSION", default="1.0.0")
_default_client_rel = BASE_DIR / "client_releases"
if not _default_client_rel.exists() and (BASE_DIR.parent / "exam-client" / "release").exists():
    _default_client_rel = BASE_DIR.parent / "exam-client" / "release"
CLIENT_RELEASE_DIR = config(
    "CLIENT_RELEASE_DIR",
    default=str(_default_client_rel),
)

# ─── Email Infrastructure (Phase P6) ──────────────────────────────────────────
# Default to console email backend for local development unless explicitly overridden.
# In automated tests, Django's TestCase automatically overrides EMAIL_BACKEND to locmem.
EMAIL_BACKEND = config(
    "EMAIL_BACKEND",
    default="django.core.mail.backends.console.EmailBackend",
)
EMAIL_HOST = config("EMAIL_HOST", default="localhost")
EMAIL_PORT = config("EMAIL_PORT", default=587, cast=int)
EMAIL_HOST_USER = config("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = config("EMAIL_USE_TLS", default=True, cast=bool)
EMAIL_USE_SSL = config("EMAIL_USE_SSL", default=False, cast=bool)
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default="noreply@university.edu")
EMAIL_TIMEOUT = config("EMAIL_TIMEOUT", default=10, cast=int)
INSTITUTION_NAME = config("INSTITUTION_NAME", default="DHRONA Exam Portal")
FRONTEND_URL = config("FRONTEND_URL", default="http://localhost:3000")



