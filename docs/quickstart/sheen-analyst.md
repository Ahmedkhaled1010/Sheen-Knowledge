# Quick start: Sheen Analyst (`sheen-analyst`)

**For:** analyst. The analyst bundle: requirements checks, data profiling and calculation re-checks, a personal-data scan and minimizer, and report review.

## What it provides

| Workflow | What it does | Needs, beyond Sheen's own setup |
|---|---|---|
| `data-analysis` | Checks an analysis end to end: no personal data, usable data, figures that recompute and a report that states its assumptions. | nothing extra |
| `report-review` | A second check of a finished analysis report: recomputes the figures and checks the wording. | nothing extra |
| `requirements-analysis` | Checks a requirements document before it goes to design or development. | nothing extra |
| `minimize-data` | Makes a safer copy of a CSV before analysis, with personal-data columns removed. | nothing extra |

## Before you start

- Windows with [uv](https://docs.astral.sh/uv/) and Spec Kit (`specify`) installed. If either is missing, the launcher tells you how; it installs nothing itself.
- No extra tools. `requirements-analysis`, `data-analysis`, `report-review` and `minimize-data` read files from your project.

Tools are installed **only when a workflow you pick needs them**, and only after you confirm.

## 1. Get Sheen and start the UI

```powershell
git clone https://github.com/Ahmedkhaled1010/Sheen-Knowledge.git
cd <your project folder>
powershell -ExecutionPolicy Bypass -File <path-to>\Sheen-Knowledge\scripts\sheen.ps1
```

Your browser opens on a page only your computer can reach. Click **Sheen Analyst** (or **Get started**, then your role).

## 2. Choose a workflow and install what it needs

Open **requirements-analysis**. The page lists what it needs as *Installed* or *Not installed*. Press **Review and install what is missing**, untick anything you do not want, and confirm. Nothing is installed without that confirmation. Then press **Continue to inputs**.

## 3. Fill in the inputs

- **`requirements-analysis`**: `file` = `docs/requirements.md` (the default). Pick another file from the page if yours has a different name.
- **`minimize-data`**: `data` = `analysis/data.csv` (default) and `out` (required): where to write the safer copy. Choose a folder outside your project.
- **`data-analysis`**: `data`, `report` and `checks` files.
- **`report-review`**: `report` and `checks`.

Required fields are marked and mistakes appear next to the field. Passwords and tokens are typed into password boxes and are never saved.

## 4. Run it

Press **Review**, then **Start the workflow**. Progress appears step by step. If the workflow needs your decision, a box shows what to read with **approve** and **reject**. When the run ends, an optional feedback box appears under the result: answer two quick questions or press **Skip**. Answers stay on your computer (see the [UI guide](../ui/README.md)).

## 5. Review the output

The run screen shows each step as passed or failed. `minimize-data` writes a copy of your CSV, with personal-data columns removed, to the `out` path you chose; the original is not changed.

A failing step shows its message on the run screen. Warnings and other findings that do not fail the run are saved in the run details: `.specify\workflows\runs\<run id>\state.json`, under `step_results` > the step > `output`. The run id is shown when the run ends.

## Troubleshooting

| What you see | What to do |
|---|---|
| A file input is empty or wrong | Inputs are paths relative to your project. Use the file picker on the page, or type the path. |
| `minimize-data` asks for `out` | It is required, so the safer copy never overwrites your data. |
| The script says no Python was found | Follow the three steps it prints: install `uv`, install Spec Kit, open a new PowerShell window. Nothing is installed for you. |
| `winget did not run` | winget sometimes fails in background windows. Press **Check again**. If nothing needs installing, it is not required. |
| An install failed | Choose **Try again**, **Skip this one** or **Stop here**. The message says what happened. |
| "The local server stopped" | Start `sheen.ps1` again and begin a new run. |
| Not sure what is wrong with your computer | Run `scripts\sheen.ps1 doctor --workflow <id>` for a read-only report (tools, token variables, project, database age, Laya) with the commands to fix what it finds. |

More: [Sheen UI guide](../ui/README.md) · [all quick starts](README.md) · [main README](../../README.md)
