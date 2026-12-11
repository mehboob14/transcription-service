# Spec Delta: http-api

## Purpose

Sets the conventions every API endpoint follows (paths, error format, documentation and health checks)
so clients and reviewers can use and explore the service consistently.

## ADDED Requirements

### Requirement: Versioned endpoints
All API endpoints SHALL be served under `/api/v1`. The API SHALL provide at least:
`POST /api/v1/transcriptions` (upload), `GET /api/v1/transcriptions/{id}` (status),
`GET /api/v1/transcriptions/{id}/result` (transcript), `GET /api/v1/transcriptions/{id}/download?format=…`
(export), and `POST /api/v1/transcriptions/{id}/retry` (retry).

#### Scenario: Endpoints reachable
- **WHEN** the service is running
- **THEN** each listed endpoint responds according to its spec and none returns 404 for a valid job id

### Requirement: Consistent error envelope
Every error response from the API SHALL be JSON of the form
`{"error": {"code": "<STABLE_CODE>", "message": "<human readable>", "details": <object or null>}}`,
including framework-level validation errors (mapped to `VALIDATION_ERROR`) and unhandled exceptions
(mapped to HTTP 500 `INTERNAL_ERROR` without internal details).

#### Scenario: Validation error shape
- **WHEN** a request fails input validation
- **THEN** the body matches the error envelope with code `VALIDATION_ERROR` and `details` naming the invalid fields

#### Scenario: Unexpected exception
- **WHEN** an unexpected error occurs while serving a request
- **THEN** the response is 500 with code `INTERNAL_ERROR` and no stack trace in the body

### Requirement: Interactive API documentation
The service SHALL publish an OpenAPI document at `/openapi.json` and interactive Swagger UI at `/docs`.
Every endpoint SHALL have a summary, request and response schemas, documented error responses with their
codes, and at least one example.

#### Scenario: Try an upload from Swagger
- **WHEN** a reviewer opens `/docs` and submits an audio file through the upload endpoint
- **THEN** a job is created and its id is shown in the response

### Requirement: Health check
The service SHALL expose `GET /health` returning 200 with `{"status": "ok"}` when the web process, the
job store and the queue are reachable, and 503 with the failing component named otherwise.

#### Scenario: Queue down
- **WHEN** the queue is unreachable
- **THEN** `/health` returns 503 and names `queue` as failing

### Requirement: Request identification
Each response SHALL carry an `X-Request-ID` header, and that id SHALL appear in server logs for the request,
so problems can be traced. A client-supplied id SHALL be echoed only if it is 1–64 characters of
`[A-Za-z0-9_-]`; otherwise a server-generated id is used.

#### Scenario: Request id echoed
- **WHEN** a client sends `X-Request-ID: abc123`
- **THEN** the response header `X-Request-ID` is `abc123`

#### Scenario: Unsafe request id replaced
- **WHEN** a client sends an `X-Request-ID` containing spaces, quotes or more than 64 characters
- **THEN** the response carries a server-generated id instead
