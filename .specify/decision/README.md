# Decision step: backend setup

The Decision workflow step (`type: decision`) needs a running backend before any
workflow that uses it can run. This project uses a **Laya server on your own
computer** at `http://127.0.0.1:8000` (see `config.yml`).

Your Spec Kit install needs no extra packages. Laya and its heavy ML dependencies
(Torch, model files) go into a separate folder, outside this repository.

## One-time setup (Windows PowerShell)

Requires [uv](https://docs.astral.sh/uv/). Downloads about 1–1.5 GB of packages,
plus about 0.8 GB of model files on first start. Use any drive; `E:\laya` is only
an example.

```powershell
New-Item -ItemType Directory -Force E:\laya | Out-Null
uv venv E:\laya\.venv --python 3.12
uv pip install --python E:\laya\.venv\Scripts\python.exe "laya[serve]==0.5.13" --torch-backend=cpu
```

## Start the server (each session)

Run this in its own PowerShell window and keep the window open:

```powershell
$env:LAYA_HOST          = "127.0.0.1"
$env:LAYA_PORT          = "8000"
$env:LAYA_MODELS        = "english"
$env:LAYA_DEFAULT_MODEL = "english"
$env:HF_HOME            = "E:\laya\hf-cache"
E:\laya\.venv\Scripts\laya-serve.exe
```

- The first start downloads the model. Wait until the server reports that it is listening.
- After the model is downloaded, add `$env:HF_HUB_OFFLINE = "1"` to run without internet.
- **Do not set `LAYA_JEV_STRICT`.** It removes the `usage.truncated` field that the
  step uses to warn you that your input was cut.

## Check that the server works

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

This only proves the server is running. To prove it can answer a decision,
run any workflow that contains a `decision` step. The run is good when its
status is `completed`.

## Personal overrides

To use a different port or server on your machine only, create
`.specify/decision/local.yml`. It is git-ignored, and its values take priority
over `config.yml`:

```yaml
backend:
  adapter: laya
  mode: http
  endpoint: http://127.0.0.1:8001
```

Never put API keys in either file. Keys are read only from environment variables.

## Limits

- The step cuts Laya input to about 2,000 characters (512 tokens) and prints a
  warning when it does. Keep `state` short and use `files:` sparingly.
- The server handles one request at a time on CPU, so each answer takes a few seconds.
- When a shared team server is available, only the `endpoint` in `config.yml` will
  change, and nobody will need a local install.
