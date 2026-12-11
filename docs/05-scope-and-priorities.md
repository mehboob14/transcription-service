# 5. Scope and Priorities

## P0 – Core (required to satisfy the assessment)
- Upload one audio file via UI and API; supported formats; size and duration limits; content validation.
- Audio metadata: duration, format, file size (+ codec, sample rate, channels, bit rate).
- Background transcription with Celery + Redis via Groq Whisper.
- Complete transcript, timestamped segments, optional word timestamps.
- Long audio: normalization, overlapping chunks, timestamp-correct merge.
- Status `queued / processing / completed / failed` and status endpoint.
- Meaningful errors: error envelope and catalogue (docs/02 §2.4).
- Downloads: TXT, JSON, SRT, VTT.
- Swagger / OpenAPI docs.
- Simple template-based UI covering the main journey.
- Automated tests (unit, API, pipeline with fake provider).
- Dockerfile + `docker compose up`.
- Public deployment (if feasible – see A-14).
- Security controls in spec `security`: input/file/command safety, access by unguessable id, per-IP
  rate limits and active-job cap, secrets handling, secure logging, response headers, data minimization,
  hardened containers, security tests, CI scans (ruff security rules, pip-audit, gitleaks, trivy).

## P1 – Supporting (makes it usable and reliable)
- Progress (stage, chunks done/total, percent).
- Automatic retry of transient provider errors with `retry-after`.
- User retry of failed jobs.
- Processing time limit and stuck-job sweep.
- Retention and cleanup (audio, jobs).
- Recent jobs list in the browser.
- `/health`, request ids, JSON logs.
- Live contract test against Groq; smoke test script; README.
- Accessibility basics.

## P2 – Optional improvements (not in the initial submission)
- Silence-aligned chunk boundaries.
- Parallel chunk processing (needs paid tier).
- API keys / user accounts and server-side history (per-IP rate limiting is core).
- Upload malware scanning, WAF, encryption at rest, external penetration test.
- Cancel / delete a job from UI and API.
- Speaker diarization, translation, summaries, search in transcript.
- Transcript editing in the UI.
- Upload by URL, drag-and-drop multiple files, batch jobs.
- Object storage (S3) and PostgreSQL for multi-host deployment; Alembic migrations.
- Webhook callbacks on completion.
- Metrics (Prometheus) and Flower dashboard.
- DOCX/PDF exports.

## Out of scope
Real-time/streaming transcription, mobile apps, payments, self-hosted Whisper models.

## Prioritised delivery order
Foundation → Job store → Intake → Provider → Pipeline/long audio → Results/exports → Retry/retention →
API docs → UI → Deployment → Final check. Details and dependencies: [08-implementation-plan.md](08-implementation-plan.md).
