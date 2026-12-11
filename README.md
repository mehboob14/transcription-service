# Audio Transcription Service

Upload an audio file, get the text back with a timestamp for every segment (and optionally every word).
Built for the Software Engineer Assessment: a small but complete pipeline with a web page, a REST API,
background processing, retries and downloads (TXT, JSON, SRT, VTT).

**Stack:** Python 3.12, FastAPI, Pydantic, SQLAlchemy + SQLite, Celery + Redis, FFmpeg/FFprobe,
Groq Whisper API (`whisper-large-v3`), Jinja2 pages, Docker Compose.

## Run it

You only need Docker and a free [Groq API key](https://console.groq.com/keys).

```
cp .env.example .env      # then put your key in GROQ_API_KEY
docker compose up -d
```

- Web page: http://localhost:8000
- API docs (Swagger): http://localhost:8000/docs
- Health check: http://localhost:8000/health

Only the worker container gets the Groq key. Stop with `docker compose down`.

## How it works

```
Browser / API client
        |  POST /api/v1/transcriptions (multipart)
        v
   FastAPI web  --- validate + probe (ffprobe) --> job row (SQLite) --> Redis queue
        ^                                                                  |
        | GET status / result / download                                   v
        +------------------------------------------------------  Celery worker
                                                                   1. ffmpeg -> mono 16 kHz FLAC
                                                                   2. cut into 10 min chunks (2 s overlap)
                                                                   3. Groq Whisper per chunk (with retries)
                                                                   4. merge chunks, fix timestamps, save
                                                                   5. delete the audio
```

### Key decisions

- **Hosted Whisper (Groq) instead of running a model.** Fast, accurate, free tier. It sits behind a small
  `Transcriber` interface (`app/provider.py`), so another provider is a one-class change and tests use a fake.
- **Formats:** the file's real content is checked with ffprobe (not the extension or MIME type). Everything
  accepted is converted to mono 16 kHz FLAC so the provider always gets the same kind of audio.
- **Long audio:** Groq limits each request to 25 MB, so audio is cut into 10 minute chunks with a 2 second
  overlap. Timestamps are shifted by each chunk's start, and in the overlap the text comes from one chunk
  only (cut at the midpoint), so nothing is repeated. If a chunk fails after its retries, the whole job
  fails rather than returning a half transcript. (`app/merge.py`, covered by property-style tests.)
- **Background jobs:** upload returns `202` and a job id immediately; a Celery worker does the slow part.
  Job states are `queued -> processing -> completed | failed`, and failed can go back to `queued` (retry).
  State changes are conditional updates in one place (`app/jobs.py`), so a job can't be processed twice.
- **Retries:** transient provider errors (429, 5xx, timeouts) are retried with exponential backoff and
  respect `retry-after`; invalid requests are not retried. A failed job shows a clear error and a Retry
  button that reuses the saved audio (kept 24 h). A crashed worker's job is redelivered, and an hourly
  cleanup fails jobs stuck too long.
- **Storage:** audio on a local volume under random names, job rows and transcripts in SQLite (WAL).
  Audio is deleted as soon as a job completes; jobs and transcripts are deleted after 7 days.
  Production idea: object storage with lifecycle rules + Postgres.
- **No accounts:** the unguessable job id is the access key; there is no endpoint that lists jobs. The web
  page remembers your recent jobs in the browser only.
- **Silence:** Whisper invents words ("you") on silent audio, so segments it rates as probably-not-speech
  are dropped and silent files finish with an empty transcript and `no_speech: true`.

### Security in short

Content-based file checks; sanitized filenames that never touch a file path; FFmpeg only runs from
`app/audio.py` (lint rule bans `subprocess` elsewhere), with argument lists, no shell, a timeout and
only the `file` protocol; per-IP rate limits and a cap on queued jobs; uniform error format with no
internals; security headers and a strict CSP; secrets only through settings and redacted from logs;
containers run as non-root with a read-only filesystem and no capabilities. Details: [docs/11-security.md](docs/11-security.md).

## API

| Method and path | What it does |
|---|---|
| `POST /api/v1/transcriptions` | Upload a file (`file`, optional `word_timestamps`, `language`). Returns `202` + job |
| `GET /api/v1/transcriptions/{id}` | Status, progress, metadata, error |
| `GET /api/v1/transcriptions/{id}/result` | Text, language, segments (and words) |
| `GET /api/v1/transcriptions/{id}/download?format=txt\|json\|srt\|vtt` | Download |
| `POST /api/v1/transcriptions/{id}/retry` | Retry a failed job |
| `GET /health` | Database and queue check |

```
curl -F "file=@samples/jfk.mp3" -F word_timestamps=true http://localhost:8000/api/v1/transcriptions
curl http://localhost:8000/api/v1/transcriptions/<id>
curl http://localhost:8000/api/v1/transcriptions/<id>/result
curl -OJ "http://localhost:8000/api/v1/transcriptions/<id>/download?format=srt"
```

Errors always look like `{"error": {"code": "UNSUPPORTED_FORMAT", "message": "...", "details": null}}`.
Limits (all in `.env.example`): 100 MB, 120 minutes, 10 uploads per hour per IP.

## Tests

Tests need ffmpeg, so they run in the test container:

```
docker compose --profile test run --rm --build test          # full suite
docker compose --profile live run --rm live                  # real Groq call (needs key + samples/)
```

`ruff check .` for lint (includes security rules). The suite covers uploads (including malicious files),
probing, chunking and merging, the provider (mock transport), the pipeline, retries, cleanup, exports,
OpenAPI, and the web pages (XSS escaping).

## Limits and next steps

- Single server: SQLite and a local volume. Scale-out needs Postgres and object storage.
- IP-based rate limits can be dodged with many IPs; there are no user accounts or API keys.
- Free Groq tier has request and audio-seconds quotas; big batches will be slowed by retries.
- Not done yet: public deployment (a Caddy/HTTPS production profile), webhooks, speaker labels.

## Project docs

The planning documents live in [docs/](docs/) (requirements, architecture, testing, acceptance criteria,
security) and the OpenSpec change with specs, design and tasks is in
[openspec/changes/build-audio-transcription-service/](openspec/changes/build-audio-transcription-service/).
