# Quick start: Sheen Incident (`sheen-incident`)

**For:** incident. The incident bundle: a blameless post-incident review (secrets scan, personal-data scan, timeline metrics, report lint, action items) and an action follow-up check.

## What it provides

| Workflow | What it does | Needs, beyond Sheen's own setup |
|---|---|---|
| `incident-review` | Checks a post-incident report end to end, then asks a person to accept it. Ends with your approval. | nothing extra |
| `incident-followup` | Checks that the action items of an incident report are owned and not overdue. | nothing extra |

## Before you start

- Windows with [uv](https://docs.astral.sh/uv/) and Spec Kit (`specify`) installed. If either is missing, the launcher tells you how; it installs nothing itself.
- No extra tools. You need an incident report written from `docs/incidents/incident-report-template.md`; read `docs/incidents/blameless-guide.md` first.

Tools are installed **only when a workflow you pick needs them**, and only after you confirm.

## 1. Get Sheen and start the UI

```powershell
git clone https://github.com/Ahmedkhaled1010/Sheen-Knowledge.git
cd <your project folder>
powershell -ExecutionPolicy Bypass -File <path-to>\Sheen-Knowledge\scripts\sheen.ps1
```

Your browser opens on a page only your computer can reach. Click **Sheen Incident** (or **Get started**, then your role).

## 2. Choose a workflow and install what it needs

Open **incident-review**. The page lists what it needs as *Installed* or *Not installed*. Press **Review and install what is missing**, untick anything you do not want, and confirm. Nothing is installed without that confirmation. Then press **Continue to inputs**.

## 3. Fill in the inputs

- **`incident-review`**: `report` = `docs/incidents/report.md` and `folder` = `docs/incidents` (the defaults). It ends with an approval.
- **`incident-followup`**: `report` and `today` (optional): checks that action items have owners and are not overdue.

Required fields are marked and mistakes appear next to the field. Passwords and tokens are typed into password boxes and are never saved.

## 4. Run it

Press **Review**, then **Start the workflow**. Progress appears step by step. If the workflow needs your decision, a box shows what to read with **approve** and **reject**. When the run ends, an optional feedback box appears under the result: answer two quick questions or press **Skip**. Answers stay on your computer (see the [UI guide](../ui/README.md)).

## 5. Review the output

Each check shows as passed or failed on the run screen. At the end an approval box shows the checks and the report, with **approve** and **reject**.

A failing step shows its message on the run screen. Warnings and other findings that do not fail the run are saved in the run details: `.specify\workflows\runs\<run id>\state.json`, under `step_results` > the step > `output`. The run id is shown when the run ends.

## Troubleshooting

| What you see | What to do |
|---|---|
| A warning about blame language, or a missing required section | Blameless reports describe how the system allowed the failure, not who is at fault. Edit the report (see `docs/incidents/blameless-guide.md`) and run again. |
| A secret was found | Remove it from the report and rotate it. The scan fails the run on purpose. |
| The script says no Python was found | Follow the three steps it prints: install `uv`, install Spec Kit, open a new PowerShell window. Nothing is installed for you. |
| `winget did not run` | winget sometimes fails in background windows. Press **Check again**. If nothing needs installing, it is not required. |
| An install failed | Choose **Try again**, **Skip this one** or **Stop here**. The message says what happened. |
| "The local server stopped" | Start `sheen.ps1` again and begin a new run. |
| Not sure what is wrong with your computer | Run `scripts\sheen.ps1 doctor --workflow <id>` for a read-only report (tools, token variables, project, database age, Laya) with the commands to fix what it finds. |

More: [Sheen UI guide](../ui/README.md) · [all quick starts](README.md) · [main README](../../README.md)
