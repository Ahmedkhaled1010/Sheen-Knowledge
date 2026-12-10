"""Spec Kit workflow step: create Azure DevOps work items.

SAFE BY DEFAULT. ``mode`` is one of:

* ``preview``  (default) builds and returns the exact requests it WOULD send and
               makes no network call at all.
* ``validate`` sends each item with ``validateOnly=true``: Azure DevOps checks
               the item against its rules and creates nothing.
* ``create``   really creates the items. It needs ``confirm: true``, which a
               workflow should set only after a human approved the preview.

Other safeguards: at most ``max_items`` items (default 25), items whose exact
title already exists as the same type are skipped (``skip_existing``), the run
stops at the first failure, every created item carries a marker tag, and
nothing is ever updated or deleted.

Security is the same as ``ado-query``: the personal access token comes from an
environment variable, is never printed, redirects are refused, HTTPS only. Use
an organization-scoped PAT with ``vso.work_write`` (create) and keep its life short.
The client code below is a copy of ``steps/ado-query`` (each step installs on its own).
"""

from __future__ import annotations

import base64
import html
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_API = "7.1"
_TIMEOUT = 60
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}
_MODES = ("preview", "validate", "create")
_MAX_TITLE = 255
_PRESETS = {
    "agile": {"points": "Microsoft.VSTS.Scheduling.StoryPoints", "acceptance_criteria": "Microsoft.VSTS.Common.AcceptanceCriteria"},
    "scrum": {"points": "Microsoft.VSTS.Scheduling.Effort", "acceptance_criteria": "Microsoft.VSTS.Common.AcceptanceCriteria"},
    "basic": {"points": "Microsoft.VSTS.Scheduling.Effort"},
}
_FIXED = {"description": "System.Description", "priority": "Microsoft.VSTS.Common.Priority",
          "area_path": "System.AreaPath", "iteration_path": "System.IterationPath"}


class AdoError(RuntimeError):
    """An error that is safe to show (never contains the PAT)."""


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def base_url(config: dict[str, Any]) -> str:
    explicit, org = config.get("base_url"), config.get("organization")
    if explicit:
        p = urllib.parse.urlparse(explicit)
        if p.username or p.password:
            raise AdoError("base_url must not contain credentials.")
        if p.scheme != "https" and not (p.scheme == "http" and (p.hostname or "") in _LOOPBACK):
            raise AdoError("base_url must be https (plain http is allowed only for localhost).")
        return explicit.rstrip("/")
    if not org:
        raise AdoError("give 'organization' (or 'base_url').")
    return "https://dev.azure.com/" + urllib.parse.quote(str(org), safe="")


def get_pat(config: dict[str, Any]) -> str:
    name = config.get("pat_env", "AZURE_DEVOPS_PAT")
    pat = os.environ.get(name, "")
    if not pat:
        raise AdoError(f"environment variable {name} is not set. Create your own organization-scoped personal access token "
                       "with the minimum scope and set it in your shell. Never put it in a workflow file.")
    return pat


def call(method: str, url: str, pat: str, body: Any = None, content_type: str = "application/json",
         retries: int = 3, sleep=None) -> Any:  # noqa: ANN001
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Authorization": "Basic " + base64.b64encode((":" + pat).encode("utf-8")).decode("ascii"),
               "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = content_type
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with _OPENER.open(req, timeout=_TIMEOUT) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            code = exc.code
            read_only = method == "GET" or "/wiql" in url          # a create is never retried automatically
            if code == 429 and attempt < retries and read_only:
                try:
                    wait = min(float(exc.headers.get("Retry-After", "2")), 30.0)
                except ValueError:
                    wait = 2.0
                (sleep or time.sleep)(wait)
                continue
            if 300 <= code < 400:
                host = urllib.parse.urlparse(exc.headers.get("Location", "")).hostname or "another location"
                raise AdoError(f"unexpected redirect to {host} refused; the token was not sent there.") from None
            snippet = ""
            try:
                snippet = exc.read().decode("utf-8", errors="replace")[:300].replace(pat, "***")
            except OSError:
                pass
            hints = {401: "authentication failed: the token is missing, expired, revoked or for another organization.",
                     403: "permission denied: the token lacks the needed scope (vso.work to read, vso.work_write to create).",
                     404: "not found: check the organization and project.",
                     429: "rate limited by Azure DevOps; try again later."}
            raise AdoError(f"HTTP {code}: {hints.get(code, 'request failed')} {snippet}".strip()) from None
        except urllib.error.URLError as exc:
            raise AdoError(f"could not reach Azure DevOps: {str(exc.reason)[:120]}") from None
        except ValueError:
            raise AdoError("Azure DevOps returned a response that is not JSON.") from None
    raise AdoError("gave up after repeated rate limiting.")


