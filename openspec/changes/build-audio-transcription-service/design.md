# Design

## Context

Greenfield project (see `proposal.md` → Why). Behaviour is defined by the specs in `specs/`; product context,
journeys and assumptions are in `docs/`. Constraints that shape the design:

- **Provider limits (Groq, verified 2026-12-09):** 25 MB per uploaded file on the free tier; 20 requests/min,
  2,000 requests/day, 7,200 audio-seconds/hour, 28,800 audio-seconds/day per organization; 10 s minimum
  billed length; timestamps only with `response_format=verbose_json`; `timestamp_granularities[]` accepts
  `segment` and/or `word`; 429 responses carry `retry-after` (seconds). Groq downsamples to 16 kHz mono
  anyway and recommends FLAC for size reduction, and overlapping chunks for long audio.
- Assessment scope: one developer, small server, demo-grade traffic, public URL.

## Goals / Non-Goals

**Goals:**
- Meet every spec scenario with the smallest set of moving parts.
- Keep the provider behind one seam so tests never call the real API.
- One Docker image used by both web and worker; one compose file for local and production.

**Non-Goals:**
- User accounts, multi-tenancy, horizontal scaling, object storage, real-time streaming transcription,
  speaker diarization, translation. (See `docs/05-scope-and-priorities.md` → Optional.)

## Decisions

### D1. Process layout: web + worker + Redis, one image
`web` (FastAPI via Uvicorn: API, Swagger, Jinja2 UI), `worker` (Celery, also runs the hourly cleanup via
embedded beat `-B`), `redis` (broker). Both app containers share one image and a `data` volume.
*Alternative:* FastAPI `BackgroundTasks` - rejected: jobs die with the web process and the stack explicitly
asks for Celery + Redis. *Alternative:* separate beat container - unnecessary for one worker.

### D2. Job store: SQLite (SQLAlchemy 2.x) on the shared volume, WAL mode
Holds job rows (status, stage, progress, options, metadata, error, attempt, timestamps) and the final
transcript as a JSON column. *Alternative:* Redis-only state - rejected: no durable history, awkward
queries for cleanup, eviction risk. *Alternative:* PostgreSQL - better for scale, but an extra service with
no benefit at this traffic; SQLAlchemy keeps the switch to Postgres a config change. Schema created with
`create_all`; no migration tool until the schema must change after release (shortcut, documented).

### D3. Validate and probe synchronously in the upload request
Stream the upload to `data/uploads/<uuid>` with a running byte count (abort → 413 past the limit), then run
`ffprobe` (JSON output, argument list, 15 s timeout) to decide format, audio stream presence, duration and
metadata. Only then create the job row and enqueue the Celery task with the job id. This gives the user an
immediate, precise rejection (spec `audio-upload`) and guarantees every job has metadata (spec
`audio-metadata`). ffprobe reads headers only, so this stays well under a second for 100 MB files.
Format allow-list is matched on ffprobe's `format_name`/codec, never the extension.

### D4. Processing pipeline (one Celery task per job attempt)
1. `preparing`: `ffmpeg -i in -map 0:a:0 -ac 1 -ar 16000 -c:a flac` → normalized file in a per-attempt temp dir.
2. Plan chunks: if duration ≤ `CHUNK_SECONDS` (600) → one chunk; else windows of 600 s starting every
   `600 - OVERLAP` (2 s) seconds; cut with `ffmpeg -ss/-t` from the normalized FLAC. 10 min of 16 kHz mono
   FLAC ≈ 10–19 MB, safely under 25 MB; the size is asserted before upload.
3. `transcribing`: chunks sent sequentially (respects 20 RPM and keeps progress simple), with
   `verbose_json`, `timestamp_granularities=[segment(,word)]`, optional `language`. Progress row updated
   after each chunk. Completed chunk results are held in memory for the attempt.
4. `finalizing`: merge, compute `no_speech`, store transcript JSON, set `completed`, delete audio.
*Alternative:* parallel chunk fan-out (Celery chord) - rejected: free-tier rate limits make it slower in
practice and it complicates progress, retry and failure handling.

### D5. Merge rule for overlapping chunks
Offset every timestamp by the chunk start. For the overlap between chunk *k* and *k+1*, cut at the overlap
midpoint *m*: keep items of chunk *k* whose `start < m` and items of chunk *k+1* whose `start ≥ m`. Then
clamp `end` to the next item's `start` and to the duration, and renumber segment ids. Pure function, fully
unit-tested with synthetic chunk results. *Alternative:* silence-aligned cut points (ffmpeg `silencedetect`)
- better boundaries, more code; listed as an optional improvement.

