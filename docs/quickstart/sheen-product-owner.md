# Quick start: Sheen Product Owner (`sheen-product-owner`)

**For:** product-owner. The product owner bundle: Azure DevOps backlog refinement, story writing with a guarded create, release notes, backlog snapshots and scope-change review.

## What it provides

| Workflow | What it does | Needs, beyond Sheen's own setup |
|---|---|---|
| `backlog-refinement` | Finds backlog stories that are not ready and ranks them. Read-only. | an Azure DevOps token (read) |
| `story-writing` | Takes stories you wrote in Markdown, checks them and creates them in Azure DevOps only after a person approves. Ends with your approval. | an Azure DevOps token (read and write) |
| `release-notes` | Builds release notes from the work items of a release. Read-only against Azure DevOps. | an Azure DevOps token (read) |
| `snapshot-backlog` | Saves the current backlog to a file so you can compare it later with scope change review. Read-only. | an Azure DevOps token (read) |
| `scope-change-review` | Compares two backlog snapshots and fails when an added item has no estimate. | nothing extra |

## Before you start

- Windows with [uv](https://docs.astral.sh/uv/) and Spec Kit (`specify`) installed. If either is missing, the launcher tells you how; it installs nothing itself.
- An Azure DevOps personal access token (your own, organization-scoped). Read-only workflows need **Work Items (Read)**; `story-writing` needs a separate, short-lived **Read & write** token. How to create one: [docs/product/ado-token-setup.md](../product/ado-token-setup.md). `scope-change-review` needs no token.

Tools are installed **only when a workflow you pick needs them**, and only after you confirm.

## 1. Get Sheen and start the UI

```powershell
git clone https://github.com/Ahmedkhaled1010/Sheen-Knowledge.git
cd <your project folder>
powershell -ExecutionPolicy Bypass -File <path-to>\Sheen-Knowledge\scripts\sheen.ps1
```

Your browser opens on a page only your computer can reach. Click **Sheen Product Owner** (or **Get started**, then your role).

## 2. Choose a workflow and install what it needs

Open **backlog-refinement**. The page lists what it needs as *Installed* or *Not installed*. Press **Review and install what is missing**, untick anything you do not want, and confirm. Nothing is installed without that confirmation. Then press **Continue to inputs**.

## 3. Fill in the inputs

- **`backlog-refinement`**: `organization` and `project` (required), and optionally a WIQL query (a sensible default is filled in). The page asks for your token in a password box; it is kept in memory only.
- **`story-writing`**: `organization`, `project` and `stories` (your Markdown file, template in `docs/product/stories-template.md`). Work items are created only after you press **approve**.
- **`release-notes`**: `organization`, `project`, `version` and `wiql`.
- **`snapshot-backlog`**: `organization`, `project`, `wiql` and `out`.
- **`scope-change-review`**: `before` and `after`: two snapshot files. No token.

Required fields are marked and mistakes appear next to the field. Passwords and tokens are typed into password boxes and are never saved.

## 4. Run it

Press **Review**, then **Start the workflow**. Progress appears step by step. If the workflow needs your decision, a box shows what to read with **approve** and **reject**. When the run ends, an optional feedback box appears under the result: answer two quick questions or press **Skip**. Answers stay on your computer (see the [UI guide](../ui/README.md)).

## 5. Review the output

`backlog-refinement` lists the not-ready stories and a ranking in its step result (in the run details). `release-notes` writes to `Documents\Sheen-Release-Notes\` unless you set an output path. `story-writing` stops at an approval box before creating anything.

A failing step shows its message on the run screen. Warnings and other findings that do not fail the run are saved in the run details: `.specify\workflows\runs\<run id>\state.json`, under `step_results` > the step > `output`. The run id is shown when the run ends.

## Troubleshooting

| What you see | What to do |
|---|---|
| "token not set" | Type the token into the page when asked, or set `AZURE_DEVOPS_PAT` in the terminal you started `sheen.ps1` from. It is never shown or saved. |
| 401 or 403 from Azure DevOps | The token is expired, for the wrong organization, or lacks the Work Items scope. Create a new one. |
| The script says no Python was found | Follow the three steps it prints: install `uv`, install Spec Kit, open a new PowerShell window. Nothing is installed for you. |
| `winget did not run` | winget sometimes fails in background windows. Press **Check again**. If nothing needs installing, it is not required. |
| An install failed | Choose **Try again**, **Skip this one** or **Stop here**. The message says what happened. |
| "The local server stopped" | Start `sheen.ps1` again and begin a new run. |
| Not sure what is wrong with your computer | Run `scripts\sheen.ps1 doctor --workflow <id>` for a read-only report (tools, token variables, project, database age, Laya) with the commands to fix what it finds. |

More: [Sheen UI guide](../ui/README.md) · [all quick starts](README.md) · [main README](../../README.md)
