# Spec Delta: security

## Purpose

Makes security a product requirement: defines how the service treats untrusted input, files, commands,
secrets, user data and shared resources, and how those protections are verified on every build.
Practices and enforcement are explained in `docs/11-security.md`.

## ADDED Requirements

### Requirement: All client input is untrusted and validated
Every request parameter, header value used by the application, form field and uploaded file SHALL be
validated against an explicit schema or allow-list before use. Path identifiers SHALL be validated as UUIDs
(invalid → HTTP 422 `VALIDATION_ERROR`). The client-supplied filename, extension, MIME type and any metadata
tags embedded in the file SHALL NOT influence how a file is stored, decoded or processed; the format SHALL be
decided only by inspecting the content.

#### Scenario: Malformed job id
- **WHEN** a client requests `/api/v1/transcriptions/..%2F..%2Fetc%2Fpasswd`
- **THEN** the response is 422 with error code `VALIDATION_ERROR` and no file is accessed

#### Scenario: Lying MIME type and extension
- **WHEN** a client uploads a ZIP archive as `song.mp3` with content type `audio/mpeg`
- **THEN** the response is 415 with error code `UNSUPPORTED_FORMAT`

#### Scenario: Embedded tags are ignored
- **WHEN** a valid MP3 contains a title tag `<img src=x onerror=alert(1)>`
- **THEN** the tag is not stored, returned or rendered anywhere

### Requirement: Original filename is sanitized display data
The original filename SHALL be reduced to its final path component, stripped of control characters and
path separators, truncated to 255 characters, and replaced with `audio` if nothing remains. It SHALL be used
only for display and to name downloads, and SHALL be HTML-escaped in pages and safely encoded in the
`Content-Disposition` header (RFC 6266 / RFC 5987), so it can never inject headers or markup.

#### Scenario: Header injection attempt
- **WHEN** a client uploads a valid file named `a"\r\nSet-Cookie: x=1.mp3` and downloads its SRT
- **THEN** the response contains exactly one `Content-Disposition` header, no `Set-Cookie` header, and a filename with no quote, CR or LF

### Requirement: Media tools read only the stored local file
Audio tools SHALL be allowed to read only the stored upload and the system's own intermediate files from
local disk; network protocols and container formats that reference other files or URLs (for example
playlists, concat lists, image sequences) SHALL be rejected before processing with HTTP 415
`UNSUPPORTED_FORMAT`. The format allow-list SHALL be enforced on the probed container and codec names.

#### Scenario: Playlist disguised as audio
- **WHEN** a client uploads an HLS playlist named `talk.mp3` that references `http://169.254.169.254/latest/meta-data`
- **THEN** the response is 415 with error code `UNSUPPORTED_FORMAT`
- **AND** the system makes no outbound request to that address

### Requirement: Safe external command execution
External media tools SHALL be invoked without a shell, with a fixed argument list built by the application,
with no client-supplied text in any argument (only server-generated paths and validated numeric settings),
with standard input disabled, and with a timeout (default: probe 15 s, conversion and cutting bounded by the
processing time limit). Timeouts and non-zero exits SHALL map to the documented error codes.

#### Scenario: Shell metacharacters in filename
- **WHEN** a client uploads a valid WAV named `$(touch /tmp/pwned);x.wav`
- **THEN** the job is processed normally and no file `/tmp/pwned` is created

#### Scenario: Probe hangs
- **WHEN** probing a file takes longer than 15 seconds
- **THEN** the probe process is killed and the upload is rejected with `CORRUPT_AUDIO`

### Requirement: Storage confinement and file permissions
All stored files SHALL live under the configured data directory, at paths built only from server-generated
job ids. Every resolved path SHALL be verified to be inside the data directory before it is read, written or
deleted. Files SHALL be created readable and writable only by the service user (mode 0600, directories 0700)
and never executable. No HTTP route SHALL serve files from the data directory; audio is never downloadable.

