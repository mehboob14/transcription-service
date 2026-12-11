# Spec Delta: data-retention

## Purpose

Limits how long user audio and transcripts are kept, protecting user privacy and keeping local disk usage
bounded on a small server.

## ADDED Requirements

### Requirement: Audio retention
The system SHALL delete a job's uploaded audio and all intermediate audio files when the job completes.
For a failed job the uploaded audio SHALL be kept for the configured failed-audio retention period
(default 24 hours) to allow retry, then deleted. Intermediate files SHALL always be deleted when an attempt ends.

#### Scenario: Audio removed after success
- **WHEN** a job completes
- **THEN** no audio file belonging to that job remains on disk

#### Scenario: Retry window expired
- **WHEN** a client retries a failed job more than 24 hours after it failed
- **THEN** the response is 409 with error code `RETRY_NOT_POSSIBLE` stating the audio is no longer available

### Requirement: Job and transcript retention
Jobs and their transcripts SHALL be deleted after the configured retention period (default 7 days from
creation). Requests for a purged job SHALL return 404 `JOB_NOT_FOUND`. Cleanup SHALL run automatically at
least hourly without manual action.

#### Scenario: Expired job
- **WHEN** a client requests a job created 8 days ago
- **THEN** the response is 404 with error code `JOB_NOT_FOUND`

### Requirement: Retention is disclosed
The API documentation SHALL state how long audio and transcripts are kept. (Decision 2026-12-09: the web UI no longer shows retention notices.)

#### Scenario: Retention documented
- **WHEN** a reviewer opens `/openapi.json` or `/docs`
- **THEN** the description states the audio and transcript retention periods
