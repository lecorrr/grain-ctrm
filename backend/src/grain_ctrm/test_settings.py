import os

# Defaults so that tools which import settings without a database (mypy, the schema build)
# work. The tests need a real DATABASE_URL: `make test` builds it from ../.env, CI sets it.
os.environ.setdefault("DJANGO_SECRET_KEY", "tests-only-not-a-secret")
os.environ.setdefault("DATABASE_URL", "postgres://ctrm@127.0.0.1:5438/ctrm")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6385/0")
os.environ.setdefault("SENTRY_DSN", "")

from grain_ctrm.settings import *  # noqa: F403

# Argon2 is deliberately slow; tests create many users.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
# Tests never run collectstatic; this stops WhiteNoise looking for STATIC_ROOT at startup.
WHITENOISE_AUTOREFRESH = True