### D6. Provider seam
`Transcriber` protocol with one method `transcribe(path, language, word_timestamps) -> ChunkResult`.
`GroqTranscriber` (official `groq` SDK, explicit timeout 120 s, SDK auto-retries disabled) is the only real
implementation; tests use a fake. Error mapping: 429 → `RateLimited(retry_after)`, 5xx/timeout/connection →
`ProviderUnavailable`, other 4xx → `ProviderRejected`. Retry loop (D7) lives in our code so the policy is
testable and honours `retry-after`.

### D7. Retries
- *Automatic, per chunk:* up to `PROVIDER_MAX_ATTEMPTS` (4) for `RateLimited`/`ProviderUnavailable`;
  backoff `max(retry_after, 2^n s + jitter)`, capped at 60 s. Rejected → no retry.
- *User retry:* `POST …/retry` allowed only for `failed` + `retryable` + audio still present; sets
  `queued`, `attempt += 1`, re-enqueues. Celery task-level autoretry is not used (one retry mechanism, not two).
- Celery `acks_late=True` + `task_reject_on_worker_lost=True` so a crashed worker's job is redelivered;
  `soft_time_limit` = `PROCESSING_TIMEOUT` → `PROCESSING_TIMEOUT`. The hourly cleanup also fails jobs stuck in
  `processing` longer than the limit (covers lost messages).

### D8. Status state machine in one place
A single `transition(job, new_status)` function enforces the allowed transitions from spec
`transcription-jobs`; every status change goes through it (tested exhaustively). Writes use a conditional
`UPDATE … WHERE status = :expected` so a duplicate delivery cannot double-process a job.

### D9. API and errors
Routers: `transcriptions`, `health`, `web`. Pydantic models for every request/response (also drive
OpenAPI). One `AppError(code, http_status, message, details, retryable)` exception type + handlers for
`AppError`, `RequestValidationError` and `Exception` produce the error envelope. A tiny middleware sets
`X-Request-ID` and puts it in a logging context. Logs are JSON lines to stdout.

### D10. UI
Jinja2 templates (autoescape on), one small vanilla JS file: upload via `fetch` with `XMLHttpRequest`
progress, polling the status endpoint every 2 s, and "recent jobs" kept as job ids in `localStorage`
(no accounts - see assumption A-09). Classless CSS base + a few custom rules; no frontend build step.

### D11. Exports
Pure functions `to_txt`, `to_json`, `to_srt`, `to_vtt` over the stored transcript; generated on request
(cheap, no extra storage).

### D12. Configuration
`pydantic-settings` `Settings` class; all values from env with defaults listed in `docs/06-…` and
`.env.example`. The worker validates `GROQ_API_KEY` at startup (spec `deployment`).

### D13. Deployment
Single small Linux VM running the same `docker-compose.yml` plus a `caddy` service for automatic HTTPS
(compose profile `prod`). PaaS options (Render, Railway, Fly) were considered: their free tiers don't share a
disk between web and worker, which this design needs; moving there would require object storage (optional
improvement).

### D14. Security: enforce through chokepoints, not conventions
Rules from spec `security` are enforced by making each risky operation possible in exactly one module,
then letting lint and tests guard that module. Details, threat model and checklist: `docs/11-security.md`.

| Risk area | Chokepoint | Enforcement |
|---|---|---|
| Process execution | `audio.py` only: `subprocess.run([...], shell=False, stdin=DEVNULL, timeout=…)`, absolute tool paths, `-nostdin`, `-protocol_whitelist file`, inputs are server paths; format allow-list checked on ffprobe output **before** ffmpeg runs | ruff `S` rules (bandit: S602/S604/S605/S607) + `TID251` banned-api for `subprocess`/`os.system`/`os.popen` everywhere except `audio.py` |
| Filesystem | `storage.py`: `job_dir(job_id)`, `upload_path(job_id)`, `temp_dir(job_id)`, `delete_job_files(job_id)`; each resolves and asserts `is_relative_to(DATA_DIR)`; process `umask 077` | Code review checkpoint; unit tests incl. traversal; no `StaticFiles` mount of `DATA_DIR` |
| Input | Pydantic models + `UUID` path params; `Form` fields typed; filename sanitizer `sanitize_filename()`; content probe decides format | API tests per scenario; ruff `S` |
| Secrets | `Settings.groq_api_key: SecretStr`; only worker env gets it (compose `env_file` split); log redaction filter replaces the key value; provider error text never copied verbatim into job errors (mapped messages only) | Tests; gitleaks in CI; `.env` in `.gitignore`/`.dockerignore` |
| Responses | One middleware sets security headers + validated request id; no CORS middleware; downloads via `Content-Disposition: attachment; filename="safe"; filename*=UTF-8''…` | API tests assert headers |
| Rate/resource | `ratelimit.py`: fixed-window counters in existing Redis (`INCR` + `EXPIRE`, key = IP + window, TTL = window); active-job cap = one `COUNT` on job table; client IP via Uvicorn `--proxy-headers --forwarded-allow-ips=<caddy>` | API tests with fake clock/Redis |
| Duration lies | ffmpeg normalize with `-t MAX_DURATION+1`; if output ≥ limit → `DURATION_TOO_LONG` | Pipeline test with crafted file |

