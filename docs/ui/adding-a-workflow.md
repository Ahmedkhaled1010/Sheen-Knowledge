# Adding or changing a workflow (so the UI can show, check and run it)

The UI reads files in this repository. It has no list of workflows of its own: a workflow appears when the three things below are in place.

## 1. The workflow file: `workflows/<id>/workflow.yml`

Normal Spec Kit workflow, plus an `x-sheen` block (ignored by Spec Kit) that says how it is shown:

```yaml
x-sheen:
  title: Test planning                       # shown on cards and pages
  category: QC                               # the group it appears under
  summary: One sentence: what it does.
  solves: The problem it removes.
  benefits:                                  # 1-3 short, factual points
    - Every acceptance criterion must be covered by a test case
```

If `x-sheen` is missing the UI falls back to the workflow `name` and the first paragraph of its `README.md`, but the guard test fails: say it properly.

**Inputs.** Each entry under `inputs:` becomes a form field. `type` (string, number, boolean), `enum`, `default`, `required` and `prompt` (shown as help text) are used. Add a `ui:` line only when the default field is not right:

| Hint | Effect |
|---|---|
| `ui: {widget: file, glob: '*.md'}` | File box with suggestions from the project. The file must exist **inside the project**. |
| `ui: {widget: folder}` | Same, for a folder inside the project. |
| `ui: {widget: multiline}` | Large text box (queries, goals). |
| `ui: {placeholder: '1.4.0'}` | Example text. |
| `ui: {detect: git-branch}` | Filled in automatically. Also `project-name`, `project-path`, `latest-file:<glob>`. |

Paths that point **outside** the project (an output folder, a snapshot from another run) must stay plain text.

**Never make a secret an input.** Spec Kit saves inputs in plain text under `.specify/workflows/runs/`. Tokens are environment variables, described in `registry/tools.yml` (step 3).

**Approval steps (`gate`).** To let the UI answer it, add `verdict_input: verdict` to the gate and declare an optional input:

```yaml
inputs:
  verdict:
    type: string
    enum: [approve, reject]          # must contain every option of the gate
    prompt: "Leave empty. The approval is asked at the approval step"
steps:
  - id: approve
    type: gate
    options: [approve, reject]
    verdict_input: verdict
    on_reject: abort
```

Give `verdict` **no default and do not make it required**: then a terminal run still asks the question exactly as before. A gate without `verdict_input` still works in a terminal, and the UI tells the person to finish it there.

## 2. What its steps need: `registry/steps.yml`

A workflow's requirements are **derived from the step types it uses** (including workflows it calls). Only add a line when you add a **new step type**:

```yaml
steps:
  my-new-step: [git, python]     # ids from registry/tools.yml; [] if it needs nothing beyond Spec Kit
```

Built-in Spec Kit steps (gate, shell, command, ...) are listed under `builtin:`. A requirement that belongs to one workflow only can be added with `x-sheen: {requires: {extra: [tool-id]}}`.

## 3. A new dependency: `registry/tools.yml`

Describe it **once**; every workflow that needs it shares the entry, and it is installed at most once.

```yaml
tools:
  my-tool:
    title: My tool
    kind: tool                    # tool | package | component | service | data | secret | manual
    detect: {command: mytool, args: ["--version"], pattern: 'v(\d+\.\d+\.\d+)'}
    min_version: "2.0"
    needs: [winget]               # must be present first
    install: {provider: winget, id: Vendor.MyTool}
    size_mb: 40                   # shown before the person confirms
    admin: unknown                # true | false | unknown: may it ask for administrator rights?
```

Installers (`provider`): `winget`, `npm-global`, `pip`, `claude-plugin`, `command`, `download-zip` (checksum required), `signed-database`, `laya`, `manual` (shows instructions). The field list at the top of the file is the reference. For a secret use `kind: secret` with `detect: {env: MY_TOKEN}`: the UI asks for it in a password box and passes it to the run only through the environment.

Prefer a per-user install and set `admin` honestly. Do not add an installer that runs an unverified download.

## 4. Check your work

```powershell
scripts\sheen.ps1 check                     # registry consistent? (unknown tools, missing steps, cycles)
scripts\sheen.ps1 plan --workflow <id> --project <a test project>
cd tools\sheen-ui\tests
python -B -m unittest test_metadata         # every workflow described, every approval answerable
```

Then open the UI, pick the workflow, and run it once on a throwaway project.
