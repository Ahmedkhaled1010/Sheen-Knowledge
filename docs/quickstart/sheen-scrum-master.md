# Quick start: Sheen Scrum Master (`sheen-scrum-master`)

**For:** scrum-master. The scrum master bundle: a sprint planning check, a daily blocked-work and WIP check, a sprint review report and a retrospective action check.

## What it provides

| Workflow | What it does | Needs, beyond Sheen's own setup |
|---|---|---|
| `sprint-planning` | A check to run in sprint planning, before the team commits. Read-only against Azure DevOps. | an Azure DevOps token (read) |
| `daily-scrum` | A quick look at the board for the daily scrum: blocked items with their age and work in progress per person. Read-only. | an Azure DevOps token (read) |
| `sprint-review` | A report for the sprint review meeting: items and points by state, not-done items and unestimated items. Read-only. | an Azure DevOps token (read) |
| `retrospective` | Keeps retrospective actions honest: open, done, overdue and without an owner. No Azure DevOps access needed. | nothing extra |

## Before you start

- Windows with [uv](https://docs.astral.sh/uv/) and Spec Kit (`specify`) installed. If either is missing, the launcher tells you how; it installs nothing itself.
- An Azure DevOps token with **Work Items (Read)** for `sprint-planning`, `daily-scrum` and `sprint-review` ([setup](../product/ado-token-setup.md)). `retrospective` needs no token.

Tools are installed **only when a workflow you pick needs them**, and only after you confirm.

## 1. Get Sheen and start the UI

```powershell
git clone https://github.com/Ahmedkhaled1010/Sheen-Knowledge.git
cd <your project folder>
powershell -ExecutionPolicy Bypass -File <path-to>\Sheen-Knowledge\scripts\sheen.ps1
```

Your browser opens on a page only your computer can reach. Click **Sheen Scrum Master** (or **Get started**, then your role).

## 2. Choose a workflow and install what it needs

Open **retrospective**. The page lists what it needs as *Installed* or *Not installed*. Press **Review and install what is missing**, untick anything you do not want, and confirm. Nothing is installed without that confirmation. Then press **Continue to inputs**.

## 3. Fill in the inputs

- **`retrospective`**: `actions` = `docs/retro/actions.md` (default); optional `previous` and `today`. Template: `docs/scrum/retro-actions-template.md`. No Azure DevOps access.
- **`daily-scrum`**: `organization`, `project` and `iteration`; token in the password box.
- **`sprint-planning`**: also optional `capacity`, `velocity` and `goal`.
- **`sprint-review`**: also optional `name` and `out`.

Required fields are marked and mistakes appear next to the field. Passwords and tokens are typed into password boxes and are never saved.

## 4. Run it

Press **Review**, then **Start the workflow**. Progress appears step by step. If the workflow needs your decision, a box shows what to read with **approve** and **reject**. When the run ends, an optional feedback box appears under the result: answer two quick questions or press **Skip**. Answers stay on your computer (see the [UI guide](../ui/README.md)).

## 5. Review the output

The run screen shows each step as passed or failed. `sprint-review` writes its report to `Documents\Sheen-Sprint-Reports\` unless you set an output path.

A failing step shows its message on the run screen. Warnings and other findings that do not fail the run are saved in the run details: `.specify\workflows\runs\<run id>\state.json`, under `step_results` > the step > `output`. The run id is shown when the run ends.

## Troubleshooting

| What you see | What to do |
|---|---|
| Iteration not found | Type the iteration path exactly as Azure DevOps shows it, for example `MyProject\Sprint 12`. |
| "token not set" | See the product owner note: use the password box on the page. |
| The script says no Python was found | Follow the three steps it prints: install `uv`, install Spec Kit, open a new PowerShell window. Nothing is installed for you. |
| `winget did not run` | winget sometimes fails in background windows. Press **Check again**. If nothing needs installing, it is not required. |
| An install failed | Choose **Try again**, **Skip this one** or **Stop here**. The message says what happened. |
| "The local server stopped" | Start `sheen.ps1` again and begin a new run. |
| Not sure what is wrong with your computer | Run `scripts\sheen.ps1 doctor --workflow <id>` for a read-only report (tools, token variables, project, database age, Laya) with the commands to fix what it finds. |

More: [Sheen UI guide](../ui/README.md) · [all quick starts](README.md) · [main README](../../README.md)
