# 11. Security Requirements and Secure Coding Practices

Security is a product requirement. The normative requirements are in
[`specs/security/spec.md`](../openspec/changes/build-audio-transcription-service/specs/security/spec.md)
(plus security-relevant requirements in `audio-upload`, `http-api`, `data-retention`, `deployment`).
Implementation decisions are in design.md **D14–D16**. This page explains the practices, how each one is
**enforced** (not just recommended), and the checklists used in reviews and at final acceptance.

## 1. Principles
1. **Every client value is untrusted**: filename, extension, MIME type, headers, form fields, file bytes and
   tags inside the file.
2. **One chokepoint per risky operation**: process execution only in `app/audio.py`, filesystem access only
   through `app/storage.py`, configuration and secrets only through `app/config.py`, response headers only in
   `app/security.py`. Chokepoints are guarded by lint rules and tests.
3. **Deny by default**: allow-lists for formats, ids, export formats, request-id characters; no CORS, no
   listing endpoints, no served storage.
4. **Least privilege & least data**: non-root, read-only containers; only the worker holds the API key; we
   keep only what the product needs, for as short as it needs it.
5. **Fail safely**: errors map to fixed, safe messages; partial work is cleaned up in `finally` blocks.
6. **Proportionate**: no WAF, gateway, vault or auth service; practical controls verifiable within the assessment.

## 2. Threat model (summary)

| Asset | Threat | Entry point | Main controls (spec requirement) |
|---|---|---|---|
| Server / host | Command injection, RCE via crafted media, path traversal | Upload | Safe command execution; Media tools read only the stored local file; Storage confinement; Container hardening |
| Internal network / cloud metadata | SSRF via playlist / concat media | Upload | Media tools read only the stored local file |
| Groq API key / quota | Key leak; quota exhaustion | Logs, errors, frontend; repeated uploads | Secrets management; Request rate limiting; Bounded processing resources |
| Users' audio & transcripts | Unauthorized reading, enumeration, over-retention | Job endpoints, disk | Access control for jobs; Data minimization; data-retention spec |
| Availability | Huge/long/slow files, flooding, hung tools | Upload, all endpoints | Size/duration limits; rate limits; active-job cap; timeouts; worker concurrency |
| Users' browsers | XSS via transcript/filename/tags; header injection; clickjacking | UI, downloads | Filename sanitized; output escaping; HTTP response hardening |
| Supply chain | Vulnerable dependency or base image | Build | Dependency and image security; Security checks run on every build |

## 3. Practices by area — what we do, how it is enforced, how it is verified

### 3.1 Input validation
- **Do:** Pydantic models for every request; `UUID` path params; typed `Form` fields; language must match
  `^[a-z]{2}$`; export format is an `Enum`; request-id allow-list `[A-Za-z0-9_-]{1,64}`.
  File format decided only by ffprobe's container/codec names against an allow-list; filename, extension
  and `Content-Type` are ignored for decisions. Embedded tags are never read into the job.
- **Enforced by:** schemas on every route (FastAPI rejects anything else with `VALIDATION_ERROR`);
  allow-list constant defined once in `audio.py`.
- **Verified by:** `tests/security/test_input_validation.py` (lying MIME, renamed ZIP/PNG/PDF, malformed id,
  bad language, unknown format, oversized request id).

### 3.2 File handling
- **Do:** stream uploads to `storage.upload_path(job_id)`; size counted while streaming, abort at limit;
  names are server UUIDs; every path resolved and checked with `is_relative_to(DATA_DIR)`; umask `077`
  (files 0600, dirs 0700); never set execute bits; temp files in per-attempt dirs removed in `finally`;
  `DATA_DIR` never mounted as static files; original filename sanitized (`sanitize_filename`) and used only
  for display/download names.
- **Enforced by:** `storage.py` is the only module that builds data paths (review checkpoint item); no
  `StaticFiles` for data (test); read-only container root FS means writes outside the volume fail.
- **Verified by:** `test_storage.py` (traversal strings, absolute paths, NUL/CRLF, symlink escape),
  `test_file_exposure.py` (guessed storage URLs → 404), "rejected uploads leave no files" (task 3.6).

