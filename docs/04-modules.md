# 4. Product Modules

Each module has one responsibility (SRP). Modules talk through plain functions and Pydantic/SQLAlchemy
models; the only abstract interface is the transcription provider, because tests must replace it.

| # | Module | Responsibility | Depends on | Spec | Code (indicative) |
|---|---|---|---|---|---|
| M1 | Configuration | Load and validate all settings from env | – | `deployment` | `config.py` |
| M2 | Errors & API conventions | Error codes, envelope, request id, logging context | M1 | `http-api` | `errors.py`, `main.py` |
| M3 | Audio Upload & Validation | Stream upload with size cap, sanitize name, allow-list by content, duration limit | M1, M4, M6 | `audio-upload` | `api/transcriptions.py` |
| M4 | Audio Metadata & Processing | ffprobe metadata; ffmpeg normalize, plan and cut chunks | M1 | `audio-metadata`, `long-audio-processing` | `audio.py` |
| M5 | Transcription (provider) | Call Groq Whisper; map responses and errors; retry policy | M1 | `transcription-jobs` (retry), `transcription-output` | `transcriber.py` |
| M6 | Job Store & Status | Job table, state machine, progress, history queries | M1 | `transcription-jobs` | `models.py`, `jobs.py` |
| M7 | Background Job Processing | Celery app; run pipeline per attempt; time limits; cleanup schedule | M4, M5, M6, M8 | `transcription-jobs` | `worker.py` |
| M8 | Timestamp Management & Long Audio | Merge chunk results: offsets, overlap rule, invariants, `no_speech` | – | `long-audio-processing`, `transcription-output` | `merge.py` |
| M9 | Transcription Results | Result endpoint and response schema | M6 | `transcription-output` | `api/transcriptions.py`, `schemas.py` |
| M10 | Download & Export | TXT/JSON/SRT/VTT generation and download endpoint | M6 | `transcript-export` | `exporters.py` |
| M11 | Retry & Retention | User retry endpoint; delete audio; purge expired jobs; sweep stuck jobs | M6, M7 | `transcription-jobs`, `data-retention` | `jobs.py`, `worker.py` |
| M12 | API Documentation | OpenAPI metadata, examples, error responses, Swagger UI | M2 | `http-api` | routers |
| M13 | User Interface | Templates + small JS: upload, job page, polling, downloads, retry, recent jobs | API | `web-ui` | `web/` |
| M14 | Health & Observability | `/health`, JSON logs | M6, Redis | `http-api` | `api/health.py` |
| M15 | Packaging & Deployment | Dockerfile, compose (dev/prod), Caddy, smoke script | all | `deployment` | repo root, `scripts/` |
| M16 | Testing | Fixtures, unit/API/integration/contract/security tests | all | – | `tests/` |
| M17 | Security utilities | Confined storage paths & permissions; filename sanitizer; security headers, request id, log redaction; per-IP rate limits and active-job cap | M1, Redis | `security` | `storage.py`, `security.py`, `ratelimit.py` |
| M18 | Build security checks | Lint security rules, secret/dependency/image scans, CI, PR checklist | – | `security` | `.github/`, `Makefile` |

```mermaid
flowchart LR
    UI[M13 UI] --> API
    subgraph API[Web process]
      M3[M3 Upload] --> M4a[M4 Probe]
      M3 --> M6[M6 Job store]
      M9[M9 Results] --> M6
      M10[M10 Export] --> M6
      M11a[M11 Retry] --> M6
      M14[M14 Health]
    end
    M3 -->|enqueue| R[(Redis)]
    M11a -->|enqueue| R
    R --> M7[M7 Worker]
    M7 --> M4b[M4 Normalize / chunk]
    M7 --> M5[M5 Groq client]
    M7 --> M8[M8 Merge]
    M7 --> M6
    M5 --> G[(Groq API)]
```

## SOLID notes
- **S** – each module above has one reason to change (e.g. a new export format touches only M10).
- **O** – new export formats / providers are added as new functions / `Transcriber` implementations.
- **L/I** – `Transcriber` has one method; fake and Groq implementations are interchangeable.
- **D** – the worker receives a `Transcriber` (default Groq) instead of importing the SDK directly.
- We deliberately do **not** add repositories, service classes or DI containers beyond this.
- Security chokepoints: only M4 (`audio.py`) runs processes; only M17 (`storage.py`) builds data paths;
  only M1 reads secrets. See [11-security.md](11-security.md).
