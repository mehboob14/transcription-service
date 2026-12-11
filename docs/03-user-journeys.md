# 3. User Journeys and Workflows

## 3.1 Main journey (happy path)

| Step | User sees / does | System does | Spec |
|---|---|---|---|
| 1 | Opens the app; sees upload form, formats, limits, retention notice, recent jobs | Serves home page | `web-ui` |
| 2 | Picks a file, optional language, optional word timestamps; submits | Streams file to disk, enforcing the size cap | `audio-upload` |
| 3 | Upload progress bar | Probes content: format, audio stream, duration, integrity | `audio-upload` |
| 4 | – | Extracts metadata | `audio-metadata` |
| 5 | Redirected to job page, status **Queued** | Creates job, enqueues task, returns 202 | `transcription-jobs` |
| 6 | Status **Processing**: "Preparing audio", then "Transcribing 2 / 5", progress bar | Worker normalizes and chunks audio, calls provider per chunk, updates progress | `transcription-jobs`, `long-audio-processing` |
| 7 | – | Merges chunk results, fixes timestamps, stores transcript, deletes audio | `long-audio-processing`, `data-retention` |
| 8 | Status **Completed**; transcript shown as timestamped segments (word timings on hover if requested) | Serves result | `transcription-output`, `web-ui` |
| 9 | Clicks TXT / JSON / SRT / VTT | Generates the file as an attachment | `transcript-export` |
| 10 | Later returns to home page; job listed under "Recent jobs" | Looks up stored job ids | `web-ui` |

```mermaid
sequenceDiagram
    actor U as User
    participant W as Web/API
    participant Q as Redis queue
    participant K as Worker
    participant G as Groq Whisper
    U->>W: POST /api/v1/transcriptions (file, options)
    W->>W: stream to disk, size cap, ffprobe, metadata
    W->>Q: enqueue job id
    W-->>U: 202 {id, status: queued, metadata}
    K->>Q: take job
    K->>K: processing / preparing: ffmpeg → 16 kHz mono FLAC, plan chunks
    loop each chunk
        K->>G: transcribe chunk (verbose_json)
        G-->>K: segments (+ words)
        K->>K: update progress
    end
    K->>K: merge, store transcript, delete audio, completed
    loop every 2 s until final
        U->>W: GET /api/v1/transcriptions/{id}
        W-->>U: status, progress
    end
    U->>W: GET …/result, GET …/download?format=srt
```

## 3.2 Job status state machine

```mermaid
stateDiagram-v2
    [*] --> queued: valid upload
    queued --> processing: worker picks up
    queued --> failed: cannot start (e.g. stuck/expired)
    processing --> completed: transcript stored
    processing --> failed: error after retries / timeout
    failed --> queued: user retry (retryable + audio retained)
    completed --> [*]
```

## 3.3 Alternative journeys

### A1. Unsupported or invalid file
User uploads a `.docx`, a video without sound, an empty file, a damaged MP3, a 150 MB file or a 3-hour
recording → upload is rejected **before** any job exists, with a specific code (`UNSUPPORTED_FORMAT`,
`NO_AUDIO_STREAM`, `EMPTY_FILE`, `CORRUPT_AUDIO`, `FILE_TOO_LARGE`, `DURATION_TOO_LONG`) and a message saying
what is accepted. The UI shows the message on the form and keeps the user's options. No file is kept.

### A2. Long recording (e.g. 45 minutes)
Same as main journey, but the job shows "Transcribing 1 / 5 … 5 / 5". Processing takes several minutes;
the user can leave and come back via "Recent jobs". The transcript is one continuous document with
timestamps past 45:00 and correct `HH:MM:SS` in subtitles.

### A3. Provider rate limit or outage (transient)
A chunk gets HTTP 429 or 5xx → the worker waits (respecting `retry-after`) and retries up to 4 times; the
user still sees **Processing**. If it eventually succeeds, nothing else is visible. If not, the job becomes
**Failed** with `PROVIDER_RATE_LIMITED` / `PROVIDER_UNAVAILABLE`, a message such as "The transcription
service is busy. Please retry in a few minutes.", and a **Retry** button.

### A4. User retry
User clicks **Retry** (or `POST …/retry`) on a retryable failure within 24 h → job goes back to **Queued**
with `attempt` 2, using the stored audio; the page resumes live status. After 24 h, or for a non-retryable
error, retry returns `RETRY_NOT_POSSIBLE` and the UI suggests uploading again.

### A5. Processing failure that retry cannot fix
FFmpeg cannot convert the audio, or the provider rejects it (4xx) → **Failed**, `retryable` false, message
suggests re-encoding/uploading a different file. No Retry button.

### A6. Worker crash or timeout
A worker dies mid-job → the task is redelivered to another worker (or the same after restart). If the job
still exceeds the 60-minute limit, it becomes **Failed** `PROCESSING_TIMEOUT`, retryable.

### A7. Silent recording
Job completes with empty transcript and a "No speech detected" notice; downloads still work (empty/headers only).

### A8. Results requested too early / job expired
`GET …/result` or download while not completed → `RESULT_NOT_READY` with current status. Job older than
7 days → `JOB_NOT_FOUND`; the UI removes it from "Recent jobs".

### A9. API-only client
Developer reads `/docs`, `POST`s the file with curl, polls status, fetches JSON. Same rules and errors as UI.
