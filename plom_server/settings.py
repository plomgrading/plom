# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2022-2024 Edith Coates
# Copyright (C) 2022-2023 Brennen Chiu
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2023 Divy Patel
# Copyright (C) 2024 Andrew Rechnitzer
# Copyright (C) 2024, 2026 Aidan Murphy
# Copyright (C) 2024 Aden Chan
# Copyright (C) 2025 Philip D. Loewen
# Copyright (C) 2026 Deep Shah

"""Django settings for Plom project."""

import os
import warnings
from pathlib import Path

from .plom_logging import get_logging_config_dict

# Paths inside the source code can use BASE_DIR / 'subdir'
# but we should assume this is READ-ONLY
BASE_DIR = Path(__file__).resolve().parent


# SECURITY WARNING: don't run with debug turned on in production!
# Some basic type-checking - PLOM_DEBUG must either be the string "0" or "1"
# Any values like "True", "False", "false", etc will be treated as truthy strings, i.e. "1"
# If it isn't set - i.e. None, default to keeping debug mode on
debug_setting = os.environ.get("PLOM_DEBUG")
if debug_setting is None:
    DEBUG = True
elif debug_setting.isdigit() and int(debug_setting) == 0:
    DEBUG = False
else:
    DEBUG = True


# Since BASE_DIR refers to the source code, you can define a single
# directory where all the state will go.  The default is the current
# working directory.  In many cases, other variables can override this
# choice (e.g., PLOM_MEDIA_ROOT) but this allows single place for all
# non-database "state"
__ = os.environ.get("PLOM_BASE_DIR")
if not __:
    if not DEBUG:
        warnings.warn("PLOM_BASE_DIR is unset, using CWD for state", RuntimeWarning)
    PLOM_BASE_DIR = Path(".")
else:
    PLOM_BASE_DIR = Path(__)


# Generally Plom takes it paper size from the source PDFs but it also needs to create
# pages, for example, during reassembly.  In such cases, Plom defaults to "letter" but
# you can override by defining the OS env var PAPERSIZE, for example to "letter", "A4",
# "legal", etc.  There is some large set of possible values, but b/c they must be supported
# by *all* of PyMuPDF, LaTeX and CSS's `@page` directive, it might be best to stick to
# somewhat common paper sizes.
_ = os.environ.get("PAPERSIZE")
if not _:
    PAPERSIZE = "letter"
else:
    PAPERSIZE = _


# Size of QR codes in paper corners (incl. white borders).  Default is 45 points, about 16mm
__ = os.environ.get("PLOM_QR_CODE_SIZE")
if not __:
    PLOM_QR_CODE_SIZE = 45
else:
    PLOM_QR_CODE_SIZE = int(__)

# Number of digits in a student ID.  Default 8 (UBC student number length).
# Set PLOM_STUDENT_ID_LENGTH to match your institution's student ID format.
# Must be one of the supported lengths for which an ID box template exists.
PLOM_SUPPORTED_ID_LENGTHS = (7, 8, 9)
_student_id_length_env = os.environ.get("PLOM_STUDENT_ID_LENGTH")
if not _student_id_length_env:
    PLOM_STUDENT_ID_LENGTH = 8
else:
    try:
        PLOM_STUDENT_ID_LENGTH = int(_student_id_length_env)
    except ValueError:
        raise RuntimeError(
            f"PLOM_STUDENT_ID_LENGTH must be an integer, got '{_student_id_length_env}'"
        )
    if PLOM_STUDENT_ID_LENGTH not in PLOM_SUPPORTED_ID_LENGTHS:
        raise RuntimeError(
            f"PLOM_STUDENT_ID_LENGTH must be one of {PLOM_SUPPORTED_ID_LENGTHS},"
            f" got {PLOM_STUDENT_ID_LENGTH}"
        )


# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.environ.get("PLOM_SECRET_KEY")
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError("When PLOM_DEBUG is off, you must set PLOM_SECRET_KEY")
    SECRET_KEY = "django-insecure-2ujgq&p27afoi(#3%^98vj2(274ic+j2rxemflb#z3z9x6z=rn"

