# 7. High-Level Architecture

Decisions and their rationale/alternatives: [design.md](../openspec/changes/build-audio-transcription-service/design.md).

## 7.1 Components

```mermaid
flowchart TB
    B[Browser UI / API client] -->|HTTPS| C[Caddy reverse proxy<br/>prod only]
    C --> W[web: FastAPI + Uvicorn<br/>API, Swagger, Jinja2 UI]
    W -->|enqueue job id| R[(Redis<br/>Celery broker)]
    R --> K[worker: Celery<br/>pipeline + hourly cleanup]
    W <--> D[(data volume<br/>SQLite app.db<br/>uploads/ tmp/)]
    K <--> D
    W -.ffprobe.-> F[FFmpeg / FFprobe<br/>in image]
    K -.ffmpeg.-> F
    K -->|HTTPS| G[Groq API<br/>Whisper large-v3]
```

| Component | Tech | Role |
|---|---|---|
| web | Python 3.12, FastAPI, Pydantic v2, Jinja2 | Upload + validation + metadata, job status, results, downloads, retry, Swagger, UI, health |
| worker | Celery (same image) | Normalize, chunk, transcribe, merge, store; cleanup schedule |
| redis | Redis 7 | Message broker only (state lives in SQLite) |
| data volume | SQLite (WAL) + filesystem | Jobs, transcripts, retained audio, temp chunks |
| caddy | Caddy 2 (prod profile) | TLS certificates, reverse proxy, body size limit |
| Groq | External API | Speech-to-text |

## 7.2 Processing pipeline

```mermaid
flowchart LR
    A[uploads/uuid] --> N[normalize<br/>16 kHz mono FLAC]
    N --> P{duration ><br/>600 s?}
    P -- no --> T1[transcribe 1 request]
    P -- yes --> S[cut 600 s chunks<br/>2 s overlap]
    S --> T[transcribe each chunk<br/>retry 429/5xx]
    T1 --> M[merge: offsets,<br/>midpoint overlap rule]
    T --> M
    M --> St[store transcript JSON<br/>status completed]
    St --> X[delete audio + temp]
```

## 7.3 API surface

| Method & path | Purpose | Success | Main errors |
|---|---|---|---|
| `POST /api/v1/transcriptions` | Upload (file, word_timestamps, language) | 202 job | 413, 415, 422 |
| `GET /api/v1/transcriptions/{id}` | Status, progress, metadata, error | 200 job | 404 |
| `GET /api/v1/transcriptions/{id}/result` | Transcript JSON | 200 | 404, 409 |
| `GET /api/v1/transcriptions/{id}/download?format=txt\|json\|srt\|vtt` | Export file | 200 attachment | 404, 409, 422 |
| `POST /api/v1/transcriptions/{id}/retry` | Retry a failed job | 202 job | 404, 409 |
| `GET /health` | Liveness + dependencies | 200 | 503 |
| `GET /docs`, `/openapi.json` | API documentation | 200 | – |
| `GET /`, `GET /jobs/{id}` | UI pages | 200 | 404 page |

## 7.4 Data model (job)

```
Job
  id               UUID (string)
  status           queued | processing | completed | failed
  stage            preparing | transcribing | finalizing | null
  chunks_completed, chunks_total, percent
  options          {word_timestamps: bool, language: str|null}
  original_filename, stored_path (null after deletion)
  metadata         {size_bytes, format, codec, duration_seconds, sample_rate, channels, bit_rate}
  error            {code, message, retryable} | null
  attempt          int (starts at 1)
  transcript       {text, language, model, duration, no_speech, segments[{id,start,end,text}], words[{word,start,end}]|null} | null
  created_at, started_at, completed_at, failed_at
```

## 7.5 Cross-cutting concerns
- **Security:** see [11-security.md](11-security.md) and design D14–D16. Trust boundaries: browser → Caddy
  (TLS, body limit) → web (validation, rate limits, headers) → data volume / Redis (internal only) → worker
  (media tools confined to local files, only holder of the Groq key) → Groq (HTTPS). Only Caddy is exposed.
- **Reliability:** `acks_late` + reject on worker loss; soft time limit; stuck-job sweep; conditional status updates.
- **Observability:** JSON logs with `request_id` and `job_id`; `/health`.
- **Configuration:** `pydantic-settings`; `.env.example` documents every variable (see docs/06).
