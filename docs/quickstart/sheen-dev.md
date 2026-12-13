# Quick start: Sheen Dev (`sheen-dev`)

**For:** developer. The developer bundle for .NET, Java (Maven and Gradle) and Angular projects. It has one workflow, `pr-gate`, a ready-to-merge check.

## What it provides

| Workflow | What it does | Needs, beyond Sheen's own setup |
|---|---|---|
| `pr-gate` | One ready-to-merge check: build, test, lint, secrets scan and quality gate for .NET, Maven, Gradle and Angular projects. | nothing extra |

## Before you start

- Windows with [uv](https://docs.astral.sh/uv/) and Spec Kit (`specify`) installed. If either is missing, the launcher tells you how; it installs nothing itself.
- What `pr-gate` needs depends on your project's stack. It detects .NET, Maven, Gradle or Angular and needs the matching tool (`dotnet`, `java` with `mvn` or `gradle`, `node` with `npm`). Run the workflow page's check to see exactly which.

Tools are installed **only when a workflow you pick needs them**, and only after you confirm.

## 1. Get Sheen and start the UI

```powershell
git clone https://github.com/Ahmedkhaled1010/Sheen-Knowledge.git
cd <your project folder>
powershell -ExecutionPolicy Bypass -File <path-to>\Sheen-Knowledge\scripts\sheen.ps1
```

Your browser opens on a page only your computer can reach. Click **Sheen Dev** (or **Get started**, then your role).

## 2. Choose a workflow and install what it needs

Open **pr-gate**. The page lists what it needs as *Installed* or *Not installed*. Press **Review and install what is missing**, untick anything you do not want, and confirm. Nothing is installed without that confirmation. Then press **Continue to inputs**.

## 3. Fill in the inputs

- **`pr-gate`**: No inputs. Start it from your project folder; it detects the stack, then builds, tests, lints, scans for secrets and applies the quality gate.

Required fields are marked and mistakes appear next to the field. Passwords and tokens are typed into password boxes and are never saved.

## 4. Run it

Press **Review**, then **Start the workflow**. Progress appears step by step. If the workflow needs your decision, a box shows what to read with **approve** and **reject**. When the run ends, an optional feedback box appears under the result: answer two quick questions or press **Skip**. Answers stay on your computer (see the [UI guide](../ui/README.md)).

## 5. Review the output

Each stage (detect, build, secrets, gate) shows as passed or failed on the run screen. A failing build, test or secret fails the run and the message says which.

A failing step shows its message on the run screen. Warnings and other findings that do not fail the run are saved in the run details: `.specify\workflows\runs\<run id>\state.json`, under `step_results` > the step > `output`. The run id is shown when the run ends.

## Troubleshooting

| What you see | What to do |
|---|---|
| "No supported project found" or the wrong stack | Start `sheen.ps1` from the project folder that contains your solution, `pom.xml`, `build.gradle` or `package.json`. |
| A build tool is missing | The workflow page lists it. Install it from the page, or install it yourself and press **Check again**. |
| The script says no Python was found | Follow the three steps it prints: install `uv`, install Spec Kit, open a new PowerShell window. Nothing is installed for you. |
| `winget did not run` | winget sometimes fails in background windows. Press **Check again**. If nothing needs installing, it is not required. |
| An install failed | Choose **Try again**, **Skip this one** or **Stop here**. The message says what happened. |
| "The local server stopped" | Start `sheen.ps1` again and begin a new run. |
| Not sure what is wrong with your computer | Run `scripts\sheen.ps1 doctor --workflow <id>` for a read-only report (tools, token variables, project, database age, Laya) with the commands to fix what it finds. |

More: [Sheen UI guide](../ui/README.md) · [all quick starts](README.md) · [main README](../../README.md)
