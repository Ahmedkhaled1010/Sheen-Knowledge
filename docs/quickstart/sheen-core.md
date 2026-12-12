# Quick start: Sheen Core (`sheen-core`)

**For:** everyone. The shared base. Every other role bundle includes it. It gives everyone a tool check, a secrets scan, an AI code review and a dependency security review.

## What it provides

| Workflow | What it does | Needs, beyond Sheen's own setup |
|---|---|---|
| `onboarding` | Checks that this computer has the tools Sheen workflows need. Report only. | nothing extra |
| `secrets-scan` | Scans the project for things that look like exposed secrets and fails if it finds any. | nothing extra |
| `code-review` | AI review of the current branch against a base branch. Report only; nothing in your project is changed. | git, Node.js, npm, Open Code Review (`ocr`) and its plugin, and Claude Code signed in with your own account |
| `security-review` | Read-only security review of the project's dependencies, using the Security Review + CVE package in tools/security-review. | Python, the `cryptography` package, the Security Review package and your own signed vulnerability database (a few hundred MB, needs a passphrase you choose) |

## Before you start

- Windows with [uv](https://docs.astral.sh/uv/) and Spec Kit (`specify`) installed. If either is missing, the launcher tells you how; it installs nothing itself.
- No extra tools for `onboarding` and `secrets-scan`. `code-review` needs Claude Code and Node.js. `security-review` needs a one-time database setup (see Troubleshooting).

Tools are installed **only when a workflow you pick needs them**, and only after you confirm.

## 1. Get Sheen and start the UI

```powershell
git clone https://github.com/Ahmedkhaled1010/Sheen-Knowledge.git
cd <your project folder>
powershell -ExecutionPolicy Bypass -File <path-to>\Sheen-Knowledge\scripts\sheen.ps1
```

Your browser opens on a page only your computer can reach. Click **Sheen Core** (or **Get started**, then your role).

## 2. Choose a workflow and install what it needs

Open **onboarding**. The page lists what it needs as *Installed* or *Not installed*. Press **Review and install what is missing**, untick anything you do not want, and confirm. Nothing is installed without that confirmation. Then press **Continue to inputs**.

## 3. Fill in the inputs

- **`onboarding`**: No inputs. Press **Start the workflow**.
- **`secrets-scan`**: No inputs. It scans your project and fails if anything looks like a secret.

Required fields are marked and mistakes appear next to the field. Passwords and tokens are typed into password boxes and are never saved.

## 4. Run it

Press **Review**, then **Start the workflow**. Progress appears step by step. If the workflow needs your decision, a box shows what to read with **approve** and **reject**. When the run ends, an optional feedback box appears under the result: answer two quick questions or press **Skip**. Answers stay on your computer (see the [UI guide](../ui/README.md)).

## 5. Review the output

The run screen shows each step as passed or failed, with the message of a failing step. `secrets-scan` fails the run if it finds anything, and says where. `security-review` writes its output outside your project, under `Documents\Security-Review-Output\`.

A failing step shows its message on the run screen. Warnings and other findings that do not fail the run are saved in the run details: `.specify\workflows\runs\<run id>\state.json`, under `step_results` > the step > `output`. The run id is shown when the run ends.

## Troubleshooting

| What you see | What to do |
|---|---|
| `security-review` says NOT_ASSESSED or the database is missing | The signed vulnerability database is set up per person. Choose it in the install step; the page asks for a passphrase of your choice and keeps it in memory only. |
| `code-review` is blocked on Claude Code | Install Claude Code and sign in yourself (https://claude.com/claude-code). Sheen cannot sign in for you. |
| The script says no Python was found | Follow the three steps it prints: install `uv`, install Spec Kit, open a new PowerShell window. Nothing is installed for you. |
| `winget did not run` | winget sometimes fails in background windows. Press **Check again**. If nothing needs installing, it is not required. |
| An install failed | Choose **Try again**, **Skip this one** or **Stop here**. The message says what happened. |
| "The local server stopped" | Start `sheen.ps1` again and begin a new run. |
| Not sure what is wrong with your computer | Run `scripts\sheen.ps1 doctor --workflow <id>` for a read-only report (tools, token variables, project, database age, Laya) with the commands to fix what it finds. |

More: [Sheen UI guide](../ui/README.md) · [all quick starts](README.md) · [main README](../../README.md)
