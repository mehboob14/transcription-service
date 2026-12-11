# 6. Assumptions, Defaults and Open Questions

Every default below is used by the specs and is configurable through the environment variable shown.
All recommended defaults were accepted by the product owner on 2026-12-09. The only open item is the
concrete hosting provider and domain for A-14.

## 6.1 Assumptions and recommended defaults

| ID | Question | Recommended default (env var) | Reasoning | Status |
|---|---|---|---|---|
| A-01 | Which audio formats? | MP3, WAV, M4A/AAC, FLAC, OGG (Vorbis/Opus), WEBM, MP4 audio track | Covers Groq's list plus common recorders; we normalize everything via FFmpeg anyway | Accepted 2026-12-09 |
| A-02 | Max upload size? | 100 MB (`MAX_UPLOAD_MB`) | Covers ~2 h of 96 kbps MP3; streamed with early abort; fine for a small VM | Accepted 2026-12-09 |
| A-03 | Max duration? | 120 min (`MAX_DURATION_MINUTES`) | Equals the free-tier hourly audio quota (7,200 s); longer files would mostly fail on quota | Accepted 2026-12-09 |
| A-04 | How to process long recordings? | Normalize to 16 kHz mono FLAC; 600 s chunks (`CHUNK_SECONDS`), 2 s overlap (`CHUNK_OVERLAP_SECONDS`), sequential | Groq free tier = 25 MB/request; Groq recommends FLAC and overlapping chunks; sequential fits 20 RPM | Decided |
| A-05 | Which model? | `whisper-large-v3` (`GROQ_MODEL`) | Most accurate on Groq (WER 10.3 % vs 12 % turbo); turbo is cheaper/faster | Accepted 2026-12-09 |
| A-06 | Language? | Auto-detect; optional ISO-639-1 hint | Hint improves accuracy and latency per Groq docs | Decided |
| A-07 | Audio retention? | Delete on completion; failed jobs' audio 24 h (`FAILED_AUDIO_RETENTION_HOURS`) | Privacy + disk; 24 h allows retry | Accepted 2026-12-09 |
| A-08 | Transcript/job retention? | 7 days (`JOB_RETENTION_DAYS`) | Enough for a demo and review; bounded storage | Accepted 2026-12-09 |
| A-09 | Transcription history / accounts? | No accounts. History = jobs created in this browser (job ids in `localStorage`). Job ids are random UUIDs (unguessable). No public "list all jobs" endpoint | A public list would expose other users' transcripts; accounts are out of scope | Accepted 2026-12-09 |
| A-10 | Download formats? | TXT, JSON, SRT, VTT | All derived from segments at no extra cost; SRT/VTT show timestamps are real | Decided |
| A-11 | Automatic retries? | 4 attempts per chunk (`PROVIDER_MAX_ATTEMPTS`), exponential backoff, honour `retry-after`, cap 60 s | Free-tier 429s are expected | Decided |
| A-12 | Processing time limit? | 60 min per attempt (`PROCESSING_TIMEOUT_MINUTES`) | 120 min audio ≈ 12 chunks; generous headroom for backoff | Decided |
| A-13 | Worker concurrency? | 2 (`WORKER_CONCURRENCY`) | Rate limits are per organization; more workers only cause more 429s | Decided |
| A-14 | Deployment target? | One small Linux VM with Docker Compose + Caddy (HTTPS) | Web and worker must share a disk; free PaaS tiers don't offer that | Approach accepted 2026-12-09; **provider & domain open** |
| A-15 | Authentication? | None for the assessment | Not requested; risk noted (quota abuse) | Accepted 2026-12-09 |
| A-16 | Silent audio? | Complete with empty transcript + `no_speech: true` | Not an error from the user's view | Decided |
| A-17 | Job store? | SQLite (WAL) on shared volume via SQLAlchemy | Durable, zero extra service, Postgres-ready | Decided |
| A-18 | Multi-track files? | First audio track only | Same as Groq behaviour | Decided |
| A-19 | Translation / diarization? | Not provided | Not requested | Decided |
| A-20 | Groq account tier | Free tier, one API key in env (`GROQ_API_KEY`) | Assessment context | Accepted 2026-12-09 |

### Security defaults (added 2026-12-09 with the security requirements)

| ID | Question | Default (env var) | Reasoning | Status |
|---|---|---|---|---|
| A-21 | Upload rate limit per IP | 10 / hour (`RATE_LIMIT_UPLOADS_PER_HOUR`) | Protects shared Groq quota; generous for a demo user | Accepted 2026-12-09 |
| A-22 | API request rate limit per IP | 120 / minute (`RATE_LIMIT_REQUESTS_PER_MINUTE`) | UI polls every 2 s (30/min) with headroom | Accepted 2026-12-09 |
| A-23 | Active-job cap | 20 queued + processing (`MAX_ACTIVE_JOBS`) | Bounds disk and queue; ≈ hours of provider quota anyway | Accepted 2026-12-09 |
| A-24 | Probe timeout | 15 s (`FFPROBE_TIMEOUT_SECONDS`) | Header probe takes < 1 s on valid files | Accepted 2026-12-09 |
| A-25 | Trusted proxy for client IP | Caddy container only (`FORWARDED_ALLOW_IPS`) | Prevents `X-Forwarded-For` spoofing | Accepted 2026-12-09 |
| A-26 | Access model | No auth; UUID v4 job id is the access key; no listing | Consistent with A-09/A-15 | Accepted 2026-12-09 |
| A-27 | CI platform | GitHub Actions (+ Dependabot) | Free for public repos; same commands via `make check` | Accepted 2026-12-09 |

## 6.2 Groq free-tier limitations (checked 2026-12-09 against console.groq.com docs)
- 25 MB max per uploaded file (100 MB on dev tier; larger via `url` parameter).
- Rate limits shown for both Whisper models: 20 RPM, 2,000 RPD, 7,200 audio-seconds/hour, 28,800
  audio-seconds/day, per organization. The docs page did not clearly label whether this table is free or
  developer tier → **verify on the account's limits page** (task 4.4).
- Minimum billed length 10 s.
- Timestamps require `response_format=verbose_json`; `timestamp_granularities[]` = `segment` and/or `word`
  (docs example text is inconsistent; live contract test confirms).
- 429 includes `retry-after` (seconds).
- Groq downsamples to 16 kHz mono internally; recommends FLAC for size reduction.

**Consequence:** ≈ 8 hours of audio per day across all users. A public demo could exhaust this; the UI
message for `PROVIDER_RATE_LIMITED` explains it.

## 6.3 Deployment limitations to account for
- Shared filesystem needed between web and worker → single host (A-14).
- FFmpeg must be in the image (~+80 MB).
- Reverse proxy body size must allow 100 MB uploads; request timeout ≥ upload time.
- VM disk: worst case ≈ concurrent uploads × 100 MB + intermediate FLAC; 10 GB is ample.
- No horizontal scaling without moving to object storage + Postgres (P2).

## 6.4 Open questions for the product owner
Resolved 2026-12-09: A-01…A-03, A-05, A-07, A-08, A-09, A-15, A-20, A-21…A-27 accepted as recommended
(free-tier Groq key for the demo).

Still open:
1. A-14 – which VM provider and (sub)domain to use, and who owns it (needed by task 10.3).