#### Scenario: Stored audio is not web-accessible
- **WHEN** a client requests any URL guessed from the storage layout (for example `/data/uploads/<id>` or `/static/../data/app.db`)
- **THEN** the response is 404 and no stored file content is returned

#### Scenario: Resolved path outside data directory
- **WHEN** application code asks to access a path that resolves outside the data directory
- **THEN** the operation is refused with an internal error and nothing outside the directory is touched

### Requirement: Access control for jobs
The service has no user accounts; possession of a job id SHALL be the only way to access a job, so job ids
SHALL be random with at least 122 bits of entropy (UUID v4). The API SHALL NOT offer any endpoint that lists,
searches or enumerates jobs, and SHALL NOT offer operations beyond those in the `http-api` spec; the only
state-changing operation on an existing job is retry, guarded by the job-state rules. Unknown and purged ids
SHALL produce the same 404 response. Undefined methods on defined paths SHALL return 405.

#### Scenario: No job listing
- **WHEN** a client sends `GET /api/v1/transcriptions`
- **THEN** the response is 405 and no job data is returned

#### Scenario: Guessing ids
- **WHEN** a client requests 1,000 random valid UUIDs
- **THEN** every response is 404 `JOB_NOT_FOUND` with an identical body apart from the request id

#### Scenario: Unsupported method
- **WHEN** a client sends `DELETE /api/v1/transcriptions/{id}` for an existing job
- **THEN** the response is 405 and the job is unchanged

### Requirement: Request rate limiting
The service SHALL limit requests per client IP address: at most 10 uploads per hour (`RATE_LIMIT_UPLOADS_PER_HOUR`)
and at most 120 API requests per minute (`RATE_LIMIT_REQUESTS_PER_MINUTE`). Exceeding a limit SHALL return
HTTP 429 with error code `RATE_LIMITED` and a `Retry-After` header. The client IP SHALL be taken from
forwarding headers only when the request arrives from the configured trusted reverse proxy; otherwise the
connection address is used. `/health` SHALL be exempt.

#### Scenario: Upload limit reached
- **WHEN** one client makes an 11th upload within an hour
- **THEN** the response is 429 with error code `RATE_LIMITED` and a `Retry-After` header, and no file is stored

#### Scenario: Spoofed forwarding header
- **WHEN** a client not connecting through the trusted proxy sends a different `X-Forwarded-For` value on each upload
- **THEN** all its uploads count against its real connection address

### Requirement: Bounded processing resources
The service SHALL bound work per job and in total: upload size and duration limits (`audio-upload`), a
processing time limit (`transcription-jobs`), a fixed number of concurrent worker jobs (default 2), and a cap
on active jobs (queued + processing, default 20, `MAX_ACTIVE_JOBS`). Uploads beyond the active-job cap SHALL
be rejected with HTTP 503 `QUEUE_FULL` and a `Retry-After` header. The decoded audio length SHALL also be
enforced during processing, so a file whose header understates its duration cannot exceed the limit; such
a job fails with `DURATION_TOO_LONG` (not retryable).

#### Scenario: Queue full
- **WHEN** 20 jobs are queued or processing and a client uploads another valid file
- **THEN** the response is 503 with error code `QUEUE_FULL` and no job is created

#### Scenario: Duration header lies
- **WHEN** a file declares 1 minute in its header but decodes to 3 hours of audio
- **THEN** processing stops at the duration limit and the job fails with `DURATION_TOO_LONG`

### Requirement: Secrets management
Secrets (the provider API key and any future credentials) SHALL be supplied only through environment
variables or container secret files, SHALL NOT be committed to the repository (an example file contains
only placeholders), and SHALL NOT appear in logs, error messages, API responses, HTML, JavaScript or the
OpenAPI document. Configuration objects SHALL mask secret values when printed. Only the worker, which calls
the provider, SHALL receive the provider key.

