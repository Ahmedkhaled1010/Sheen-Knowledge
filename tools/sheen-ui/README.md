# sheen-ui (maintainers)

The code behind `scripts\sheen.ps1`: a registry reader, a dependency resolver and installer, a workflow runner and a local web server.
User guide: [docs/ui/README.md](../../docs/ui/README.md). Adding workflows: [docs/ui/adding-a-workflow.md](../../docs/ui/adding-a-workflow.md).

Python 3 with PyYAML and the standard library only. Run it with Spec Kit's Python (the launcher finds it):
`python -B -m sheen_ui <list|check|doctor|plan|install|feedback|serve>` with `PYTHONPATH=tools\sheen-ui`.

## Modules (`sheen_ui/`)

| Module | Job |
|---|---|
| `registry.py` | Loads `registry/*.yml`, `workflows/*/workflow.yml` (with `x-sheen`) and `bundles/*/bundle.yml`; `check()` finds inconsistencies. |
| `detect.py` | `Env` (the only way to touch the machine: run, which, files, http, env vars), `refresh_path`, and detection of a tool by its rule. |
| `resolver.py` | `resolve(registry, workflow, project, env)`: everything a workflow needs, with status, what to install, what is manual, what needs a secret. |
| `providers.py` | One installer per `install.provider`; each can describe its plan before running. Secrets are redacted from output. |
| `installer.py` | Runs the confirmed items in order with live re-detection, retry/skip/stop, and a final re-check. |
| `workflow_runner.py` | Runs `specify workflow run` without a terminal, tails the run log, answers gates through `verdict_input`, keeps secrets in the environment only. |
| `doctor.py` | `build_report(...)`: the read-only readiness report (Spec Kit, tools, project, credentials, database age, Laya). Reuses `resolve` and `detect`; installs and writes nothing. |
| `feedback.py` | Optional run feedback: scrubbing, validation and the local JSONL store (`.specify/sheen/feedback.jsonl`). |
| `server.py` | The local server and its JSON API (`App` holds the logic, `Handler` the HTTP and the security checks). |
| `static/` | The page: `index.html`, `app.js`, `app.css`. Built only with `textContent`; the page has a strict content security policy. |

## Rules to keep

- All machine access goes through `Env`, so tests can use a fake machine (`tests/fakes.py`).
- No dependency logic outside `registry/` and `providers.py`. Do not hard-code a tool in the UI.
- Secrets: memory only, never returned by an endpoint, never a workflow input, redacted from every message.
- Nothing is installed without the confirmation list the browser sends. Changes to PATH or to machine scope need their own confirmation.
- Doctor: read-only, never prints a secret value (names only), reports "unknown" when it cannot verify, never starts anything (Laya, installs).
- Feedback: optional, local file only, never inputs, run ids or secrets; the workflow and status come from the run, not from the browser.
- Local server: 127.0.0.1, random port, per-session token, Host/Origin checks, JSON-only POST, no CORS.

## Tests

```powershell
cd tools\sheen-ui\tests
python -B -m unittest test_core test_installer test_runner test_server test_metadata test_docs test_doctor test_feedback
```

`test_runner` and `test_server` start the real `specify` CLI in a temporary project and are skipped when it is not installed.
`test_installer` includes a real Spec Kit component install. Nothing in the suite installs software on the machine.

## API (all under `/api`, header `X-Sheen-Token`)

`GET state | bundle | workflow | plan | detect | files | job | run` and `POST validate | secret | secret/clear | install | job/answer | run | run/answer | run/cancel | feedback | shutdown`.
See `server.py` (`Handler._route`).