*Alternatives:* a WAF, API gateway or auth service - rejected as unnecessary infrastructure for the
assessment; Caddy rate-limit plugin - needs a custom Caddy build, while the Redis counter is ~20 lines
and testable. User accounts/API keys - out of scope (A-15); unguessable ids + no enumeration is the access
model.

### D15. Build-time security checks
One CI workflow (GitHub Actions) and the same commands locally via `make check`:
`ruff check` (incl. `S`, `B`, `TID251`), `pytest` (incl. `tests/security/`), `pip-audit -r requirements.lock`
(fail on vulnerabilities with a fix), `gitleaks detect`, `docker build` + `trivy image --severity HIGH,CRITICAL
--ignore-unfixed --exit-code 1`. Dependencies locked with `uv pip compile` (or pip-tools) into
`requirements.lock`; Dependabot weekly for pip, Docker and Actions. Accepted exceptions in `.trivyignore` /
`pip-audit --ignore-vuln` with reason and review date.

### D16. Container hardening
Multi-stage Dockerfile on pinned `python:3.12-slim-bookworm`; runtime stage has only the venv and Debian
`ffmpeg`; user `app` (UID 10001). Compose for web/worker: `read_only: true`, `tmpfs: /tmp`, data volume
writable, `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, `mem_limit`/`cpus`, healthchecks.
Redis: no `ports:`, internal network only, `protected-mode yes`, no persistence needed beyond broker.
Prod profile: only Caddy publishes 80/443; web's 8000 is not published.

### Code layout (indicative)
```
app/
  main.py            app factory, routers, exception handlers, middleware
  config.py          Settings
  errors.py          AppError + codes + handlers
  db.py / models.py  engine, session, Job table
  schemas.py         Pydantic API models
  jobs.py            create / transition / retry / cleanup (the job service)
  audio.py           ffprobe + ffmpeg wrappers, chunk planning (ONLY module allowed to run processes)
  storage.py         confined path helpers, file create/delete (ONLY module touching DATA_DIR)
  security.py        filename sanitizer, security-header + request-id middleware, log redaction
  ratelimit.py       per-IP fixed-window limits, active-job cap
  transcriber.py     Transcriber protocol, GroqTranscriber, retry policy
  merge.py           chunk merge (D5)
  exporters.py       txt/json/srt/vtt
  worker.py          Celery app + process_job + cleanup tasks
  api/               transcriptions.py, health.py
  web/               routes.py, templates/, static/
tests/               unit/, api/, integration/, security/ (+ conftest generating audio with ffmpeg)
.github/workflows/ci.yml, .github/dependabot.yml, .github/pull_request_template.md, Makefile
```

## Risks / Trade-offs

- [Free-tier quota (7,200 audio-s/hour) exhausted by a public demo] → sequential chunks, honour
  `retry-after`, clear `PROVIDER_RATE_LIMITED` message, worker concurrency 2, per-IP upload limit
  (10/hour) and active-job cap (20) from D14. Note: a 120-min file (the duration limit) uses one full hour of
  free-tier quota (7,200 s), so at most one such file per hour can be processed.
- [Boundary words cut or duplicated between chunks] → 2 s overlap + midpoint rule (D5); tested.
- [SQLite write contention] → WAL mode, short transactions, only two writers; acceptable at demo scale.
- [Large uploads tie up the web worker] → streamed write with early abort; 100 MB cap.
- [Worker crash leaves job `processing`] → `acks_late` redelivery + stuck-job sweep (D7).
- [Provider API changes / docs ambiguity on `response_format`] → contract test task 4.4 with a real key,
  skipped without one.
- [Single VM = single point of failure] → acceptable for assessment; documented.
- [Anyone holding a job id can read the transcript (no accounts)] → 122-bit random ids, no listing,
  7-day retention, disclosed in UI; accounts are an optional improvement.
- [Malicious media exploiting an FFmpeg decoder bug] → Debian-patched ffmpeg, image scan, non-root,
  read-only FS, no capabilities, timeouts; residual risk accepted.
- [Rate limit by IP is bypassable by many IPs / punishes shared NAT] → acceptable at demo scale; the global
  active-job cap bounds total load regardless.

## Migration Plan

Greenfield: no data migration. Rollout: build image → `docker compose --profile prod up -d` on the VM →
smoke test script → record URL. Rollback: redeploy previous image tag; the SQLite file is backward
compatible while the schema is unchanged.

## Open Questions

- Which VM provider and domain name to use for the public deployment (does not change the design).
- Whether to switch the default model to `whisper-large-v3-turbo` if quota or latency becomes an issue
  (config change only).