# Notes on ports:
#   - PLOM_PUBLIC_FACING_PORT: where nginx or whoever will be expecting connections typically HTTPS
#     TODO: we need to know this (for CSRF), probably can be omitted if its 443
#   - the localhost port that django binds to for HTTP, defaults 8000 but can be changed on the command line
env_port = os.environ.get("PLOM_PUBLIC_FACING_PORT")
_port = ""
if env_port:
    _port = f":{env_port}"

# TODO: it bothers me that we need to know this (for CSRF)
_scheme = os.environ.get("PLOM_PUBLIC_FACING_SCHEME", "https")

# Use SCRIPT_NAME if you want to proxy your connection like
# this: `https://plom.example.com/<prefix>/...`
# This requires a proper WSGI/web server, it won't work on the dev server,
# i.e., use `plom-server` not `manage.py runserver`

# Finally, PLOM_HOSTNAME should be the external-facing hostname to which
# clients connect.
env_hostname = os.environ.get("PLOM_HOSTNAME")
if env_hostname:
    ALLOWED_HOSTS = [env_hostname]
    CSRF_TRUSTED_ORIGINS = [f"{_scheme}://{env_hostname}{_port}"]
else:
    ALLOWED_HOSTS = [".localhost", "127.0.0.1", "[::1]", "0.0.0.0"]
    CSRF_TRUSTED_ORIGINS = [f"{_scheme}://localhost{_port}"]

# I think these are supposed to help with generated URLs (such as initial login links)
# working.  It didn't seem to help for me.  Issue #3246 tracks this.
# USE_X_FORWARDED_HOST = True
# USE_X_FORWARDED_PORT = True
# SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")


# Application definition

INSTALLED_APPS = [
    "whitenoise.runserver_nostatic",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.humanize",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # for more sophisticated mathematics in templates (eg progressbars)
    "mathfilters",
    "django_huey",
    "django_htmx",
    # REST framework
    "rest_framework",
    "rest_framework.authtoken",
    "django_filters",
    # Tables
    "django_tables2",
    # Custom apps
    "plom_server.Launcher",
    "plom_server.Base",
    "plom_server.Authentication",
    "plom_server.UserManagement",
    "plom_server.Preparation",
    "plom_server.Papers",
    "plom_server.SpecCreator",
    "plom_server.Profile",
    "plom_server.BuildPaperPDF",
    "plom_server.Scan",
    "plom_server.API",
    "plom_server.Mark",
    "plom_server.Identify",
    "plom_server.Progress",
    "plom_server.Rubrics",
    "plom_server.TestingSupport",
    "plom_server.Finish",
    "plom_server.Contrib",
    "plom_server.TaskOrder",
    "plom_server.Rectangles",
    "plom_server.QuestionTags",
    "plom_server.QuestionClustering",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "plom_server.middleware.OnlineNowMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
]

ROOT_URLCONF = "plom_server.urls"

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
                # add our own context processors
                "plom_server.context_processors.user_group_information",
                "plom_server.context_processors.plom_information",
            ],
        },
    },
]

WSGI_APPLICATION = "plom_server.wsgi.application"


# Database
# https://docs.djangoproject.com/en/4.0/ref/settings/#databases

plom_database_name = os.environ.get("PLOM_DATABASE_NAME") or "plom_db"

