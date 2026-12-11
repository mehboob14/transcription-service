# Spec Delta: transcription-output

## Purpose

Defines what a completed transcription contains: the full text, the detected language, timestamped
segments, and optional word-level timestamps, in one consistent structure used by the API, UI and exports.

## ADDED Requirements

### Requirement: Complete transcript
A completed job SHALL provide the full transcript text of the entire recording, the language used
(the requested one, or the detected one when none was requested), the model identifier, and the audio
duration. The full text SHALL equal the segment texts joined in order with single spaces, trimmed.

#### Scenario: Read the result of a completed job
- **WHEN** a client requests the result of a completed job
- **THEN** the response status is 200 with `text`, `language`, `model`, `duration` and `segments`

#### Scenario: Result requested before completion
- **WHEN** a client requests the result of a job that is `queued` or `processing`
- **THEN** the response status is 409 with error code `RESULT_NOT_READY` and the current status

#### Scenario: Result of a failed job
- **WHEN** a client requests the result of a `failed` job
- **THEN** the response status is 409 with error code `RESULT_NOT_READY` and the job's error

### Requirement: Language selection
When the upload specifies a `language`, transcription SHALL use it; otherwise the language SHALL be
detected automatically and reported in the result.

#### Scenario: Language hint used
- **WHEN** a client uploads a Spanish recording with `language` = `es`
- **THEN** the result's `language` is `es`

### Requirement: Segment timestamps
The result SHALL contain an ordered list of segments, each with a zero-based sequential `id`, `start` and
`end` in seconds from the beginning of the original recording (millisecond precision), and `text`.
For every segment `0 ≤ start ≤ end ≤ duration`, and segments SHALL be ordered by `start` and SHALL NOT overlap.

#### Scenario: Segment timing invariants
- **WHEN** any job completes
- **THEN** its segments are ordered, non-overlapping, and every `start`/`end` lies within the audio duration

### Requirement: Optional word-level timestamps
When the upload sets `word_timestamps` to true, the result SHALL include a `words` list, each word with
`word`, `start` and `end` in seconds from the beginning of the original recording, ordered by `start`.
When not requested, `words` SHALL be `null`. The UI and API SHALL make clear whether word timestamps
were requested.

#### Scenario: Word timestamps requested
- **WHEN** a client uploads a file with `word_timestamps=true` and the job completes
- **THEN** the result contains a non-empty `words` list with ordered, in-range timings

#### Scenario: Word timestamps not requested
- **WHEN** a client uploads a file without `word_timestamps`
- **THEN** the result's `words` field is `null`

### Requirement: Recordings without speech
A recording with no recognizable speech SHALL complete successfully with empty `text`, an empty `segments`
list, and a `no_speech` flag set to true, rather than failing.

#### Scenario: Silent recording
- **WHEN** a client uploads 20 seconds of silence
- **THEN** the job completes with `text` = "", `segments` = [] and `no_speech` = true
