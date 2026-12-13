# Quick start: Sheen Release (`sheen-release`)

**For:** release. The idea-to-release train: one workflow per stage, a tamper-evident release record, and a final check and approval. It depends on `sheen-core`, `sheen-dev`, `sheen-qc` and `sheen-product-owner`. Full explanation: [docs/release/idea-to-release.md](../release/idea-to-release.md).

## What it provides

| Workflow | What it does | Needs, beyond Sheen's own setup |
|---|---|---|
| `release-init` | Creates the release record for a version, listing the stages the release needs. | git |
| `release-stage-define` | Checks that every story tagged for the release has a title and acceptance criteria, with no duplicates. Read-only. | git and an Azure DevOps token (read) |
| `release-stage-build` | Runs the pull request gate and records the result against the current commit. | git and the build tools for your project's stack (dotnet, java with maven or gradle, node with npm) |
| `release-stage-verify` | Runs the regression run and the acceptance check for the release. | git and the build tools for your project's stack (dotnet, java with maven or gradle, node with npm) |
| `release-stage-secure` | Scans the project for exposed secrets and records the result against the current commit. | git |
| `release-stage-package` | Writes the release notes for the version, outside your project. Read-only against Azure DevOps. | git and an Azure DevOps token (read) |
| `release-approve` | Checks the release record, then asks a person to approve the release. Ends with your approval. | git |
| `release-status` | Shows where a release stands: which stages passed, are missing or stale. Read-only. | git |

## Before you start

- Windows with [uv](https://docs.astral.sh/uv/) and Spec Kit (`specify`) installed. If either is missing, the launcher tells you how; it installs nothing itself.
- Git, and a project that is a git repository. The define and package stages need an Azure DevOps read token ([setup](../product/ado-token-setup.md)). The build stage runs `pr-gate`, so it needs your stack's build tools.

Tools are installed **only when a workflow you pick needs them**, and only after you confirm.

## 1. Get Sheen and start the UI

```powershell
git clone https://github.com/Ahmedkhaled1010/Sheen-Knowledge.git
cd <your project folder>
powershell -ExecutionPolicy Bypass -File <path-to>\Sheen-Knowledge\scripts\sheen.ps1
```

Your browser opens on a page only your computer can reach. Click **Sheen Release** (or **Get started**, then your role).

## 2. Choose a workflow and install what it needs

Open **release-init**. The page lists what it needs as *Installed* or *Not installed*. Press **Review and install what is missing**, untick anything you do not want, and confirm. Nothing is installed without that confirmation. Then press **Continue to inputs**.

## 3. Fill in the inputs

- **`release-init`**: `version` (required), for example `1.0.0`. Creates `releases/<version>/record.json` in your project.
- **`release-stage-secure`**: `version`. Runs the secrets scan and records the result against the current commit.
- **`release-status`**: `version`. Shows which stages passed, are missing or stale.
- **`release-approve`**: `version`. Checks the record, then asks you to approve.

Required fields are marked and mistakes appear next to the field. Passwords and tokens are typed into password boxes and are never saved.

## 4. Run it

Press **Review**, then **Start the workflow**. Progress appears step by step. If the workflow needs your decision, a box shows what to read with **approve** and **reject**. When the run ends, an optional feedback box appears under the result: answer two quick questions or press **Skip**. Answers stay on your computer (see the [UI guide](../ui/README.md)).

## 5. Review the output

The release record is `releases/<version>/record.json` in your project. `release-status` lists stages as done, missing or stale. A stage tied to the code goes stale when the code changes; run it again.

A failing step shows its message on the run screen. Warnings and other findings that do not fail the run are saved in the run details: `.specify\workflows\runs\<run id>\state.json`, under `step_results` > the step > `output`. The run id is shown when the run ends.

## Troubleshooting

| What you see | What to do |
|---|---|
| A stage is shown as stale | The code changed after that stage ran. Run the stage again on the current commit. |
| `release-approve` refuses | Some stage is missing or stale. Run `release-status` to see which. |
| The script says no Python was found | Follow the three steps it prints: install `uv`, install Spec Kit, open a new PowerShell window. Nothing is installed for you. |
| `winget did not run` | winget sometimes fails in background windows. Press **Check again**. If nothing needs installing, it is not required. |
| An install failed | Choose **Try again**, **Skip this one** or **Stop here**. The message says what happened. |
| "The local server stopped" | Start `sheen.ps1` again and begin a new run. |
| Not sure what is wrong with your computer | Run `scripts\sheen.ps1 doctor --workflow <id>` for a read-only report (tools, token variables, project, database age, Laya) with the commands to fix what it finds. |

More: [Sheen UI guide](../ui/README.md) · [all quick starts](README.md) · [main README](../../README.md)
