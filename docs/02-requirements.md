# 2. Product Requirements

The normative, testable requirements are the OpenSpec specs in
[`openspec/changes/build-audio-transcription-service/specs/`](../openspec/changes/build-audio-transcription-service/specs/).
This document breaks the assessment brief into functional areas and traces each item to a spec and task
group so nothing is missed.

## 2.1 Assessment breakdown and traceability

| # | Assessment expectation | Functional requirement (summary) | Spec capability | Tasks |
|---|---|---|---|---|
| R1 | Audio uploads | One file per request, multipart, 202 + job | `audio-upload` | 3 |
| R2 | Different audio formats | MP3, WAV, M4A/AAC, FLAC, OGG, WEBM, MP4(audio); content-sniffed | `audio-upload` | 3 |
| R3 | Audio metadata (duration, format, size) | + codec, sample rate, channels, bit rate; on job, UI, JSON export | `audio-metadata` | 3 |
| R4 | Complete transcription | Full text, language, model; empty-speech case | `transcription-output` | 4, 5 |
| R5 | Timestamped segments | Ordered, non-overlapping, absolute seconds | `transcription-output` | 5 |
| R6 | Optional word-level timestamps | Opt-in flag; `words` list or `null` | `transcription-output` | 4, 5 |
| R7 | Short and long recordings | Normalize, 10-min overlapping chunks, merge with offsets | `long-audio-processing` | 5 |
| R8 | Processing status | queued / processing / completed / failed + stage + progress | `transcription-jobs` | 2, 5 |
| R9 | Meaningful errors | Stable codes, messages, `retryable`; error envelope | `transcription-jobs`, `http-api` | 1, 3, 5 |
| R10 | Downloadable results | TXT, JSON, SRT, VTT | `transcript-export` | 6 |
| R11 | Background processing (stack) | Celery + Redis, survives restarts, time limit | `transcription-jobs` | 5 |
| R12 | Retry scenarios | Automatic (transient) + user retry | `transcription-jobs` | 4, 7 |
| R13 | API documentation | Swagger `/docs`, OpenAPI with examples and error codes | `http-api` | 8 |
| R14 | User interface | Upload, live status, transcript, downloads, retry, recent jobs | `web-ui` | 9 |
| R15 | Testing | Unit, API, integration, live contract, smoke, manual checklist | (see 09) | every group |
| R16 | Docker setup | `docker compose up` runs everything | `deployment` | 1, 10 |
| R17 | Deployment | Public HTTPS URL | `deployment` | 10 |
| R18 | Temporary local file storage | Audio deleted after use; retention windows | `data-retention` | 7 |
| R19 | Job history | Recent jobs per browser | `web-ui` | 9 |
| R20 | Security as a product requirement | Untrusted input, safe files & commands, access by id, rate/resource limits, secrets, secure logging, headers, data minimization, dependency/image scans, hardened containers, security tests | `security` (+ `audio-upload`, `http-api`, `data-retention`, `deployment`) | 🔒 tasks in 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11 |

## 2.2 Functional areas

1. **Intake** – upload, validation, metadata (R1–R3).
2. **Processing** – background jobs, normalization, chunking, provider calls, retries (R7, R8, R11, R12).
3. **Results** – transcript model, timestamps, exports (R4–R6, R10).
4. **Interfaces** – REST API + docs, web UI (R13, R14, R19).
5. **Operations** – configuration, retention, health, Docker, deployment, tests (R15–R18).
6. **Security** – cross-cutting controls and their enforcement (R20; see [11-security.md](11-security.md)).

## 2.3 Non-functional requirements

| ID | Requirement | Target / rule |
|---|---|---|
| N1 | Upload response time | Accept/reject a 100 MB file in < 5 s on the server (excluding network transfer). |
| N2 | Status freshness | UI reflects status changes within 3 s. |
| N3 | Throughput | Bounded by provider free tier (≈ 2 h audio/hour). Worker concurrency 2. |
| N4 | Accuracy | Default model `whisper-large-v3` (lowest WER on Groq: 10.3 %). |
| N5 | Reliability | No job stuck in `processing` beyond the time limit; transient provider errors retried. |
| N6 | Security | All controls in spec `security`; practices, enforcement and checklists in [11-security.md](11-security.md). |
| N7 | Privacy | Audio deleted after completion (failed: 24 h); jobs purged after 7 days; disclosed in UI. |
| N8 | Observability | JSON logs with request id and job id; `/health`. |
| N9 | Maintainability | Typed Python, ruff-clean, layered modules, provider behind one interface, tests per module. |
| N10 | Accessibility | Keyboard usable, labelled controls, live status announcements, 360 px wide. |
| N11 | Portability | Only Docker required to run. |

## 2.4 Error code catalogue

| Code | HTTP | When | Retryable |
|---|---|---|---|
| `VALIDATION_ERROR` | 422 | Bad/missing request fields, unknown export format | – |
| `UNSUPPORTED_FORMAT` | 415 | Content is not a supported audio format | – |
| `NO_AUDIO_STREAM` | 422 | Container has no audio track | – |
| `EMPTY_FILE` | 422 | Zero bytes | – |
| `CORRUPT_AUDIO` | 422 | Cannot decode / zero or unknown duration | – |
| `FILE_TOO_LARGE` | 413 | Over size limit | – |
| `DURATION_TOO_LONG` | 422 | Over duration limit | – |
| `JOB_NOT_FOUND` | 404 | Unknown or purged job | – |
| `RATE_LIMITED` | 429 | Per-IP upload or request limit exceeded (`Retry-After` set) | – |
| `QUEUE_FULL` | 503 | Active-job cap reached (`Retry-After` set) | – |
| (method not allowed) | 405 | Undefined method on a defined path, e.g. listing jobs | – |
| `RESULT_NOT_READY` | 409 | Result/download before completion | – |
| `INVALID_JOB_STATE` | 409 | Action not allowed in current status | – |
| `RETRY_NOT_POSSIBLE` | 409 | Not retryable or audio deleted | – |
| `PROVIDER_RATE_LIMITED` | job error | Quota still exceeded after retries | yes |
| `PROVIDER_UNAVAILABLE` | job error | Provider 5xx / timeouts after retries | yes |
| `PROVIDER_REJECTED` | job error | Provider refused request (4xx) | no |
| `AUDIO_PROCESSING_FAILED` | job error | FFmpeg conversion failed | no |
| `DURATION_TOO_LONG` | job error | Decoded audio exceeds limit although header said otherwise | no |
| `PROCESSING_TIMEOUT` | job error | Attempt exceeded time limit / worker lost | yes |
| `INTERNAL_ERROR` | 500 / job error | Unexpected error | yes (job) |
