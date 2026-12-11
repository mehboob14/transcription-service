# Spec Delta: web-ui

## Purpose

Gives non-technical users a simple browser interface for the whole journey: upload, watch progress, read
the timestamped transcript, download it, retry failures and find recent jobs.

## ADDED Requirements

### Requirement: Upload page
The home page SHALL present a form to choose one audio file and a "Word-level timestamps" checkbox (language is always auto-detected in
the UI; the API still accepts an optional `language`), and SHALL state the supported formats and the size
and duration limits. Submitting SHALL show upload progress, and on success navigate to the job page.
Validation errors SHALL be shown on the form with the server's message, without losing the chosen options.

#### Scenario: Successful upload from the browser
- **WHEN** a user selects a valid MP3 and submits
- **THEN** the browser navigates to that job's page showing status `queued` or later

#### Scenario: Unsupported file in the browser
- **WHEN** a user submits a `.txt` file
- **THEN** the page shows the `UNSUPPORTED_FORMAT` message and the list of supported formats

### Requirement: Job page with live status
The job page SHALL show the filename, metadata, requested options, current status with a clear label, and
progress while processing, refreshing automatically (at most every 3 seconds) until the job is
`completed` or `failed`, without a manual reload.

#### Scenario: Status updates automatically
- **WHEN** a user stays on the page of a job that moves from `processing` to `completed`
- **THEN** the page shows the transcript without the user reloading

### Requirement: Transcript view
For a completed job the page SHALL show the full transcript as a list of segments, each with its start
time (`MM:SS` or `H:MM:SS`), and, when word timestamps were requested, each word's timing on hover or focus.
Transcript text SHALL be HTML-escaped.

#### Scenario: Transcript with markup characters
- **WHEN** a transcript contains the text `<script>alert(1)</script>`
- **THEN** it is displayed as literal text and no script runs

### Requirement: Downloads and retry in the UI
The job page SHALL offer download buttons for TXT, JSON, SRT and VTT when completed. For a failed job it
SHALL show the error message and, when the error is retryable and retry is possible, a "Retry" button
that re-queues the job and resumes live status.

#### Scenario: Retry from the UI
- **WHEN** a user clicks "Retry" on a job that failed with `PROVIDER_RATE_LIMITED`
- **THEN** the job returns to `queued` and the page resumes showing live status

### Requirement: Recent jobs
The home page SHALL list the jobs created from the same browser (most recent first, up to 20) with
filename, status and creation time, each linking to its job page. Jobs that no longer exist SHALL be
removed from the list.

#### Scenario: Return later
- **WHEN** a user uploads two files, closes the tab and later reopens the home page in the same browser
- **THEN** both jobs are listed with their current status

### Requirement: Accessible and responsive layout
All UI pages SHALL be usable by keyboard, have labelled form controls, announce status changes to screen
readers, and remain usable at a 360-pixel-wide viewport.

#### Scenario: Keyboard-only upload
- **WHEN** a user completes an upload using only the keyboard
- **THEN** every control can be reached and activated and the status change is announced
