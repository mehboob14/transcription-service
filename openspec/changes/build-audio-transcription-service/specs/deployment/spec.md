# Spec Delta: deployment

## Purpose

Makes the whole service runnable with one command locally and reachable at a public URL, configured only
through environment variables, so reviewers can run or visit it without manual setup.

## ADDED Requirements

### Requirement: One-command local stack
The repository SHALL start the complete service (web/API, background worker, queue) with
`docker compose up` after copying the example environment file and setting the provider API key, and SHALL
need nothing else installed on the host besides Docker.

#### Scenario: Fresh clone
- **WHEN** a developer clones the repository, copies `.env.example` to `.env`, sets `GROQ_API_KEY` and runs `docker compose up`
- **THEN** within 2 minutes `/health` returns 200 and an uploaded file is transcribed end to end

### Requirement: Environment-based configuration
All settings (provider key and model, upload size limit, duration limit, chunk length and overlap,
retry attempts, processing time limit, retention periods, storage paths, queue URL) SHALL be read from
environment variables with documented defaults. The service SHALL refuse to start a worker without a
provider API key and SHALL report which setting is missing. Secrets SHALL NOT appear in logs or responses.

#### Scenario: Missing API key
- **WHEN** the worker starts without `GROQ_API_KEY`
- **THEN** it exits with an error naming `GROQ_API_KEY`

### Requirement: Public deployment
The service SHALL be deployed at a publicly reachable HTTPS URL serving the UI, the API and the Swagger
documentation, and the URL SHALL be recorded in the README.

#### Scenario: Reviewer visits the deployment
- **WHEN** a reviewer opens the public URL
- **THEN** the upload page loads over HTTPS and `/docs` shows the API documentation

### Requirement: Persistent data across restarts
Job records, transcripts and retained audio SHALL be stored on persistent volumes so that restarting
containers does not lose jobs or completed transcripts.

#### Scenario: Restart the stack
- **WHEN** the stack is restarted after a job completed
- **THEN** the job and its transcript are still available
