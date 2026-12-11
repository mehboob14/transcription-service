# Spec Delta: audio-upload

## Purpose

Lets a user submit one audio file for transcription and guarantees that only files the system can
actually process become transcription jobs; everything else is rejected immediately with a clear reason.

## ADDED Requirements

### Requirement: Single audio file upload
The system SHALL accept exactly one audio file per upload request as a multipart form field named `file`,
together with the optional fields `word_timestamps` (boolean, default false) and `language`
(ISO-639-1 code, default automatic detection). A valid upload SHALL create a transcription job and
respond with HTTP 202 and the job representation, including its `id` and status `queued`.

#### Scenario: Valid upload creates a queued job
- **WHEN** a client uploads a valid 30-second MP3 file
- **THEN** the response status is 202
- **AND** the body contains a job `id`, status `queued`, the original filename and the audio metadata

#### Scenario: Missing file field
- **WHEN** a client sends an upload request without a `file` field
- **THEN** the response status is 422 with error code `VALIDATION_ERROR`
- **AND** no job is created

#### Scenario: Invalid language code
- **WHEN** a client uploads a valid file with `language` set to `english`
- **THEN** the response status is 422 with error code `VALIDATION_ERROR`

### Requirement: Supported audio formats
The system SHALL accept files whose decoded content is one of: MP3, WAV, M4A/AAC, FLAC, OGG (Vorbis or Opus),
WEBM, and MP4 (audio track only). Format SHALL be determined by inspecting the file content, not by the
filename extension or the client-declared content type alone. Any other content SHALL be rejected with
HTTP 415 and error code `UNSUPPORTED_FORMAT`, and the error message SHALL list the supported formats.

#### Scenario: Each supported format is accepted
- **WHEN** a client uploads a valid file of each supported format
- **THEN** each upload returns 202 and a job is created

#### Scenario: Non-audio file renamed to .mp3
- **WHEN** a client uploads a PDF document renamed to `talk.mp3`
- **THEN** the response status is 415 with error code `UNSUPPORTED_FORMAT`

#### Scenario: Video file without an audio track
- **WHEN** a client uploads an MP4 file that contains only a video stream
- **THEN** the response status is 422 with error code `NO_AUDIO_STREAM`

### Requirement: Upload size limit
The system SHALL reject files larger than the configured maximum upload size (default 100 MB) with HTTP 413
and error code `FILE_TOO_LARGE`. The limit SHALL be enforced while the upload is received, so an oversized
upload is not fully written to storage.

#### Scenario: File over the limit
- **WHEN** a client uploads a 101 MB file with the default limit
- **THEN** the response status is 413 with error code `FILE_TOO_LARGE`
- **AND** no partial file remains in storage and no job is created

#### Scenario: File exactly at the limit
- **WHEN** a client uploads a valid audio file of exactly 100 MB with the default limit
- **THEN** the upload is accepted

### Requirement: Audio duration limit
The system SHALL reject audio whose duration exceeds the configured maximum (default 120 minutes) with
HTTP 422 and error code `DURATION_TOO_LONG`, stating the limit in the message.

#### Scenario: Recording longer than the limit
- **WHEN** a client uploads a valid 121-minute recording with the default limit
- **THEN** the response status is 422 with error code `DURATION_TOO_LONG`

### Requirement: Empty and corrupt files are rejected
The system SHALL reject a zero-byte file with error code `EMPTY_FILE` (HTTP 422) and a file that cannot be
decoded as audio, or whose duration cannot be determined or is zero, with error code `CORRUPT_AUDIO` (HTTP 422).

#### Scenario: Zero-byte file
- **WHEN** a client uploads an empty file named `a.wav`
- **THEN** the response status is 422 with error code `EMPTY_FILE`

#### Scenario: Truncated audio file
- **WHEN** a client uploads an MP3 whose headers are damaged so it cannot be decoded
- **THEN** the response status is 422 with error code `CORRUPT_AUDIO`

### Requirement: Safe file handling
The system SHALL store uploads under a server-generated name, SHALL NOT use the client-supplied filename in
any filesystem path, and SHALL keep the original filename only as sanitized display metadata. Rejected
uploads SHALL leave no file behind.

#### Scenario: Path traversal filename
- **WHEN** a client uploads a valid file named `../../etc/passwd.mp3`
- **THEN** the file is stored only inside the upload directory under a generated name
- **AND** the job's displayed filename contains no path separators