### 3.3 API security and access control
- **Do:** no accounts (A-15); job id = UUID v4 (122 random bits) is the access capability; no list/search/
  delete endpoints; only state-changing call is retry, guarded by the state machine; identical 404 for
  unknown/purged ids; 405 for undefined methods; no CORS; security headers on every response; rate limits.
- **Enforced by:** the endpoint list in the `http-api` spec is the allow-list — new endpoints require a spec
  change; OpenAPI walk test fails if an undocumented operation appears.
- **Verified by:** `test_access_control.py` (405s, identical 404s, no listing), `test_headers.py`,
  `test_rate_limit.py`.

### 3.4 Secrets management
- **Do:** `GROQ_API_KEY` from env only; `SecretStr` in settings (masked in repr); `.env` git- and
  docker-ignored; `.env.example` placeholders only; only the worker container receives the key; provider
  errors mapped to fixed messages (never echo provider text); log redaction filter as a second net;
  `.env` on the server mode 600.
- **Enforced by:** gitleaks in CI and `make check`; compose file review (key only under `worker`).
- **Verified by:** `test_secrets.py` (repr masking, redaction, provider-error echo, OpenAPI/HTML contain no
  key, web container env has no key — checked in smoke test).

### 3.5 Command execution (FFmpeg / FFprobe)
- **Do:** `subprocess.run([ABS_PATH, ...], shell=False, stdin=DEVNULL, capture_output=True, timeout=…,
  check=False)`; arguments are constants, server-generated paths and validated numbers only; `-nostdin`,
  `-protocol_whitelist file`; allow-list checked on probe output **before** any ffmpeg run; `-t` cap on
  decode; non-zero exit/timeout → mapped error code; stderr kept for server logs only (truncated).
- **Enforced by:** ruff `S602/S604/S605/S607` (shell use, partial paths) and `TID251` banning `subprocess`,
  `os.system`, `os.popen` in every module except `app/audio.py`; CI fails on violation.
- **Verified by:** `test_command_safety.py` (metacharacter filenames create no side effects; playlist/concat
  fixtures rejected with no outbound connection — test runs with network disabled; probe timeout).

### 3.6 Data protection
- **Do:** collect only audio, options, sanitized filename, technical metadata, transcript; no IPs, headers
  or tags persisted (IP lives only in Redis rate-limit keys with TTL = window); audio deleted on completion,
  failed audio after 24 h, jobs after 7 days; retention disclosed in UI and docs; transcripts only via
  job-id endpoints; HTTPS in production.
- **Enforced by:** job schema has no such columns (test 2.1); cleanup task scheduled hourly.
- **Verified by:** `test_data_minimization.py`, `data-retention` scenario tests.

### 3.7 Resource protection

| Control | Default | Setting |
|---|---|---|
| Upload size | 100 MB, enforced while streaming; proxy body limit slightly above | `MAX_UPLOAD_MB` |
| Audio duration | 120 min by header **and** by decode (`-t`) | `MAX_DURATION_MINUTES` |
| Probe timeout | 15 s | `FFPROBE_TIMEOUT_SECONDS` |
| Processing time per attempt | 60 min | `PROCESSING_TIMEOUT_MINUTES` |
| Concurrent worker jobs | 2 | `WORKER_CONCURRENCY` |
| Active jobs (queued + processing) | 20 → 503 `QUEUE_FULL` | `MAX_ACTIVE_JOBS` |
| Uploads per IP | 10 / hour → 429 `RATE_LIMITED` | `RATE_LIMIT_UPLOADS_PER_HOUR` |
| API requests per IP | 120 / minute → 429 | `RATE_LIMIT_REQUESTS_PER_MINUTE` |
| Container memory / CPU | web 512 MB / 1 CPU; worker 1 GB / 1 CPU | compose |
| Provider calls | sequential per job, 4 attempts, backoff ≤ 60 s | `PROVIDER_MAX_ATTEMPTS` |

- **Verified by:** `test_limits.py` (413 mid-stream, 429 with `Retry-After`, 503 queue full, understated
  duration, probe timeout).

