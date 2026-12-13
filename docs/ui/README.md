# Sheen UI

A local web page for running Sheen workflows. It shows what each workflow does, checks what it needs on **your computer**,
installs **only what is missing** (after you say yes), asks for the inputs, and runs it. Windows only for now.

## Start it

Open PowerShell in the project you want to work on, then:

```powershell
powershell -ExecutionPolicy Bypass -File <path-to-sheen-knowledge>\scripts\sheen.ps1
```

Your browser opens on a page that only your computer can reach. It closes itself after 30 idle minutes, or press `Ctrl+C`.
Nothing is installed by starting it.

If the script says no Python was found, follow the three steps it prints (install `uv`, install Spec Kit, open a new window).
You can also use the older all-in-one `scripts\setup.ps1`; both keep working.

## What you do

0. **Landing page.** The first screen introduces Sheen Knowledge: what is inside, how it works, live counts (bundles, workflows, steps and requirements read from this repository) and a list of role bundles. Press **Get started**, or click a role. The **Sheen Knowledge** name in the top bar always brings you back here, and the steps bar above a workflow shows where you are (Requirements, Inputs, Review, Run).
1. **Choose your bundle** (skipped if there is only one). You see its workflows, what you get from them and which tools they can use.
2. **Choose a workflow.** Search by name or topic.
3. **Check requirements.** Each requirement shows *Installed*, *Not installed*, *Needs update* or *Needs your input*.
   - **Review and install what is missing** lists exactly what would be installed, the size, the commands, and a warning where Windows may ask for administrator approval. Tick what you accept. Anything you leave unticked is not touched.
   - Things that cannot be installed automatically (for example signing in to Claude Code) are shown with instructions for you.
   - Tokens (for example an Azure DevOps token) are typed into a password box. They stay in memory for this session only.
4. **Fill in the inputs.** Required and optional fields are marked, files can be picked from your project, and mistakes are shown next to the field. What you typed is kept if you go back.
5. **Review and start.** Nothing runs until you press the button.
6. **Watch it run.** Progress appears step by step. If the workflow needs your approval (a release sign-off, for example) a box shows the file to read with **approve** and **reject**.

## What it will and will not do

- It installs per user whenever possible. If a tool can only be installed for all users, it asks you first and Windows asks for administrator approval.
- It never changes your PATH without a separate tick box.
- It never shows a token or password after you typed it, never writes one to disk, and never puts one in a workflow input (Spec Kit saves inputs in plain text).
- Its web address contains a one-time key. Do not share the address.
- It does not install everything up front, and it does not touch what is already installed.

## When something goes wrong

| What you see | What to do |
|---|---|
| "winget did not run" | winget sometimes fails in background windows. Press **Check again**. If everything it would install is already present it is not required. |
| An install failed | Choose **Try again**, **Skip this one** or **Stop here**. The message says what happened. |
| "this approval cannot be answered here yet" | The workflow's approval step has not been updated for the UI. The message shows the terminal command that finishes it. |
| "The local server stopped" | Run `scripts\sheen.ps1` again; start a new run from the page. |
| A run failed | The failing step and its message are shown. Run details are in the project under `.specify\workflows\runs\`. |

## Check this computer: the doctor

```powershell
scripts\sheen.ps1 doctor                          # whole computer and this project
scripts\sheen.ps1 doctor --workflow test-planning # also: what that workflow needs (a missing item is then a failure)
scripts\sheen.ps1 doctor --json                   # the same report as JSON, for scripts
scripts\sheen.ps1 doctor --tools                  # only the flat list of tools
```

It reads only; it **installs, updates, deletes and writes nothing**, asks you for nothing and never starts a service. One report with an overall status
(`PASS`, `WARN` or `FAIL`; the exit code is 1 only for `FAIL`), and the commands you could run to fix what it found. It checks:

- **Spec Kit:** installed, its version, and that it meets what the Sheen bundles require.
- **Tools:** each tool the workflows can use. A missing tool is a **failure** only for the workflow you named (or for `uv` and Spec Kit); otherwise a warning that says which workflows need it.
- **Project:** whether this folder is a Spec Kit project, and the custom steps, workflows and extensions installed in it.
- **Credentials:** only whether each token variable (for example `AZURE_DEVOPS_PAT`) is set. The value is never read into the report. Missing optional tokens are shown as information; one the named workflow needs is a failure. Whether you are signed in to Claude Code cannot be checked, and it says so.
- **Databases:** the age of the vulnerability database for `security-review`, from the update times the database records. With no database, or times it cannot read, it says **unknown**; it never calls a database fresh without evidence. It does **not** verify signatures; `security-review` does that when it runs.
- **Services:** Laya. The address comes from `.specify\decision\config.yml` (and your `local.yml`), never a built-in one. Result: *healthy* (the `/health` address answers 2xx), *unavailable*, or *not configured*.

For one workflow only (without the rest) use `scripts\sheen.ps1 plan --workflow <id>`.

## Feedback (optional)

When a run ends (completed, failed or stopped at an approval), a small box under the result asks two questions: *Did this workflow help you?* (Yes, Partially, No) and *Did you encounter any problems?* (No, Yes; if Yes you may add a short note).
It never interrupts a run, and **Skip** removes it. Nothing is sent or saved until you press **Send feedback**, and there is one answer per run.

- **Where:** your project, in `.specify\sheen\feedback.jsonl`. It stays on your computer; there is no analytics service and nothing is uploaded. The file is created only when someone sends feedback.
- **What is saved:** time, workflow name, how the run ended, your two answers and the note. **Not** saved: workflow inputs, run ids, file paths, tokens or names.
- **The note** is capped at 300 characters and scrubbed on a best-effort basis (email addresses, token-like text, credentials in web addresses, user names in Windows paths, and any token you typed in this session). Please do not type personal data; no scrubbing is perfect.
- **Review it:** `scripts\sheen.ps1 feedback` (add `--json`, `--last 20`, `--project <path>`), or open the file; each line is one JSON object.
- It is plain text in your project: decide yourself whether to share or commit it (add it to `.gitignore` if you do not want it committed).

For people who add workflows: see [adding-a-workflow.md](adding-a-workflow.md).
