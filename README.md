# Django Backend Skills

A modular, cross-agent **Rules & Skills** collection for building and reviewing production-grade **Django 5.1+ & Django REST Framework** backends on **Python 3.12+**.

It synthesizes the modular configuration layout and battle-tested idioms of the [HackSoftware Django Styleguide](https://github.com/HackSoftware/Django-Styleguide) with a strict **`APIView -> Class-Based Service (DI) -> 1:1 Repository -> Model`** architecture, `uv`, `ruff`, `pyright` (`django-stubs`), `pytest-django` + `factory_boy`, two-phase Celery workers, and zero-downtime database discipline.

---

## Core Architectural Philosophy

```text
HTTP Request
   │
   ▼
APIView (<Entity><Action>Api)         ── Validates input & serializes output only
   │
   ▼
Service (Class-Based + DI)            ── Business rules, transactions, on_commit tasks
   │
   ▼
Repository (1:1 BaseRepository[T])    ── ORM queries, select_related, filters, locking
   │
   ▼
Model (BaseModel with UUID PK)        ── Schema, Meta.constraints, clean(), thin properties
```

### Key Guarantees
- **Unidirectional Dependency Flow:** Views never call Repositories or `Model.objects` directly. Services inject Repositories and collaborators via `__init__` and accept keyword-only arguments (`*,`).
- **Predictable Error Envelope:** Every `ApplicationError`, DRF exception, and `DjangoValidationError` normalizes to `{"message": "...", "extra": {...}}`.
- **Type-Checked End-to-End:** `pyright` (`standard` + `django-stubs`), strict `ruff` (`E, F, I, B, C4, DJ, UP, RUF, D, ANN`), and Pyright-safe two-phase `shared_task` wrappers.
- **Pure `pytest-django`:** Function-based tests, `conftest.py` fixtures, `factory_boy` + `faker`, `monkeypatch`, and `django_assert_num_queries` N+1 assertions.

---

## Included Skills & Rules

| Component | Purpose |
| :--- | :--- |
| [`AGENTS.md`](./AGENTS.md) / [`rules/AGENTS.md`](./rules/AGENTS.md) | Lean always-on architectural invariants, forbidden anti-patterns, and skill routing |
| [`CLAUDE.md`](./CLAUDE.md) | Pointer file (`@AGENTS.md`) for Claude Code compatibility |
| [`django-project-bootstrap`](./skills/django-project-bootstrap/SKILL.md) | Project layout, `config/` split, `uv` + `pyproject.toml`, `apps/core`, `apps/users` (JWT), CI |
| [`django-docker-devops`](./skills/django-docker-devops/SKILL.md) | `.dockerignore`, multi-stage `uv` Dockerfiles, `entrypoint.sh`, base/override/prod Compose, race-free `migrate`, worker queues |
| [`django-app-architecture`](./skills/django-app-architecture/SKILL.md) | Standard package layout, Services + DI, 1:1 Repositories, `model_update`, Admin, Signals, Commands, `CacheService`, `integrations/`, plus `scaffold_app.py` |
| [`django-models-migrations`](./skills/django-models-migrations/SKILL.md) | `BaseModel` (UUID), `clean()`/`full_clean()`, Django 5+ constraints, zero-downtime migrations, N+1 prevention & locking |
| [`django-api-drf`](./skills/django-api-drf/SKILL.md) | Thin `APIView`, Input/Output/Filter serializers, `django-filter`, `StandardPagination`, `drf-spectacular`, S3 uploads, `Idempotency-Key` |
| [`django-error-handling`](./skills/django-error-handling/SKILL.md) | `ApplicationError` hierarchy, `custom_exception_handler`, JSON logging + Request ID, Sentry scrubbing, localization boundary |
| [`django-celery-async`](./skills/django-celery-async/SKILL.md) | Two-phase `shared_task`, `on_commit`, `on_failure`, `SoftTimeLimitExceeded`, isolated queues, `django-celery-beat` (`setup_periodic_tasks`) |
| [`django-testing-pytest`](./skills/django-testing-pytest/SKILL.md) | Mirrored test suite, `factory_boy` + `faker`, `monkeypatch`, query count regression checks, `on_commit` testing |
| [`django-security-ops`](./skills/django-security-ops/SKILL.md) | Production HTTPS/HSTS hardening, object ownership checks, DRF throttling, file upload magic-byte checks, SSRF/HMAC safety, `/health/` & `/ready/` |
| [`django-code-review`](./skills/django-code-review/SKILL.md) | Structured PR audit rubric + zero-dependency `check_architecture.py` static violation scanner |

---

## Installation

### 1. Cross-Agent CLI (`npx skills`) — Claude Code, Cursor, Codex, Antigravity, Gemini CLI
Install all skills into your project or global agent directory:

```bash
npx skills add ReZaiden/django-backend-skill
```

Or install a specific skill:

```bash
npx skills add ReZaiden/django-backend-skill --skill django-app-architecture
```

### 2. Google Antigravity Plugin
Install directly as a plugin bundle (loads `rules/AGENTS.md` and all `skills/`):

```bash
agy plugin install https://github.com/ReZaiden/django-backend-skill
```

Or symlink/copy `rules/AGENTS.md` and `skills/` into `.agents/` inside your Django repository:

```text
your-django-project/
├── AGENTS.md                 # Copied from this repo (universal rule)
├── CLAUDE.md                 # Optional: @AGENTS.md for Claude Code
└── .agents/
    └── skills/               # Symlinked or copied from ./skills/
```

### 3. Cursor / Codex / Claude Code Manual Setup
- Copy `AGENTS.md` (and `CLAUDE.md` if using Claude Code) to your Django project root.
- Copy or install `skills/*` into `.agents/skills/` (or `.claude/skills/` / `.cursor/skills/`).

---

## Bundled CLI Utilities

### Scaffold a New Standard Django App
Creates a complete modular app under `apps/<domain>/` with `models/`, `repositories/`, `services/`, `api/`, `admin/`, `tests/`, `exceptions.py`, `constants.py`, `tasks.py`, `signals.py`, and `apps.py`:

```bash
python skills/django-app-architecture/scripts/scaffold_app.py billing --entity Invoice
```

### Run Architecture Compliance Checks
Scans `apps/` using Python's `ast` module to catch `ModelViewSet`, `unittest.TestCase`, function-based services, direct ORM access in `api/views.py`, missing `BaseModel` inheritance, missing `@extend_schema`, and missing `transaction.on_commit` around `.delay()`:

```bash
python skills/django-code-review/scripts/check_architecture.py path/to/your-project/apps
```

---

## Quality Gates Expected in Target Projects

```bash
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest
python manage.py makemigrations --check --dry-run
```

---

## License

[MIT](./LICENSE)