# Django considers all of these to be valid, usable databases, and
# somewhere around 6.0 it started checking that it can connect to
# all of them whenever using a manage.py command.
# We define the configs here, and then assign whichever is chosen to
# DATABASES["default"] .
_database_options = {
    "postgres": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": plom_database_name,
        "USER": os.environ.get("PLOM_DATABASE_USER") or "postgres",
        "PASSWORD": os.environ.get("PLOM_DATABASE_PASSWORD") or "postgres",
        "HOST": os.environ.get("PLOM_DATABASE_HOSTNAME") or "127.0.0.1",
        "PORT": os.environ.get("PLOM_DATABASE_PORT") or "5432",
    },
    "mysql": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": plom_database_name,
        # TODO: change from root
        "USER": os.environ.get("PLOM_DATABASE_USER") or "root",
        "PASSWORD": os.environ.get("PLOM_DATABASE_PASSWORD") or "password",
        "HOST": os.environ.get("PLOM_DATABASE_HOSTNAME") or "127.0.0.1",
        "PORT": os.environ.get("PLOM_DATABASE_PORT") or "3306",
    },
    "sqlite": {
        "ENGINE": "django.db.backends.sqlite3",
        # TODO: note semantic difference: here the filename, above just the name
        "NAME": PLOM_BASE_DIR / f"{plom_database_name}.sqlite3",
    },
}

# Users can choose a database backend via env var
backend = os.environ.get("PLOM_DATABASE_BACKEND")
if not backend:
    backend = "postgres"
if backend == "mysql":
    import pymysql

    # Fake PyMySQL's version and install as MySQLdb
    # https://adamj.eu/tech/2020/02/04/how-to-use-pymysql-with-django/
    # note: Aidan had to fiddle with the spoofed version numbers to make this work
    # there's no particular reason 2.2.1.final.0 was chosen
    pymysql.version_info = (2, 2, 1, "final", 0)
    pymysql.install_as_MySQLdb()
DATABASES = {"default": _database_options[backend]}

# Password validation
# https://docs.djangoproject.com/en/4.0/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


# Password reset timeout in seconds. We suggest 14 days. If unspecified then system will use 3 days.
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24 * 14


# Internationalization
# https://docs.djangoproject.com/en/4.0/topics/i18n/

LANGUAGE_CODE = "en-us"

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# --------------------------------------
#
STATIC_URL = "static/"
__ = os.environ.get("SCRIPT_NAME")
if __:
    # whitenoise and Django disagree on conventions with server path prefixing
    # so we do it manually and put "/" at the front to tell them not to be clever
    WHITENOISE_STATIC_PREFIX = f"/{STATIC_URL}"  # no prefix
    STATIC_URL = f"{__}/{STATIC_URL}"

# There are three "source" dirs for static files, searched in order:
# 1. shipped with the source code; likely readonly
# 2. "dynamic" static stuff written at runtime: extra pages, scrap pages, JS downloads, etc.
#    Defaults to `plom_extra_static/` inside the base dir but can be overridden with env var
#    PLOM_STATICFILES_LOCAL.  Will generally be created "later", and you may see harmless
#    warnings before that happens.
# 3. optional system-wide dir, e.g. distro-installed third-party JS/CSS;
#    default FHS location, override with PLOM_STATICFILES_SYSTEM; skipped if absent.
STATICFILES_DIRS = [BASE_DIR / "static"]
PLOM_STATICFILES_LOCAL = os.environ.get(
    "PLOM_STATICFILES_DIR_LOCAL", PLOM_BASE_DIR / "plom_extra_static"
)
# Note this default location is also referred to in the Containerfile
PLOM_STATICFILES_SYSTEM = os.environ.get(
    "PLOM_STATICFILES_DIR_SYSTEM", "/var/lib/plom/static"
)
if Path(PLOM_STATICFILES_LOCAL).exists():
    STATICFILES_DIRS.append(Path(PLOM_STATICFILES_LOCAL))
if Path(PLOM_STATICFILES_SYSTEM).exists():
    STATICFILES_DIRS.append(Path(PLOM_STATICFILES_SYSTEM))

# Note: "collectstatic" command line copies files to this dir
STATIC_ROOT = PLOM_BASE_DIR / "staticfiles"
# Note: do not put inside the MEDIA_ROOT because the static files are versioned (Issue #3575)


# Machine learning models (.onnx)
# ------------------------------------------------------------
#
# Similar to the "dynamic" static stuff, these are downloaded at runtime and cached.
PLOM_MODEL_CACHE = PLOM_BASE_DIR / "model_cache"