### 3.8 Error handling and logging
- **Do:** error envelope everywhere; fixed messages; unhandled → 500 `INTERNAL_ERROR` with request id only;
  stack traces to server logs only; JSON log lines (encoding prevents line forging); never log secrets,
  audio, transcript text, original filenames or bodies; log security events (rejection codes, 429/503,
  retries, unexpected errors) with request/job id.
- **Enforced by:** single exception-handler set in `errors.py`; logging configured once; redaction filter.
- **Verified by:** `test_errors_and_logging.py` (500 body has no trace/paths; caplog assertions for
  forbidden content; forged request id).

### 3.9 Dependency security
- **Do:** few, maintained dependencies (each must have a release in the last 12 months); versions pinned in
  `requirements.lock`; base image pinned; Dependabot weekly; exceptions documented with reason + review date.
- **Enforced by:** `pip-audit` (fails on fixable vulns) and `trivy image --severity HIGH,CRITICAL
  --ignore-unfixed` in CI and `make check`.
- **Verified by:** green CI; deliberately adding a known-vulnerable version locally makes `pip-audit` fail
  (one-time check, task 1.6/1.7).

### 3.10 Container security
- **Do:** multi-stage, slim pinned base; runtime has no compilers; user UID 10001; `read_only: true`,
  `tmpfs: /tmp`, writable data volume only; `cap_drop: [ALL]`; `no-new-privileges`; memory/CPU limits;
  healthchecks; Redis internal only, never `ports:`; in prod only Caddy publishes 80/443; secrets not baked
  into images (`.dockerignore`).
- **Enforced by:** compose file + trivy (image vulns and misconfig); review checkpoint.
- **Verified by:** smoke test (`id -u` ≠ 0, write to `/app` fails), external port check of 6379/8000 (task 10.3).

### 3.11 Security testing
All automated security tests live in `tests/security/` and run in the default suite on every build.

| Test file | Covers (spec `security` requirement / other spec) |
|---|---|
| `test_input_validation.py` | Untrusted input; lying MIME/extension; renamed non-audio; malformed ids; bad options |
| `test_malicious_uploads.py` | Playlist/concat SSRF media, ZIP/PNG/PDF disguised as audio, corrupt/truncated, empty, video-only, understated duration |
| `test_storage.py` | Path traversal, absolute paths, NUL/CRLF, symlink escape, permissions 0600/0700 |
| `test_file_exposure.py` | Guessed storage/static URLs never return stored files |
| `test_command_safety.py` | Shell metacharacters in filenames; no network access by media tools; probe timeout |
| `test_access_control.py` | No listing (405), undefined methods (405), identical 404s, retry state guards |
| `test_rate_limit.py` | Upload and request limits, `Retry-After`, spoofed `X-Forwarded-For`, health exempt, queue full |
| `test_limits.py` | Oversized file aborted mid-stream with nothing stored; duration limit |
| `test_secrets.py` | `SecretStr` masking, log redaction, provider error echo, key absent from OpenAPI/HTML/responses |
| `test_headers.py` | CSP, nosniff, frame-ancestors, referrer policy, no CORS, download disposition encoding / header injection |
| `test_xss.py` | Transcript, filename and tags rendered escaped in pages |
| `test_errors_and_logging.py` | No stack traces/paths in responses; forbidden content absent from logs; forged log lines |
| `test_data_minimization.py` | No IPs/headers/tags persisted; files deleted per retention |

Plus: ruff security rules, gitleaks, pip-audit, trivy (CI), and the external checks in §7.

## 4. Enforcement summary

| Expectation | Mechanism |
|---|---|
| Consistent validation and security rules | Pydantic schemas + allow-list constants; error catalogue (docs/02 §2.4); `openspec/config.yaml` conventions |
| Reusable secure file handling | `app/storage.py` (paths, permissions, deletion), `security.sanitize_filename()` |
| Safe command execution | `app/audio.py` only, guarded by ruff `TID251` + `S` rules |
| Centralized configuration & secrets | `app/config.py` (`pydantic-settings`, `SecretStr`), `.env.example`, compose env split |
| Automated security & dependency checks | `make check` locally; CI: ruff, pytest (incl. security), pip-audit, gitleaks, trivy; Dependabot |
| Security unit & integration tests | `tests/security/` (§3.11) + security cases inside each group's tests |
| Code review checkpoints | PR template checklist (§6) on every PR; formal reviews at tasks 3.7, 5.5, 9.6 |
| Final acceptance | §7 checklist, task 11.3 |

