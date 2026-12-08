---
name: django-docker-devops
description: >-
  Containerize and operate Django + DRF + Celery backends using multi-stage
  uv Dockerfiles, .dockerignore hygiene, PID 1 graceful shutdown entrypoints,
  multi-environment Docker Compose (base/override/prod), race-free migration
  jobs, queue-isolated Celery workers, healthchecks, and log/resource limits.
  Use when creating or updating Dockerfiles, Compose stacks, or deploy configs.
---

# Django Docker & Docker Compose Standards

Build reproducible, fast, least-privilege containers for Django, PostgreSQL, Redis, and Celery—eliminating migration race conditions, secret leaks, and hanging shutdowns.

## Core Container Rules

1. **Always Maintain `.dockerignore` and `.gitattributes`**:
   Exclude `.git`, `.venv`, `.envs/`, `*.env`, `__pycache__`, `media/`, `staticfiles/`, and test caches in `.dockerignore`, and enforce `*.sh text eol=lf` in `.gitattributes` so Windows checkouts never break `docker/entrypoint.sh` with CRLF errors.
2. **Multi-Stage `uv` Builds (`Dockerfile.prod`)**:
   - Copy `uv` from the official image into `python:3.12-slim-bookworm`, set `UV_COMPILE_BYTECODE=1` and `UV_LINK_MODE=copy`, and install dependencies into `/app/.venv` using `--frozen --no-dev` with cache mounts.
   - Copy only `/app/.venv` and application source into a clean runtime stage—never ship build compilers, dev dependencies, or `uv` caches in production images.
   - Run all containers as a dedicated **non-root user** (`app`).
3. **Graceful Shutdown (`PID 1` Discipline)**:
   - End `docker/entrypoint.sh` with `exec "$@"` so `gunicorn` and `celery` run as PID 1 and receive `SIGTERM` directly without waiting for a 10-second `SIGKILL`.
4. **Prevent Migration & Beat Race Conditions**:
   - **Never run `migrate` inside the `web` or `celery` startup command** when multiple replicas start simultaneously.
   - Run `python manage.py migrate --noinput && python manage.py setup_periodic_tasks` in a dedicated one-shot `migrate` service (`restart: "no"`), and gate `web` / `celery_worker` / `celery_beat` behind `condition: service_completed_successfully` (or a dedicated pre-deploy pipeline step).
   - Ensure **`celery_beat` strictly runs 1 instance**—multiple beat schedulers duplicate periodic tasks.
5. **Isolate Celery Worker Containers by Queue (When Celery Is Enabled)**:
   Run separate worker services per queue (`default,high_priority` vs `heavy`) with tailored `--concurrency` and memory limits (`--max-tasks-per-child=50`). For projects without Celery yet, keep `db`, `redis`, `migrate` (`python manage.py migrate --noinput`), and `web` in `docker-compose*.yml`, and add worker/beat services once background tasks are introduced.
6. **Project Isolation, Production Network & Hardening (`docker-compose*.yml`)**:
   - Always declare a unique top-level `name: <project-slug>` in `docker-compose.yml` so similarly named folders (e.g. `backend/`) never collide on `postgres_data` or `redis_data` volumes across projects.
   - Keep `db` and `redis` strictly on an internal bridge network (never bind `5432` or `6379` to `0.0.0.0` in production).
   - Set `security_opt: ["no-new-privileges:true"]`, `json-file` log rotation (`max-size: "10m"`, `max-file: "5"`), explicit `mem_limit`/CPU bounds, and pinned image tags (never `:latest`).
   - Protect `/app/.venv` in `docker-compose.override.yml` with an anonymous `/app/.venv` volume so local `.:/app` bind mounts do not clobber the container virtualenv.
7. **Healthchecks Everywhere (`throttle_classes = []` on Probes)**:
   - `db`: `pg_isready`
   - `redis`: `redis-cli ping`
   - `web`: Python `urllib.request` probe against `http://127.0.0.1:8000/health/` (requires no extra `curl` binary; ensure `/health/` and `/ready/` set `throttle_classes = []`)
   - `celery_worker`: `celery -A config inspect ping`

## Detailed Templates

- Complete `.dockerignore`, `docker/Dockerfile.local`, `docker/Dockerfile.prod`, `docker/entrypoint.sh`, `docker-compose.yml`, `docker-compose.override.yml`, and `docker-compose.prod.yml`: [references/docker-compose-templates.md](./references/docker-compose-templates.md)

## Verification

```bash
docker compose config --quiet
docker compose -f docker-compose.yml -f docker-compose.prod.yml config --quiet
docker compose build web
```
