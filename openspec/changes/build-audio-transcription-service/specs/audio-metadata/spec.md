# Spec Delta: audio-metadata

## Purpose

Gives users and API clients the technical facts about the audio they uploaded (duration, format, size and
stream properties) so they can confirm what is being transcribed.

## ADDED Requirements

### Requirement: Metadata extracted at upload
For every accepted upload the system SHALL extract and store: original filename, file size in bytes,
container format, audio codec, duration in seconds (at least millisecond precision), sample rate in Hz,
number of channels, and bit rate in bits per second when available. Metadata SHALL be extracted before the
job is created, so a job never exists without metadata.

#### Scenario: Metadata of a known file
- **WHEN** a client uploads a 12.5-second, 44,100 Hz, stereo WAV file of 2,205,044 bytes
- **THEN** the job metadata reports duration 12.5 (±0.05), format `wav`, sample rate 44100, channels 2 and size 2205044

#### Scenario: Unknown bit rate
- **WHEN** the uploaded file's container does not report a bit rate
- **THEN** the `bit_rate` field is `null` and the upload still succeeds

### Requirement: Metadata exposed with the job
The system SHALL include the metadata in every job representation returned by the API, in the transcript
JSON export, and on the job page of the web UI, with duration also shown in human-readable form
(for example `1:02:05`) in the UI.

#### Scenario: Metadata visible in status response
- **WHEN** a client requests the status of any existing job
- **THEN** the response includes a `metadata` object with all fields listed above