## 5. Rules for adding code (quick reference)
- New endpoint → add to `http-api` spec first; must be job-id scoped or global read-only; add tests in
  `tests/security/test_access_control.py`.
- Need to run a program → add a function to `audio.py`; never elsewhere.
- Need a file path → use `storage.py`; never join client text into a path.
- Need a setting/secret → add to `Settings` and `.env.example` (placeholder), document in docs/06.
- Rendering data in HTML/JS → Jinja autoescape / `textContent`; never `|safe` or `innerHTML` with data.
- Logging → ids, codes, sizes and durations only.

## 6. Code review security checklist (PR template; formal at tasks 3.7, 5.5, 9.6)
- [ ] All new inputs validated by schema / allow-list; nothing decided from filename, extension or MIME.
- [ ] No new process execution outside `audio.py`; no `shell=True`; no client text in arguments.
- [ ] All file paths come from `storage.py`; temp files cleaned up in `finally`.
- [ ] No new endpoint outside the `http-api` spec; no listing/enumeration; state changes guarded.
- [ ] Errors use the envelope with fixed messages; no exception text from providers or the OS returned.
- [ ] No secrets, transcript text, filenames or bodies in logs; secrets only via `Settings`.
- [ ] HTML/JS output escaped; no `innerHTML`/`|safe` with data; no inline scripts.
- [ ] Limits and timeouts apply to any new work that scales with input.
- [ ] New dependencies justified, maintained, pinned; `pip-audit` clean.
- [ ] Security tests added for the change; `make check` green.

## 7. Final security acceptance checklist (task 11.3)

| # | Check | How | ✓ |
|---|---|---|---|
| S-01 | CI green: ruff (S, TID251), security tests, pip-audit, gitleaks, trivy | CI run | ☐ |
| S-02 | Renamed non-audio, playlist and corrupt files rejected | `curl` uploads to public URL | ☐ |
| S-03 | Traversal / metacharacter filenames: stored safely, displayed escaped, no side effects | Upload + inspect job & container | ☐ |
| S-04 | Oversized upload → 413, no file left; 11th upload/hour → 429 with `Retry-After` | `curl` | ☐ |
| S-05 | `GET /api/v1/transcriptions` → 405; random id → 404; no way to reach stored audio | `curl` | ☐ |
| S-06 | Security headers present on UI, API and downloads; HSTS on HTTPS; no CORS header | `curl -I` | ☐ |
| S-07 | Forced 500 shows no stack trace; logs contain no key/transcript/filename | Logs review | ☐ |
| S-08 | API key absent from repo, image layers, web container env, page source, OpenAPI | gitleaks, `docker history`, `docker compose exec web env`, view source | ☐ |
| S-09 | Containers run as UID 10001, read-only root FS, caps dropped | `docker inspect` | ☐ |
| S-10 | Only 80/443 (and SSH 22) reachable from the internet; 6379/8000 closed | external port scan of own host | ☐ |
| S-11 | Audio deleted after completion; retention notice shown | `ls` data dir; UI | ☐ |
| S-12 | Server: SSH keys only, firewall on, automatic security updates, `.env` mode 600 | VM check | ☐ |

## 8. Accepted risks and out of scope
- No user accounts: whoever has a job id can read that transcript (mitigated by 122-bit ids, no listing,
  7-day retention, disclosure). Accounts/API keys are an optional improvement.
- IP-based rate limits can be evaded with many IPs and may affect shared NATs; the global job cap bounds load.
- FFmpeg decoder zero-days: mitigated by patched packages, scanning and container confinement, not eliminated.
- Not in scope: WAF, malware scanning of uploads, encryption at rest beyond the host disk, SIEM, pen-test.