def wiql_quote(value: str) -> str:
    return value.replace("'", "''")


def _paragraphs(text: str) -> str:
    return "".join(f"<div>{html.escape(line)}</div>" for line in text.splitlines() if line.strip()) or ""


def build_payload(item: dict[str, Any], mapping: dict[str, str], defaults: dict[str, Any], marker: str) -> list[dict[str, Any]]:
    def op(ref: str, value: Any) -> dict[str, Any]:
        return {"op": "add", "path": f"/fields/{ref}", "value": value}

    ops = [op("System.Title", item["title"])]
    if item.get("description"):
        ops.append(op(mapping["description"], _paragraphs(str(item["description"]))))
    if item.get("acceptance_criteria") and "acceptance_criteria" in mapping:
        crit = item["acceptance_criteria"]
        text = "\n".join(crit) if isinstance(crit, list) else str(crit)
        ops.append(op(mapping["acceptance_criteria"], _paragraphs(text)))
    if item.get("points") is not None and "points" in mapping:
        ops.append(op(mapping["points"], item["points"]))
    if item.get("priority") is not None:
        ops.append(op(mapping["priority"], item["priority"]))
    for key in ("area_path", "iteration_path"):
        value = item.get(key) or defaults.get(key)
        if value:
            ops.append(op(mapping[key], value))
    tags = [str(t).strip() for t in (item.get("tags") or []) if str(t).strip()]
    if marker and marker not in tags:
        tags.append(marker)
    if tags:
        ops.append(op("System.Tags", "; ".join(tags)))
    return ops


def validate_items(items: Any, max_items: int) -> list[dict[str, Any]]:
    if not isinstance(items, list) or not items:
        raise AdoError("'items' must be a non-empty list (for example the stories output of story-lint).")
    if len(items) > max_items:
        raise AdoError(f"{len(items)} items is more than max_items ({max_items}). Raise max_items on purpose, or split the run.")
    seen: set[tuple[str, str]] = set()
    for n, it in enumerate(items, 1):
        if not isinstance(it, dict) or not isinstance(it.get("title"), str) or not it["title"].strip():
            raise AdoError(f"item #{n} has no title.")
        if len(it["title"]) > _MAX_TITLE:
            raise AdoError(f"item #{n} title is longer than {_MAX_TITLE} characters.")
        key = (str(it.get("type") or ""), it["title"].strip().lower())
        if key in seen:
            raise AdoError(f"item #{n} repeats the title {it['title']!r}; titles must be unique within one run.")
        seen.add(key)
    return items


