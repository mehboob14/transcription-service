# 1. Product Overview

## What it is
A web service that turns an uploaded audio recording into an accurate, timestamped transcript.
A user uploads a file, watches the job progress, reads the transcript with timestamps, and downloads it
as TXT, JSON, SRT or WebVTT. The same features are available through a documented REST API.

## Who uses it
| User | Goal | Uses |
|---|---|---|
| **End user** (journalist, student, podcaster, researcher) | Get a readable transcript or subtitles of a recording | Web UI |
| **Developer / integrator** | Automate transcription from another system | REST API + Swagger docs |
| **Assessment reviewer** | Verify the requirements are met and the code is sound | Public deployment, `/docs`, repository, tests |
| **Operator** (us) | Run, configure and deploy the service | Docker Compose, env config, `/health`, logs |

## What a user can do
1. Upload one audio file (MP3, WAV, M4A/AAC, FLAC, OGG, WEBM, MP4) up to 100 MB / 120 minutes.
2. Optionally choose the spoken language and ask for word-level timestamps.
3. See immediately if the file is rejected and why.
4. See the audio metadata: duration, format, codec, sample rate, channels, bit rate, file size.
5. Follow the job status: `queued → processing → completed | failed`, with progress for long files.
6. Read the full transcript as timestamped segments (and word timings if requested).
7. Download the result as TXT, JSON, SRT or VTT.
8. Understand failures and retry them when retrying can help.
9. Find recent jobs again from the same browser.

## What the user receives when processing completes
- Full transcript text and detected (or chosen) language.
- Ordered, non-overlapping segments with start/end times in seconds from the start of the recording.
- Optional word list with start/end times.
- Audio metadata and the model used.
- Four download formats.

## How it works in one paragraph
The web/API process validates the upload (type, size, duration, integrity) with FFprobe and creates a job.
A Celery worker, fed through Redis, normalizes the audio with FFmpeg to 16 kHz mono FLAC, splits long
recordings into overlapping 10-minute chunks (the Groq free tier accepts at most 25 MB per request), sends
each chunk to Groq Whisper, merges the chunk results into one transcript with corrected timestamps, stores
it, and deletes the audio. The UI polls the job until it finishes.

## What the final product must demonstrate
See [10-acceptance-criteria.md](10-acceptance-criteria.md) for the checklist. In short: end-to-end
transcription of short and long (> 30 min) recordings, timestamps (segment and word), metadata, live
status, meaningful errors, retry, all four downloads, Swagger docs, a test suite, `docker compose up`, and a
public URL.

## Glossary
| Term | Meaning |
|---|---|
| Job | One transcription request for one uploaded file, with a status. |
| Attempt | One processing run of a job; retry starts a new attempt. |
| Segment | A phrase/sentence of the transcript with start and end time. |
| Chunk | A piece (≤ 10 min) of a long recording sent to the provider in one request. |
| Overlap | Seconds shared by consecutive chunks so boundary speech is not lost. |
| Provider | The external speech-to-text API (Groq, Whisper models). |
