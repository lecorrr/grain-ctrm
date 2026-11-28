# Local commands. They read ../.env (see ../scripts/make_env.py) and talk to the PostgreSQL
# and Redis that `docker compose up -d postgres redis` publishes on 127.0.0.1.
# CI sets DATABASE_URL and REDIS_URL itself.

-include ../.env
DATABASE_URL ?= postgres://ctrm:$(POSTGRES_PASSWORD)@127.0.0.1:5438/ctrm
REDIS_URL ?= redis://127.0.0.1:6385/0
export DATABASE_URL REDIS_URL
# The app itself (not the tests) also needs the secret key from ../.env.
APP_ENV := DJANGO_SECRET_KEY=$(DJANGO_SECRET_KEY)

RUN := uv run --locked
MANAGE := $(RUN) python manage.py
TEST_SETTINGS := --settings=grain_ctrm.test_settings

.PHONY: install check lint fmt types imports migrations schema test audit run worker beat seed

install:
	uv sync --locked

## Everything CI runs, in the same order.
check: lint types imports migrations schema test

lint:
	$(RUN) ruff format --check .
	$(RUN) ruff check .

fmt:
	$(RUN) ruff format .
	$(RUN) ruff check --fix .

types:
	$(RUN) mypy

imports:
	$(RUN) lint-imports

migrations:
	$(MANAGE) makemigrations --check --dry-run $(TEST_SETTINGS)

schema:
	$(MANAGE) spectacular --fail-on-warn --file /dev/null $(TEST_SETTINGS)

test:
	$(RUN) pytest --cov --cov-report=term

## Known vulnerabilities in the locked dependencies (the project itself is not on PyPI).
audit:
	uv export --locked --no-emit-project --quiet \
		| $(RUN) pip-audit --requirement /dev/stdin --disable-pip --require-hashes --strict

run:
	$(APP_ENV) DJANGO_DEBUG=true DJANGO_SECURE_COOKIES=false $(MANAGE) runserver 127.0.0.1:8000

worker:
	$(APP_ENV) $(RUN) celery -A grain_ctrm worker --loglevel=INFO --concurrency=2

beat:
	$(APP_ENV) $(RUN) celery -A grain_ctrm beat --loglevel=INFO --schedule=/tmp/grain-ctrm-beat

seed:
	$(APP_ENV) $(MANAGE) migrate --noinput
	$(APP_ENV) $(MANAGE) seed_demo
