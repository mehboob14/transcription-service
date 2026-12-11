# Spec Delta: transcription-jobs

## Purpose

Runs transcription in the background and keeps users informed: every upload becomes a job with a visible
status, progress, and either a result or a meaningful failure that can be retried when it makes sense.

## ADDED Requirements

### Requirement: Job status lifecycle
Each job SHALL have exactly one status from `queued`, `processing`, `completed`, `failed`. The only allowed
transitions SHALL be `queued → processing`, `processing → completed`, `processing → failed`,
`queued → failed`, and `failed → queued` (retry). `completed` SHALL be final.
Each job SHALL record `created_at`, `started_at`, `completed_at` (UTC, ISO-8601) as they occur.

#### Scenario: Successful job path
- **WHEN** a valid upload is processed without errors
- **THEN** its status moves `queued` → `processing` → `completed`
- **AND** `started_at` and `completed_at` are set

#### Scenario: Completed job cannot change
- **WHEN** a client requests a retry of a `completed` job
- **THEN** the response status is 409 with error code `INVALID_JOB_STATE` and the job is unchanged

### Requirement: Background processing
Transcription SHALL run outside the upload request. The upload response SHALL return without waiting for
transcription, and a job SHALL be picked up for processing without further client action.
Jobs SHALL survive a restart of the web process; jobs queued when a worker restarts SHALL still be processed.

#### Scenario: Upload returns before transcription
- **WHEN** a client uploads a 30-minute recording
- **THEN** the 202 response is returned without waiting for transcription
- **AND** the job later reaches `completed` or `failed` with no further request from the client

### Requirement: Job status query
The system SHALL return a job's current state by id: status, progress, metadata, requested options,
timestamps, attempt count, and, when failed, the error object. Unknown ids SHALL return HTTP 404 with error
code `JOB_NOT_FOUND`.

#### Scenario: Query unknown job
- **WHEN** a client requests the status of a job id that does not exist
- **THEN** the response status is 404 with error code `JOB_NOT_FOUND`

### Requirement: Progress reporting
While a job is `processing`, the system SHALL report a `stage` (`preparing`, `transcribing`, `finalizing`)
and, during `transcribing`, the number of completed and total chunks, and a `percent` value from 0 to 100
that never decreases during a single attempt.

#### Scenario: Multi-chunk job progress
- **WHEN** a client polls a job whose audio was split into 6 chunks and 3 are transcribed
- **THEN** the job reports stage `transcribing`, `chunks_completed` 3, `chunks_total` 6

### Requirement: Meaningful failure information
A failed job SHALL carry an error object with a stable machine-readable `code`, a human-readable `message`
that tells the user what happened and what to do next, and a `retryable` boolean. Internal details
(stack traces, API keys, file paths) SHALL NOT be exposed. Failure codes SHALL include at least:
`PROVIDER_RATE_LIMITED`, `PROVIDER_UNAVAILABLE`, `PROVIDER_REJECTED`, `AUDIO_PROCESSING_FAILED`,
`PROCESSING_TIMEOUT`, `INTERNAL_ERROR`.

#### Scenario: Provider outage
- **WHEN** the transcription provider keeps returning server errors after all automatic retries
- **THEN** the job status is `failed` with error code `PROVIDER_UNAVAILABLE` and `retryable` true
- **AND** the message contains no stack trace or credentials

#### Scenario: Audio fails to decode during processing
- **WHEN** audio that passed upload validation cannot be converted during processing
- **THEN** the job fails with error code `AUDIO_PROCESSING_FAILED` and `retryable` false

### Requirement: Automatic retry of transient errors
The system SHALL automatically retry a failed provider call caused by rate limiting (HTTP 429), provider
server errors (5xx) or network timeouts, up to the configured number of attempts per chunk (default 4) with
exponential backoff; when the provider supplies a `retry-after` value the wait SHALL be at least that long.
Errors meaning the request itself is invalid (4xx other than 429) SHALL NOT be retried automatically.
Already-transcribed chunks SHALL NOT be sent to the provider again within the same attempt.

#### Scenario: Rate limit then success
- **WHEN** the provider answers one chunk with 429 and `retry-after: 5`, then succeeds
- **THEN** the system waits at least 5 seconds, retries that chunk, and the job completes

#### Scenario: Invalid request is not retried
- **WHEN** the provider answers a chunk with HTTP 400
- **THEN** that chunk is not retried and the job fails with error code `PROVIDER_REJECTED`

### Requirement: User-triggered retry
A client SHALL be able to retry a `failed` job whose error is `retryable` while its source audio is still
retained. Retry SHALL set the status back to `queued`, clear the error, increment `attempt`, and reuse the
stored audio without a new upload. Retrying a non-retryable failure or a job whose audio was deleted SHALL
return HTTP 409 with error code `RETRY_NOT_POSSIBLE` and the reason.

#### Scenario: Retry after provider outage
- **WHEN** a client retries a job that failed with `PROVIDER_UNAVAILABLE`
- **THEN** the response status is 202, the job status is `queued` and `attempt` is 2

#### Scenario: Retry a non-retryable failure
- **WHEN** a client retries a job that failed with `AUDIO_PROCESSING_FAILED`
- **THEN** the response status is 409 with error code `RETRY_NOT_POSSIBLE`

### Requirement: Processing time limit
A single processing attempt SHALL be stopped and marked `failed` with error code `PROCESSING_TIMEOUT`
(`retryable` true) when it exceeds the configured limit (default 60 minutes). A job SHALL NOT remain in
`processing` indefinitely if a worker dies; a job stuck in `processing` longer than the limit SHALL be
marked `failed` with `PROCESSING_TIMEOUT`.

#### Scenario: Worker crash mid-job
- **WHEN** a worker is killed while a job is `processing` and the time limit passes
- **THEN** the job is reported as `failed` with error code `PROCESSING_TIMEOUT` and can be retried
