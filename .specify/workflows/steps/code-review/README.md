# code-review step

Report-only AI code review for Spec Kit workflows. It uses Alibaba
[Open Code Review](https://github.com/alibaba/open-code-review) (OCR) in
**delegation mode**: OCR picks the files and supplies the review rules, and
Claude Code performs the review with your own Claude account. No OCR API key is
needed, and no files are modified.

## Requirements (each machine, once)

```powershell
git --version                                            # 2.41 or later
npm install -g @alibaba-group/open-code-review           # provides `ocr`
```

In Claude Code:

```
/plugin marketplace add alibaba/open-code-review
/plugin install open-code-review@open-code-review
```

The project's `.claude/settings.json` must allow the read-only commands the
review runs (`ocr delegate preview/rule`, `git --no-pager diff/show/log/blame`).
The review runs non-interactively (`claude -p`), so it cannot ask for approval.

Your code diffs are sent to Anthropic through your Claude account.

## Install the step

```powershell
specify workflow step add code-review --dev steps\code-review
specify workflow step list        # code-review must appear
```

After changing the step code, reinstall with `--force`.

## Usage

```yaml
steps:
  - id: review
    type: code-review
    base: master            # reviews master...HEAD (default: master)
    # to: HEAD              # end of the range (default: HEAD)
    # commit: 92c1d56       # review one commit instead of a range
    # background: "What this change is for"
    # model: sonnet         # Claude model override
    # timeout: 1800         # seconds (default 1800)
    # fail_on_high: true    # fail the step if any High issue is found
```

## Output

| Field | Meaning |
|---|---|
| `report` | The review report (text) |
| `summary` | `{high, medium, total_files, reviewed_files, skipped_files}`, or `null` if Claude did not print the summary line |
| `permission_denials` | Commands the review wanted but was not allowed to run |
| `cost_usd`, `num_turns` | Usage reported by Claude Code |
| `prompt` | The exact prompt sent |

Use it in later steps, for example:

```yaml
- id: gate
  type: if
  condition: "{{ steps.review.output.summary.high > 0 }}"
```
