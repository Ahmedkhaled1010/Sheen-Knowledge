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

Check this computer without the page: `scripts\sheen.ps1 doctor` (everything) or `scripts\sheen.ps1 plan --workflow <id>` (one workflow).

For people who add workflows: see [adding-a-workflow.md](adding-a-workflow.md).