#### Scenario: Provider error echoes the key
- **WHEN** the provider returns an error message that contains the API key
- **THEN** neither the job error, the API response nor any log line contains the key

#### Scenario: Repository scan
- **WHEN** the automated secret scan runs on the repository
- **THEN** it reports no secrets

#### Scenario: Web container has no key
- **WHEN** the environment of the web container is inspected
- **THEN** it contains no `GROQ_API_KEY`

### Requirement: Secure logging
Logs SHALL be structured (one JSON object per line) and SHALL include timestamp, level, request id and job id
where applicable. Logs SHALL NOT contain secrets, audio content, transcript text, original filenames or
request bodies. Security-relevant events SHALL be logged: rejected uploads (with error code), rate-limit
rejections, retry requests and unexpected errors. Stack traces SHALL be written only to server logs.
Values from clients SHALL be encoded so they cannot forge log lines.

#### Scenario: Log line injection
- **WHEN** a client sends `X-Request-ID: abc\n{"level":"info","msg":"fake"}`
- **THEN** the request id is rejected or replaced with a server-generated id and no forged log line appears

#### Scenario: No transcript in logs
- **WHEN** a job completes
- **THEN** no log line contains any text of its transcript

### Requirement: HTTP response hardening
All responses SHALL include `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and
`Content-Security-Policy` with `frame-ancestors 'none'`; UI pages SHALL use a policy of
`default-src 'self'` with no inline script; the API docs page MAY additionally allow only the specific
origin that serves the documentation assets. Production responses over HTTPS SHALL include
`Strict-Transport-Security`. Cross-origin requests SHALL NOT be enabled (no CORS headers).
Downloads SHALL be sent as attachments.

#### Scenario: Security headers present
- **WHEN** a client requests the home page and any API endpoint
- **THEN** the responses carry the headers listed above and no `Access-Control-Allow-Origin` header

### Requirement: Data minimization
The service SHALL store only the uploaded audio (until deleted per `data-retention`), the requested options,
the sanitized filename, technical metadata and the transcript. It SHALL NOT persist client IP addresses
beyond the rate-limit window, embedded file tags, or request headers. Transcripts SHALL be returned only
through the job-id-scoped endpoints.

#### Scenario: No IP address stored
- **WHEN** the job store is inspected after uploads from several clients
- **THEN** it contains no client IP address

### Requirement: Dependency and image security
Python dependencies SHALL be pinned through a lock file, the base image SHALL be pinned to a specific
version, and every build SHALL run a known-vulnerability scan of dependencies and the built image. The build
SHALL fail on known high or critical vulnerabilities that have a fixed version available; accepted
exceptions SHALL be listed with a reason and review date.

#### Scenario: Vulnerable dependency added
- **WHEN** a dependency version with a known critical vulnerability and an available fix is added
- **THEN** the automated check fails and names the package and advisory

### Requirement: Container hardening
Application containers SHALL run as a non-root user, from a slim image without compilers or build tools,
with a read-only root filesystem (writable only for the data volume and a temporary directory), all Linux
capabilities dropped, privilege escalation disabled, and memory and CPU limits. Only the reverse proxy
SHALL publish ports in production (80/443); the web port, Redis and the worker SHALL be reachable only on
the internal network, and Redis SHALL NOT be published on any host interface.

#### Scenario: Non-root process
- **WHEN** the user id inside the web and worker containers is checked
- **THEN** it is not 0

#### Scenario: Redis not exposed
- **WHEN** a client outside the host connects to port 6379 of the deployment
- **THEN** the connection is refused or times out

### Requirement: Security checks run on every build
The automated build SHALL run static security analysis (including a ban on shell-based command execution and
on process execution outside the single media-tool module), the secret scan, the dependency and image scans,
and the security test suite, and SHALL fail if any of them fails.

#### Scenario: Shell execution introduced
- **WHEN** a change adds a process call with a shell or adds process execution outside the media-tool module
- **THEN** the static analysis step fails the build
