# Quick start: Sheen Knowledge (`sheen-knowledge`)

**For:** developer. The original developer knowledge bundle: an AI code review and a dependency security review. (`sheen-core` has the same two workflows plus a tool check and a secrets scan; most people want `sheen-core` or `sheen-dev` instead.)

## What it provides

| Workflow | What it does | Needs, beyond Sheen's own setup |
|---|---|---|
| `code-review` | AI review of the current branch against a base branch. Report only; nothing in your project is changed. | git, Node.js, npm, Open Code Review (`ocr`) and its plugin, and Claude Code signed in with your own account |
| `security-review` | Read-only security review of the project's dependencies, using the Security Review + CVE package in tools/security-review. | Python, the `cryptography` package, the Security Review package and your own signed vulnerability database (a few hundred MB, needs a passphrase you choose) |

## Before you start

- Windows with [uv](https://docs.astral.sh/uv/) and Spec Kit (`specify`) installed. If either is missing, the launcher tells you how; it installs nothing itself.
- `code-review` needs Git, Node.js, Open Code Review and Claude Code signed in. `security-review` needs your own signed vulnerability database.

Tools are installed **only when a workflow you pick needs them**, and only after you confirm.

## 1. Get Sheen and start the UI

```powershell
git clone https://github.com/Ahmedkhaled1010/Sheen-Knowledge.git
cd <your project folder>
powershell -ExecutionPolicy Bypass -File <path-to>\Sheen-Knowledge\scripts\sheen.ps1
```

Your browser opens on a page only your computer can reach. Click **Sheen Knowledge** (or **Get started**, then your role).

## 2. Choose a workflow and install what it needs

Open **code-review**. The page lists what it needs as *Installed* or *Not installed*. Press **Review and install what is missing**, untick anything you do not want, and confirm. Nothing is installed without that confirmation. Then press **Continue to inputs**.

## 3. Fill in the inputs

- **`code-review`**: `base` = `master` (default): the branch to compare against. Report only; nothing in your project is changed.
- **`security-review`**: No inputs.

Required fields are marked and mistakes appear next to the field. Passwords and tokens are typed into password boxes and are never saved.

## 4. Run it

Press **Review**, then **Start the workflow**. Progress appears step by step. If the workflow needs your decision, a box shows what to read with **approve** and **reject**. When the run ends, an optional feedback box appears under the result: answer two quick questions or press **Skip**. Answers stay on your computer (see the [UI guide](../ui/README.md)).

## 5. Review the output

`code-review` shows as passed or failed on the run screen. `security-review` writes to `Documents\Security-Review-Output\` outside your project.

A failing step shows its message on the run screen. Warnings and other findings that do not fail the run are saved in the run details: `.specify\workflows\runs\<run id>\state.json`, under `step_results` > the step > `output`. The run id is shown when the run ends.

## Troubleshooting

| What you see | What to do |
|---|---|
| `code-review` is blocked on Claude Code | Install Claude Code and sign in yourself. Sheen cannot sign in for you. |
| `base` branch not found | Use the name of your main branch, for example `main`. |
| The script says no Python was found | Follow the three steps it prints: install `uv`, install Spec Kit, open a new PowerShell window. Nothing is installed for you. |
| `winget did not run` | winget sometimes fails in background windows. Press **Check again**. If nothing needs installing, it is not required. |
| An install failed | Choose **Try again**, **Skip this one** or **Stop here**. The message says what happened. |
| "The local server stopped" | Start `sheen.ps1` again and begin a new run. |
| Not sure what is wrong with your computer | Run `scripts\sheen.ps1 doctor --workflow <id>` for a read-only report (tools, token variables, project, database age, Laya) with the commands to fix what it finds. |

More: [Sheen UI guide](../ui/README.md) · [all quick starts](README.md) · [main README](../../README.md)
