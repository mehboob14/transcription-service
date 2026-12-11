## What and why
<!-- Link the OpenSpec task(s) from tasks.md -->

## Checks
- [ ] `make check` is green (ruff incl. security rules, pytest, pip-audit, gitleaks)
- [ ] Tests added/updated; docs updated if behaviour or config changed

## Security checklist (docs/11-security.md §6)
- [ ] All new inputs validated by schema / allow-list; nothing decided from filename, extension or MIME
- [ ] No new process execution outside `app/audio.py`; no `shell=True`; no client text in arguments
- [ ] All file paths come from `app/storage.py`; temp files cleaned up in `finally`
- [ ] No new endpoint outside the `http-api` spec; no listing/enumeration; state changes guarded
- [ ] Errors use the envelope with fixed messages; no provider/OS exception text returned
- [ ] No secrets, transcript text, filenames or bodies in logs; secrets only via `Settings`
- [ ] HTML/JS output escaped; no `innerHTML` / `|safe` with data; no inline scripts
- [ ] Limits and timeouts apply to any new work that scales with input
- [ ] New dependencies justified, maintained and pinned; `pip-audit` clean
- [ ] Security tests added for the change