# Default primary key field type
# https://docs.djangoproject.com/en/4.0/ref/settings/#default-auto-field
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Web login Sessions
# ------------------------------------------------------------
# Various django.contrib.auth tools assume the login view is at "/accounts/login/",
# Plom needs to tell it otherwise
LOGIN_URL = "/login/"
prefix = os.environ.get("SCRIPT_NAME", None)
if prefix:
    LOGIN_URL = f"{prefix}{LOGIN_URL}"
# see docs for options: https://docs.djangoproject.com/en/6.0/ref/settings/#session-engine
# No cache specified so Django will default to process specific RAM, i.e., this doesn't
# work with gunicorn in production.
# SESSION_ENGINE = "django.contrib.sessions.backends.cache"
# Web login sessions expire after this many seconds (Django default: two weeks)
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14  # explicitly two weeks
# If True, then every time user makes a request, the timeout will be reset (some performance cost)
SESSION_SAVE_EVERY_REQUEST = False
# You can set the cookie to expire when they close their browser (for some browsers anyway).
# Plom overrides this case-by-case with a checkbox on the login screen
SESSION_EXPIRE_AT_BROWSER_CLOSE = False

SESSION_COOKIE_NAME = "sessionid"
CSRF_COOKIE_NAME = "csrftoken"
# Independent sessions when multiple servers on the same host
__ = os.environ.get("PLOM_PUBLIC_FACING_PORT")
if __:
    SESSION_COOKIE_NAME += __
    CSRF_COOKIE_NAME += __
__ = os.environ.get("SCRIPT_NAME")
if __:
    __ = __.replace("/", "")  # pathing stuff not allowed in csrf token
    SESSION_COOKIE_NAME += __
    CSRF_COOKIE_NAME += __
    # This helps isolate distinct Django instances on the same domain,
    # some custom javascript and css woouldn't work without it.
    # https://docs.djangoproject.com/en/6.0/ref/settings/#csrf-cookie-path
    CSRF_COOKIE_PATH = f"/{__}/"

# Django "messages" are stored in cookies in the user's browser by default.
# This is bad because messages can (and do) persist across different user logins,
# we fix this by forcing Django to store messages with sessions on the server.
MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

# Media and user-uploaded files
# If you specify your own it should be fully qualified
__ = os.environ.get("PLOM_MEDIA_ROOT")
if not __:
    MEDIA_ROOT = PLOM_BASE_DIR / "media"
else:
    MEDIA_ROOT = Path(__)


# Django Huey configuration
# Huey handles background tasks/processes which we call "chores".
# PLOM_HUEY_WORKERS are low-level jobs such as extracting pages from
# a bundle, reading the QR codes, and building versioned PDF files.
_num_huey_workers = int(os.environ.get("PLOM_HUEY_WORKERS", 4))

HUEY = {"immediate": False}
DJANGO_HUEY = {
    "default": "chores",
    "queues": {
        "chores": {
            "huey_class": "huey.SqliteHuey",
            "filename": PLOM_BASE_DIR / "hueydb.sqlite3",
            "results": True,
            "store_none": False,
            "immediate": False,
            "utc": True,
            "consumer": {
                "workers": _num_huey_workers,
                "worker_type": "process",
                "initial_delay": 0.1,
                "backoff": 1.15,
                "max_delay": 10.0,
                "scheduler_interval": 60,
                "periodic": False,
                "check_worker_health": True,
                "health_check_interval": 300,
            },
        },
    },
}

# This var is used as the default timeout for many individual asynchronous
# huey jobs. A default timeout (seemingly) isn't a standard huey feature,
# so we copy this variable manually into each "chore" definition.

# This var doesn't affect thread or greenlet workers, only process workers
PLOM_HUEY_TIMEOUT = int(os.environ.get("PLOM_HUEY_TIMEOUT", 60 * 60))


# DRF authentication and permissions
# The default permission must be set, otherwise it's AllowAny!
# see https://gitlab.com/plom/plom/-/issues/2904
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
    ],
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend"],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
}


