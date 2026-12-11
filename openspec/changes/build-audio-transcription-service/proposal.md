# Proposal: Build the Audio Transcription Service

## Why

The assessment asks for a service where a user uploads an audio file and gets back an accurate,
timestamped transcript they can trust and download. Nothing exists yet; this change defines the
whole first release so it can be built, tested and deployed against one agreed contract.

## What Changes

- New HTTP API (versioned under `/api/v1`) to upload audio, check job status, fetch results,
  download exports, and retry failed jobs. Documented with Swagger / OpenAPI.
- Upload validation: supported formats, size and duration limits, corrupt/empty file detection,
  all rejected synchronously with a clear error code before any job is created.
- Audio metadata (duration, container format, codec, sample rate, channels, bit rate, file size)
  extracted at upload and shown with the job.
- Asynchronous transcription jobs with statuses `queued → processing → completed | failed`,
  progress reporting, automatic retry of transient provider errors, and user-triggered retry.
- Transcripts with full text, detected language, timestamped segments and, when requested,
  word-level timestamps.
- Long-audio handling: audio is normalized and split into chunks small enough for the provider;
  chunk results are merged into one transcript with continuous, correct timestamps.
- Downloads in TXT, JSON, SRT and WebVTT.
- A simple server-rendered web UI: upload, live status, transcript view, downloads, recent jobs.
- Data retention: uploaded audio deleted after it is no longer needed; jobs and transcripts
  purged after a retention window.
- Docker Compose stack (web, worker, Redis) runnable with one command, a health endpoint, and a
  public deployment.
- Security as a product requirement: untrusted-input validation, safe file and command handling, job
  access by unguessable id only, rate limits and resource caps, secrets management, secure logging,
  response hardening, data minimization, dependency/image scanning, hardened containers, and security
  checks that fail the build.

## Capabilities

### New Capabilities

- `audio-upload`: accepting an audio file and validating type, size, duration and integrity.
- `audio-metadata`: extracting and exposing technical metadata of an uploaded file.
- `transcription-jobs`: job lifecycle, statuses, progress, background processing, failures and retries.
- `transcription-output`: transcript content: text, language, segments, optional word timestamps.
- `long-audio-processing`: chunked processing of long recordings and timestamp-correct merging.
- `transcript-export`: downloadable transcript formats (TXT, JSON, SRT, VTT).
- `http-api`: API conventions: versioning, error envelope, OpenAPI documentation, health check.
- `web-ui`: template-based user interface covering the full user journey.
- `data-retention`: lifetime and cleanup of audio files, jobs and transcripts.
- `deployment`: containerized runtime, configuration and public availability.
- `security`: cross-cutting security controls and how they are verified on every build.

### Modified Capabilities

None (greenfield project).

## Impact

- New codebase (Python/FastAPI app, Celery worker, templates, tests, Dockerfile, compose file).
- External dependency on the Groq speech-to-text API; free-tier limits (25 MB per request,
  20 requests/min, 7,200 audio-seconds/hour) shape the chunking and retry design.
- Runtime dependencies: FFmpeg/FFprobe binaries, Redis.
- Requires a `GROQ_API_KEY` secret in every environment that processes jobs.
- Product documentation in `docs/` is the companion to these specs; security practices and the final
  security checklist are in `docs/11-security.md`.
- Build tooling: CI workflow running lint with security rules, tests, dependency, secret and image scans.