class AdoCreateStep(StepBase):
    """Create work items, preview first."""

    type_key = "ado-create"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"ado-create step {config.get('id', '?')!r}"
        if not config.get("organization") and not config.get("base_url"):
            errors.append(f"{label}: give 'organization' (or 'base_url').")
        if not isinstance(config.get("project"), str) or not config.get("project"):
            errors.append(f"{label}: 'project' is required.")
        if config.get("mode", "preview") not in _MODES:
            errors.append(f"{label}: 'mode' must be one of {list(_MODES)}.")
        for key in ("confirm", "skip_existing"):
            if not isinstance(config.get(key, False), bool):
                errors.append(f"{label}: '{key}' must be true or false.")
        mi = config.get("max_items", 25)
        if isinstance(mi, bool) or not isinstance(mi, int) or not 1 <= mi <= 200:
            errors.append(f"{label}: 'max_items' must be an integer from 1 to 200.")
        if config.get("process", "agile") not in _PRESETS:
            errors.append(f"{label}: 'process' must be one of {sorted(_PRESETS)}.")
        for key in ("organization", "base_url", "pat_env", "type", "tag", "area_path", "iteration_path"):
            if key in config and not isinstance(config[key], str):
                errors.append(f"{label}: '{key}' must be a string.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        created: list[dict[str, Any]] = []
        try:
            errors = self.validate(config)
            if errors:
                raise AdoError("\n".join(errors))
            cfg = {k: _render(v, context) for k, v in config.items()}
            mode = cfg.get("mode", "preview")
            if mode == "create" and cfg.get("confirm") is not True:
                raise AdoError("mode 'create' needs confirm: true, set only after a person approved the preview.")
            items = validate_items(cfg.get("items"), cfg.get("max_items", 25))
            base, project = base_url(cfg), cfg["project"]
            proj = urllib.parse.quote(project, safe="")
            mapping = {**_FIXED, **_PRESETS.get(cfg.get("process", "agile"), {})}
            marker = cfg.get("tag", "created-by-sheen")
            defaults = {"area_path": cfg.get("area_path"), "iteration_path": cfg.get("iteration_path")}
            default_type = cfg.get("type", "User Story")
            pat = get_pat(cfg) if mode != "preview" else ""

            for it in items:
                wtype = it.get("type") or default_type
                payload = build_payload(it, mapping, defaults, marker)
                url = f"{base}/{proj}/_apis/wit/workitems/{urllib.parse.quote('$' + wtype, safe='$')}?api-version={_API}"
                row: dict[str, Any] = {"title": it["title"], "type": wtype}
                if mode == "preview":
                    row.update({"action": "would_create", "existence_checked": False,
                                "request": {"method": "POST", "url": url, "content_type": "application/json-patch+json", "body": payload}})
                    created.append(row)
                    continue
                if cfg.get("skip_existing", True):
                    q = ("SELECT [System.Id] FROM WorkItems WHERE [System.TeamProject] = '" + wiql_quote(project) +
                         "' AND [System.WorkItemType] = '" + wiql_quote(wtype) + "' AND [System.Title] = '" + wiql_quote(it["title"]) + "'")
                    found = call("POST", f"{base}/{proj}/_apis/wit/wiql?api-version={_API}&$top=1", pat, {"query": q}).get("workItems", [])
                    if found:
                        row.update({"action": "skipped_existing", "id": found[0].get("id")})
                        created.append(row)
                        continue
                resp = call("POST", url + ("&validateOnly=true" if mode == "validate" else ""), pat, payload, "application/json-patch+json")
                if mode == "validate":
                    row["action"] = "validated"
                else:
                    wid = resp.get("id")
                    row.update({"action": "created", "id": wid, "url": f"{base}/{proj}/_workitems/edit/{wid}"})
                created.append(row)

            counts: dict[str, int] = {}
            for r in created:
                counts[r["action"]] = counts.get(r["action"], 0) + 1
            output = {"mode": mode, "results": created, "counts": counts, "total": len(items),
                      "summary": ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in counts.items()),
                      "note": "Preview makes no network call and does not check for existing items. Nothing is ever updated or deleted."}
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except AdoError as exc:
            return StepResult(status=StepStatus.FAILED,
                              output={"results": created, "partial": bool(created)} if created else None,
                              error=f"ado-create step {step_id!r} failed: {exc}" + (f" ({len(created)} item(s) were handled before the failure.)" if created else ""))
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"ado-create step {step_id!r} failed: {type(exc).__name__}")
