# Sheen Knowledge bundle

Reusable engineering workflows and custom workflow steps.

## Setup for the `code-review` step (once per machine)

The `code-review` step runs Alibaba Open Code Review (OCR) in delegation mode
through Claude Code, using your own Claude account. No OCR API key is needed.

**Install yourself first** (the script does not install these):

- git 2.41 or later
- Node.js (provides npm)
- Claude Code, signed in
- Spec Kit (`specify` CLI)

**Then run one command from the repo root:**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup-code-review.ps1
```

The script skips anything already installed, and installs:

| What | How |
|---|---|
| `ocr` CLI | `npm install -g @alibaba-group/open-code-review` |
| Claude Code plugin | `open-code-review@open-code-review` |
| The step | `specify workflow step add code-review --dev steps\code-review` |

The read-only permissions the review needs are already in the repo's
`.claude/settings.json`, so nothing to add there.

Check it worked:

```powershell
specify workflow step list     # code-review must appear
ocr --version
```

Run the review workflow (reviews `master...HEAD`):

```powershell
specify workflow run workflows\code-review\workflow.yml
```

After changing the step code, re-run the script with `-Force`.

**Privacy:** code diffs are sent to Anthropic through your Claude account.
