# 10. Acceptance Criteria and Demo Checklist

The detailed acceptance criteria are the `#### Scenario` blocks in each spec (≈ 60 scenarios). This page
is the condensed, demonstrable checklist used for the final review (task 11.2). Tick each item against
the **public deployment**.

| # | Criterion | How to demonstrate | Spec | ✓ |
|---|---|---|---|---|
| AC-01 | Upload a short MP3 in the UI; job completes; transcript shown with segment times | 1-min sample | `audio-upload`, `transcription-output`, `web-ui` | ☐ |
| AC-02 | Metadata shows duration, format, size (+ codec, rate, channels, bit rate) | Job page and status JSON | `audio-metadata` | ☐ |
| AC-03 | Status visibly moves queued → processing → completed without reload | Watch job page | `transcription-jobs`, `web-ui` | ☐ |
| AC-04 | Word-level timestamps when the checkbox is set; `words: null` when not | Two uploads, compare JSON | `transcription-output` | ☐ |
| AC-05 | > 30-min recording completes; progress shows chunks; timestamps beyond 30:00 correct; no duplicated boundary text | 45-min sample | `long-audio-processing` | ☐ |
| AC-06 | WAV, M4A, FLAC, OGG, WEBM, MP4 each accepted | One file each (API) | `audio-upload` | ☐ |
| AC-07 | `.txt`/PDF rejected with `UNSUPPORTED_FORMAT` and list of formats | UI and API | `audio-upload` | ☐ |
| AC-08 | Oversized and over-long files rejected with `FILE_TOO_LARGE` / `DURATION_TOO_LONG` | API | `audio-upload` | ☐ |
| AC-09 | Empty and corrupt files rejected | API | `audio-upload` | ☐ |
| AC-10 | Downloads TXT, JSON, SRT, VTT with correct names; SRT/VTT play in VLC | Download all four | `transcript-export` | ☐ |
| AC-11 | Failed job shows meaningful message and Retry; retry completes | Live: disconnect the worker from the network (`docker network disconnect`) during a job → `PROVIDER_UNAVAILABLE`; reconnect, click Retry. Also covered by the pipeline integration test | `transcription-jobs` | ☐ |
| AC-12 | Result before completion → `RESULT_NOT_READY` | API | `transcription-output` | ☐ |
| AC-13 | `/docs` lists all endpoints with examples; upload works from Swagger | Browser | `http-api` | ☐ |
| AC-14 | All errors use the envelope; `X-Request-ID` returned | curl | `http-api` | ☐ |
| AC-15 | `/health` returns 200 | curl | `http-api` | ☐ |
| AC-16 | Recent jobs listed after reopening the browser | UI | `web-ui` | ☐ |
| AC-17 | Keyboard-only upload works; usable at 360 px | Manual | `web-ui` | ☐ |
| AC-18 | Audio files gone after completion | `docker compose exec` + `ls` | `data-retention` | ☐ |
| AC-19 | Fresh clone → `docker compose up` → working stack | Clean machine | `deployment` | ☐ |
| AC-20 | Public HTTPS URL in README works | Browser | `deployment` | ☐ |
| AC-21 | Test suite and lint green | `pytest`, `ruff` | – | ☐ |
| AC-22 | Smoke test passes against public URL | `scripts/smoke_test.sh` | `deployment` | ☐ |
| AC-23 | Final security checklist S-01…S-12 complete | [11-security.md §7](11-security.md) | `security` | ☐ |

## Manual verification log (implementation)
- 2026-12-09, compose stack with a dummy `GROQ_API_KEY` (no real transcription): browser upload of a 2 s WAV named
  `<img src=x onerror=alert(1)>.wav` created a job and navigated to its page; the name rendered as literal text;
  the page flipped to `Failed` by itself (live polling, provider rejected the dummy key); the home page listed the
  job. An unsupported `.txt` showed the `UNSUPPORTED_FORMAT` message on the form with the chosen language kept.
  The job page fits a 360 px viewport. Not yet done: a real keyboard-only walkthrough and a Swagger "Try it out"
  file upload (tasks 9.5 and 8.2).