# List of test fixture directories
FIXTURE_DIRS = [BASE_DIR / "fixtures"]


# Configurable variables for Plom
# -------------------------------

# Max file size for bundle uploads in bytes (currently 512MiB), and other restrictions
# Note if Nginx or another tool is proxying, its limit will apply too.
# Most likely the proxy server's limit should be used for security.
MAX_BUNDLE_SIZE = 536870912
MAX_BUNDLE_PAGES = 2500

# Optional external ML service used for crop-only inference features such as
# MCQ checkbox classification and student-ID digit recognition.
PLOM_ML_SERVICE_URL = os.environ.get("PLOM_ML_SERVICE_URL", "").strip()
PLOM_ML_SERVICE_TOKEN = os.environ.get("PLOM_ML_SERVICE_TOKEN", "").strip()
PLOM_ML_SERVICE_TIMEOUT = float(os.environ.get("PLOM_ML_SERVICE_TIMEOUT", 30))
PLOM_ML_SERVICE_MCQ_BATCH_SIZE = int(
    os.environ.get("PLOM_ML_SERVICE_MCQ_BATCH_SIZE", 128)
)
PLOM_ML_SERVICE_MCQ_SUSPICIOUS_FILL_RATIO = float(
    os.environ.get("PLOM_ML_SERVICE_MCQ_SUSPICIOUS_FILL_RATIO", 0.25)
)

# User uploaded (non-bundle) files are rejected if they exceed this byte size.
# TODO: nginx also checks file size, does this serve a purpose?
MAX_FILE_SIZE = 1024 * 1024
MAX_FILE_SIZE_DISPLAY = "1 MiB"
# User uploaded files are written to /tmp if they exceed this, default is 2.5e6.
# FILE_UPLOAD_MAX_MEMORY_SIZE = 2.5e6

LOGGING = get_logging_config_dict(dev=DEBUG, log_dir=PLOM_BASE_DIR)

# For general debugging and introspection, consider the django-extensions app.
# Get it with "pip install django-extensions". One good tool this enables is
# the command "manage.py show_urls", which walks the tree of URL specifications
# and prints a complete list of all API URL's, with destinations and codenames.
# (For this one the server does not even need to be running.)
# See  https://github.com/django-extensions/django-extensions
USE_DJANGO_EXTENSIONS = False
if USE_DJANGO_EXTENSIONS:
    INSTALLED_APPS.append("django_extensions")

# When hunting down slow http request / db queries make use of the django-silk package
# https://github.com/jazzband/django-silk
PROFILER_SILK_ENABLED = False
if PROFILER_SILK_ENABLED:
    MIDDLEWARE.append("silk.middleware.SilkyMiddleware")
    INSTALLED_APPS.append("silk")

# When hunting down n-plus-1 query problems make use of the nplusone package
# https://github.com/jmcarp/nplusone
PROFILER_NPLUSONE_ENABLED = False
if PROFILER_NPLUSONE_ENABLED:
    INSTALLED_APPS.append("nplusone.ext.django")
    MIDDLEWARE.append("nplusone.ext.django.NPlusOneMiddleware")
    LOGGING["loggers"].update(
        {
            "nplusone": {
                "handlers": ["console"],
                "level": "WARN",
            }
        }
    )
    # TODO: removed these lines 2026-04, as the previous config should be enough
    # TODO: next time someone uses nplusone they can confirm, this means you Andrew
    # NPLUSONE_LOGGER = logging.getLogger("nplusone")
    # NPLUSONE_LOG_LEVEL = logging.WARN

# django-tables2 configs
DJANGO_TABLES2_TEMPLATE = "django_tables2/bootstrap5.html"

DJANGO_TABLES2_TABLE_ATTRS = {
    "class": "table table-striped table-bordered",
    "thead": {
        "class": "table-light",
    },
}

# Variables for Plom's middleware tracking online users
# the maximum number of users to track at once (for performance reasons)
ONLINE_MAX = 60
# a user is "online" for this many seconds after making a request to the server
ONLINE_THRESHOLD = 60 * 30
