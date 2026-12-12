# Sheen 15-minute demo: Sign-in 1.0

A small, made-up project to try Sheen from start to finish: requirements, test plan with an approval, test status, acceptance check and a secrets scan.
It needs **no paid service, no account and no token**. Everything runs on your computer.

## What is in this folder

| File | What it stands for |
|---|---|
| `docs/requirements.md` | The requirements of a sign-in feature (one is deliberately vague) |
| `docs/acceptance-criteria.md` | Three acceptance criteria, AC-1 to AC-3 |
| `docs/qc/test-plan.md` | A test plan that covers all three criteria (4 cases) |
| `docs/qc/manual-results.json` | The tester's record for the one manual case, TC-3 |
| `results/TEST-signin.xml` | A **sample** result file that stands in for your CI test results |
| `src/signin.py` | A tiny piece of code the above is about (the workflows here do not run it) |

## Before you start

- Windows, [uv](https://docs.astral.sh/uv/) and Spec Kit (`specify`) installed. If one is missing, the launcher prints what to do and installs nothing.
- Git installed. You do not need to commit anything.
- A copy of Sheen-Knowledge: `git clone https://github.com/Ahmedkhaled1010/Sheen-Knowledge.git`

Not needed, and not used here: Claude Code, Azure DevOps, Laya, the vulnerability database. Those belong to other workflows (see the [quick starts](../docs/quickstart/README.md)). The doctor in part 6 reports them as optional.

## Set up (2 minutes)

Work in a **copy**, so the demo never changes your clone:

```powershell
Copy-Item -Recurse <path-to>\Sheen-Knowledge\demo C:\sheen-demo
cd C:\sheen-demo
git init
powershell -ExecutionPolicy Bypass -File <path-to>\Sheen-Knowledge\scripts\sheen.ps1
```

Your browser opens on the Sheen landing page. Nothing has been installed yet.

## Walkthrough

### 1. Requirements check, with dependency detection and install (3 min)

1. Click **Get started**, then **Sheen Analyst**, then **Requirements analysis**.
2. The page lists what the workflow needs. `uv` and `specify` should show *Installed*. **Spec Kit project (.specify folder)**, the **step** `requirements-lint` and the **workflow** show *Not installed*. This is the dependency detection.
3. Press **Review and install what is missing**. Read the list, then confirm. Only the missing items are installed, into this folder (`.specify`, and a `.claude` folder that Spec Kit adds with its skills).
4. Press **Continue to inputs**. `file` is already `docs/requirements.md`. Press **Review**, then **Start the workflow**.

**Expected:** the run ends as **Completed**, with `✔ lint`.
**Look at the output:** the run screen shows only passed or failed. The findings are in the run details. Open `.specify\workflows\runs\<run id>\state.json` (the run id is shown at the end) and find `REQ-4`: it has a *vague-wording* warning ("user-friendly") and an info note about "should". The warning does not fail the run. Optional: edit `docs/requirements.md` so REQ-4 says what a test can check, and run again.

### 2. Test plan with an approval (3 min)

1. Back to the bundles, **Sheen QC**, **Test planning**. Install what is missing (the `testplan-lint` step and the workflow).
2. Inputs are already `docs/qc/test-plan.md` and `docs/acceptance-criteria.md`. Start it.

**Expected:** the run pauses at **approve**. A box shows the summary ("4 cases (3 automated, 1 manual); 3 of 3 criteria covered; 0 high, 0 warn") and the plan, with **approve** and **reject**.

Press **reject** first: the run ends as **Stopped at an approval**. Run it again and press **approve**: **Completed**.

### 3. Test execution status (2 min)

1. **Test execution status**. Leave `manual` empty and start it.
   **Expected: Failed.** "3 of 4 cases passed, 0 failed, 1 not run; NOT ready to exit." Case TC-3 is manual and has no record yet. A planned case with no result never counts as passed.
2. Run it again and set `manual` to `docs/qc/manual-results.json` (use the file picker).
   **Expected: Completed.**

### 4. Acceptance verification (1 min)

**Acceptance verification** with the default inputs. **Expected: Completed.** Each criterion is verified because a passing test carries its id (`AC-1_TC-1_…` in `results/TEST-signin.xml`).

### 5. Secrets scan (2 min)

1. **Sheen Core**, **Secrets scan**, install what is missing, start. **Expected: Completed.**
2. Create a file with a made-up key (written in two pieces so no scanner flags this page):
   ```powershell
   Set-Content src\leak.txt ('aws_key = ' + 'AKIA' + 'IOSFODNN7EXAMPLE')
   ```
   Run the workflow again. **Expected: Failed.** "1 possible secret(s) found in 1 file(s). Values are not shown."
3. Delete the file: `Remove-Item src\leak.txt`.

### 6. Doctor and feedback (1 min)

- In another PowerShell window, in the demo folder: `<path-to>\Sheen-Knowledge\scripts\sheen.ps1 doctor --workflow secrets-scan`.
  **Expected:** a report with an overall status and one line per check. It changes nothing and never prints a token. Missing optional tools such as `ocr` only warn; a token you have not set, for example `AZURE_DEVOPS_PAT`, is information, because no demo workflow needs it.
- After any run in the page, a small **How did it go?** box appears under the result. Answer it or press **Skip**. If you send it, review what was saved with `<path-to>\Sheen-Knowledge\scripts\sheen.ps1 feedback`. It is stored only in `.specify\sheen\feedback.jsonl` in the demo folder.

## Suggested 15-minute plan

| Minutes | Part |
|---|---|
| 0-2 | Set up and start the UI |
| 2-5 | 1. Requirements check and install |
| 5-8 | 2. Test plan and approval |
| 8-10 | 3. Test execution status (fail, then pass) |
| 10-11 | 4. Acceptance verification |
| 11-13 | 5. Secrets scan (pass, then fail) |
| 13-15 | 6. Doctor and feedback; look at `.specify\workflows\runs` |

## Optional integrations (need credentials; not part of this demo)

- **Code review** needs Claude Code signed in with your own account.
- **Backlog, sprint and release-notes workflows** need your own Azure DevOps token ([setup](../docs/product/ado-token-setup.md)).
- **Security review** needs a vulnerability database signed with a passphrase you choose.

## Troubleshooting

| What you see | What to do |
|---|---|
| The script says no Python was found | Follow the three steps it prints (install `uv`, install Spec Kit, open a new window). |
| "winget did not run" | Press **Check again**. If nothing needs installing, it is not required. |
| The secrets scan completes even with `leak.txt` | Run it from the folder where you ran `git init`, and check the file is under it. |
| A workflow is not in the list | Pick the right bundle first (analyst, qc, core as above). |
| An approval box does not appear | Make sure you started **Test planning**; the other workflows here do not ask for approval. |
| To start over | Delete `C:\sheen-demo` and copy the demo folder again. |

More: [Sheen UI guide](../docs/ui/README.md) · [quick starts](../docs/quickstart/README.md)
