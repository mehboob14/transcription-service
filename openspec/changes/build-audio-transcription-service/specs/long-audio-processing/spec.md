# Spec Delta: long-audio-processing

## Purpose

Makes recordings of any accepted length (up to the duration limit) transcribable despite the provider's
per-request size limit, while keeping one continuous transcript with correct timestamps.

## ADDED Requirements

### Requirement: Normalization before transcription
Before transcription the system SHALL convert the audio to a single mono channel at 16 kHz in a lossless
compressed format, so that every recording is sent to the provider in one consistent form regardless of
the uploaded format.

#### Scenario: Stereo 48 kHz upload
- **WHEN** a stereo 48 kHz M4A file is processed
- **THEN** the audio sent to the provider is mono, 16 kHz

### Requirement: Chunked transcription of long audio
Audio longer than the configured chunk length (default 10 minutes) SHALL be split into consecutive chunks
of at most that length, each below the provider's per-request size limit, and each chunk SHALL be
transcribed separately. Audio at or below the chunk length SHALL be sent as one request. Consecutive chunks
SHALL overlap by a configured amount (default 2 seconds) so speech at a boundary is not lost.

#### Scenario: 45-minute recording
- **WHEN** a 45-minute recording is processed with the default chunk length
- **THEN** it is transcribed as 5 chunks and the job reports `chunks_total` 5

#### Scenario: Short recording
- **WHEN** a 3-minute recording is processed
- **THEN** it is transcribed in exactly one provider request

### Requirement: Timestamp-correct merging
Chunk results SHALL be merged into one transcript whose segment and word timestamps are relative to the
start of the original recording. Content from the overlap region SHALL appear once in the merged result:
segments and words are taken from the earlier chunk up to the overlap midpoint and from the later chunk
after it. The merged result SHALL satisfy all timing invariants of the transcription output.

#### Scenario: Offsets applied to later chunks
- **WHEN** the second chunk (starting at 598 seconds) returns a segment from 10.0 to 14.0 seconds
- **THEN** that segment appears in the merged result from 608.0 to 612.0 seconds

#### Scenario: Boundary speech is not duplicated
- **WHEN** a sentence spoken across a chunk boundary appears in both chunk results
- **THEN** it appears once in the merged transcript

### Requirement: Long jobs remain observable and recoverable
For multi-chunk jobs the system SHALL update progress after each chunk, and a failure of any chunk after
automatic retries SHALL fail the whole job (no partial transcript is presented as complete).

#### Scenario: One chunk fails permanently
- **WHEN** chunk 4 of 6 fails after all automatic retries
- **THEN** the job status is `failed` with a retryable error, and no result is returned as completed
