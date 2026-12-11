# Spec Delta: transcript-export

## Purpose

Lets users take a completed transcript away in the formats they need: plain text for reading, JSON for
programs, and SRT/WebVTT subtitles for media players.

## ADDED Requirements

### Requirement: Download formats
For a completed job the system SHALL offer downloads in `txt`, `json`, `srt` and `vtt`, selected by a
`format` query parameter. Each download SHALL be returned as an attachment with the correct content type
(`text/plain`, `application/json`, `application/x-subrip`, `text/vtt`, all UTF-8) and a filename derived
from the original filename and the format (for example `interview.srt`).
An unknown format SHALL return HTTP 422 with error code `VALIDATION_ERROR` listing the valid formats.
Downloading for a job that is not `completed` SHALL return HTTP 409 with error code `RESULT_NOT_READY`.

#### Scenario: Download SRT
- **WHEN** a client downloads `format=srt` for a completed job of `interview.mp3`
- **THEN** the response is 200 with content type `application/x-subrip` and a `Content-Disposition` attachment filename `interview.srt`

#### Scenario: Unsupported format
- **WHEN** a client downloads `format=docx`
- **THEN** the response status is 422 with error code `VALIDATION_ERROR`

### Requirement: TXT content
The TXT export SHALL contain the full transcript text, wrapped as one paragraph per segment.

#### Scenario: TXT matches transcript
- **WHEN** a client downloads TXT for a completed job
- **THEN** the file's words, in order, equal the words of the result `text`

### Requirement: JSON content
The JSON export SHALL contain the same transcript object as the result endpoint plus the job id and
audio metadata, including `words` when word timestamps were requested.

#### Scenario: JSON round trip
- **WHEN** a client downloads JSON for a job created with `word_timestamps=true`
- **THEN** the file parses as JSON and contains `text`, `segments`, `words` and `metadata`

### Requirement: Subtitle content
SRT and VTT exports SHALL contain one cue per segment, numbered from 1 (SRT), with timestamps formatted
`HH:MM:SS,mmm` (SRT) and `HH:MM:SS.mmm` (VTT, file starting with `WEBVTT`). Recordings over one hour SHALL
produce correct hour values.

#### Scenario: Subtitle timestamp formatting
- **WHEN** a segment runs from 3725.5 to 3727.25 seconds
- **THEN** the SRT cue time is `01:02:05,500 --> 01:02:07,250` and the VTT cue time is `01:02:05.500 --> 01:02:07.250`

#### Scenario: Valid subtitle files
- **WHEN** SRT and VTT exports are produced for any completed job
- **THEN** each parses without errors in a standard subtitle parser
