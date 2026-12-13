# Quick start: Sheen QC (`sheen-qc`)

**For:** qc. The QC bundle: test planning with traceability, plan-versus-results status, acceptance verification, a regression run with evidence, and release sign-off.

## What it provides

| Workflow | What it does | Needs, beyond Sheen's own setup |
|---|---|---|
| `test-planning` | Checks a test plan before testing starts, then asks a person to approve it. Ends with your approval. | nothing extra |
| `test-execution-status` | Plan versus reality: which planned cases passed, failed or did not run, and whether the exit rules are met. | nothing extra |
| `acceptance-verification` | Checks that every acceptance criterion is verified by a passing test or a complete manual record. | nothing extra |
| `regression-run` | Builds and tests every project, keeps the evidence and writes a QC report. | the build tools for your project's stack (dotnet, java with maven or gradle, node with npm) |
| `release-signoff` | Collects the QC evidence for a release and ends with a human approval. Ends with your approval. | nothing extra |

## Before you start

- Windows with [uv](https://docs.astral.sh/uv/) and Spec Kit (`specify`) installed. If either is missing, the launcher tells you how; it installs nothing itself.
- No extra tools for most QC workflows. `regression-run` builds and tests your projects, so it needs the build tools for your stack (dotnet, java with maven or gradle, node with npm). Your project also needs the documents the workflows read (templates are in `docs/qc/` in the Sheen repo).

Tools are installed **only when a workflow you pick needs them**, and only after you confirm.

## 1. Get Sheen and start the UI

```powershell
git clone https://github.com/Ahmedkhaled1010/Sheen-Knowledge.git
cd <your project folder>
powershell -ExecutionPolicy Bypass -File <path-to>\Sheen-Knowledge\scripts\sheen.ps1
```

Your browser opens on a page only your computer can reach. Click **Sheen QC** (or **Get started**, then your role).

## 2. Choose a workflow and install what it needs

Open **test-planning**. The page lists what it needs as *Installed* or *Not installed*. Press **Review and install what is missing**, untick anything you do not want, and confirm. Nothing is installed without that confirmation. Then press **Continue to inputs**.

## 3. Fill in the inputs

- **`test-planning`**: `plan` = `docs/qc/test-plan.md`, `criteria` = `docs/acceptance-criteria.md` (the defaults). Copy `docs/qc/structured-test-plan-template.md` and `docs/qc/acceptance-criteria-template.md` into your project first and replace everything in angle brackets.
- **`test-execution-status`**: `plan` and `manual` (a manual results file; see `docs/qc/manual-results-template.json`).
- **`acceptance-verification`**: `criteria` and `manual`.
- **`regression-run`**: No inputs.
- **`release-signoff`**: `criteria` and `manual`; ends with a human approval.

Required fields are marked and mistakes appear next to the field. Passwords and tokens are typed into password boxes and are never saved.

## 4. Run it

Press **Review**, then **Start the workflow**. Progress appears step by step. If the workflow needs your decision, a box shows what to read with **approve** and **reject**. When the run ends, an optional feedback box appears under the result: answer two quick questions or press **Skip**. Answers stay on your computer (see the [UI guide](../ui/README.md)).

## 5. Review the output

`test-planning` shows the plan and a summary (cases, criteria covered) in an approval box with **approve** and **reject**. `regression-run` writes evidence to `Documents\Sheen-QC-Evidence\` and a QC report to `Documents\Sheen-QC-Reports\`, both outside your project.

A failing step shows its message on the run screen. Warnings and other findings that do not fail the run are saved in the run details: `.specify\workflows\runs\<run id>\state.json`, under `step_results` > the step > `output`. The run id is shown when the run ends.

## Troubleshooting

| What you see | What to do |
|---|---|
| An acceptance criterion that no test case covers | Every acceptance criterion must appear in a `Covers:` line of at least one test case. Add the line, then run again. |
| Lines "still hold template placeholders in angle brackets" | Replace every `<...>` placeholder from the template with real text. |
| An approval step says it cannot be answered here | Every gate in this bundle can be answered on the page. If you see this message, update your Sheen clone with `git pull`. |
| The script says no Python was found | Follow the three steps it prints: install `uv`, install Spec Kit, open a new PowerShell window. Nothing is installed for you. |
| `winget did not run` | winget sometimes fails in background windows. Press **Check again**. If nothing needs installing, it is not required. |
| An install failed | Choose **Try again**, **Skip this one** or **Stop here**. The message says what happened. |
| "The local server stopped" | Start `sheen.ps1` again and begin a new run. |
| Not sure what is wrong with your computer | Run `scripts\sheen.ps1 doctor --workflow <id>` for a read-only report (tools, token variables, project, database age, Laya) with the commands to fix what it finds. |

More: [Sheen UI guide](../ui/README.md) · [all quick starts](README.md) · [main README](../../README.md)
