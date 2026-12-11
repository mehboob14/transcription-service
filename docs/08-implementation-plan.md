# 8. Implementation Plan

The checkbox task list is [tasks.md](../openspec/changes/build-audio-transcription-service/tasks.md);
work it with `/opsx:apply` (or the `openspec-apply-change` skill). This page shows order, dependencies and milestones.

## 8.1 Task-group dependencies

```mermaid
flowchart TD
    G1[1 Foundation<br/>config, errors, Docker] --> G2[2 Job store & lifecycle]
    G1 --> G4[4 Provider client & retry]
    G2 --> G3[3 Intake & metadata]
    G3 --> G5[5 Pipeline & long audio]
    G4 --> G5
    G2 --> G6[6 Results & exports]
    G5 --> G7[7 Retry & retention]
    G6 --> G8[8 API docs]
    G7 --> G8
    G6 --> G9[9 Web UI]
    G7 --> G9
    G8 --> G10[10 Deployment]
    G9 --> G10
    G10 --> G11[11 Final integration check]
```

Groups 3 and 4 can be built in parallel after 1–2; group 6's exporters (6.2) can be built any time after 2
because they are pure functions over the transcript model.

## 8.2 Milestones

| Milestone | Groups | Demonstrable outcome |
|---|---|---|
| M1 Skeleton | 1–2 | `docker compose up`; `/health` 200; error envelope; job status endpoint |
| M2 Upload works | 3 | Valid files create queued jobs with metadata; invalid files rejected with correct codes |
| M3 Transcribes | 4–5 | Short and 45-min files complete via worker; progress; failures mapped |
| M4 Usable API | 6–8 | Results, 4 downloads, retry, retention, complete Swagger |
| M5 Usable UI | 9 | Full journey in browser |
| M6 Shipped | 10–11 | Public URL, README, demo checklist passed |

Security work is not a separate phase: 🔒 tasks sit in the group that owns the risk, and security review
checkpoints (tasks 3.7, 5.5, 9.6) gate the next milestone. Final security acceptance is task 11.3.

## 8.3 Definition of done (every task)
- Behaviour matches the referenced spec scenarios; the task's stated verification passes.
- Tests added in the same group; `ruff` and `pytest` green.
- No secrets in code or logs; docs updated if behaviour or config changed.
- PR security checklist (docs/11 §6) answered; security tests added where the task touches input, files,
  commands, secrets or endpoints; `make check` (incl. pip-audit, gitleaks) green.
- Task box ticked in `tasks.md`.

## 8.4 After implementation
Run `openspec validate build-audio-transcription-service --strict`, then `openspec archive
build-audio-transcription-service` to move the delta specs into `openspec/specs/` as the living source of truth.
