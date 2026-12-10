"""Spec Kit workflow step: Azure DevOps work item query (read only).

Runs a WIQL query and returns the matching work items, normalized.

Security
* The personal access token (PAT) is read from an environment variable
  (default ``AZURE_DEVOPS_PAT``). It is never taken from the workflow file,
  never printed, never written to output, and removed from any error text.
* Redirects are NOT followed, so the token can never be forwarded to another host.
* HTTPS only (plain HTTP is allowed solely for loopback hosts, for tests).
* Use an organization-scoped PAT with the minimum scope: ``vso.work`` (read).

Endpoints (Azure DevOps REST, api-version 7.1):
  POST {base}/{project}/_apis/wit/wiql
  GET  {base}/{project}/_apis/wit/workitems?ids=...&fields=...   (max 200 ids per call)

Field names for story points, acceptance criteria and similar depend on the
process template. ``process`` selects a preset (agile, scrum, basic) and
``field_map`` overrides any field. The presets are NOT verified against your
organization; a wrong field name makes Azure DevOps answer with an error.
"""

from __future__ import annotations

import base64
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_API = "7.1"
_BATCH = 200
_TIMEOUT = 60
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}

_CORE = {
    "type": "System.WorkItemType", "title": "System.Title", "state": "System.State",
    "assigned_to": "System.AssignedTo", "tags": "System.Tags", "iteration": "System.IterationPath",
    "priority": "Microsoft.VSTS.Common.Priority", "description": "System.Description",
}
_PRESETS = {
    "agile": {"points": "Microsoft.VSTS.Scheduling.StoryPoints", "acceptance_criteria": "Microsoft.VSTS.Common.AcceptanceCriteria",
              "business_value": "Microsoft.VSTS.Common.BusinessValue", "time_criticality": "Microsoft.VSTS.Common.TimeCriticality"},
    "scrum": {"points": "Microsoft.VSTS.Scheduling.Effort", "acceptance_criteria": "Microsoft.VSTS.Common.AcceptanceCriteria",
              "business_value": "Microsoft.VSTS.Common.BusinessValue", "time_criticality": "Microsoft.VSTS.Common.TimeCriticality"},
    "basic": {"points": "Microsoft.VSTS.Scheduling.Effort"},
}


class AdoError(RuntimeError):
    """An error that is safe to show (never contains the PAT)."""


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    return value


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None  # HTTPError is raised instead; the Authorization header is never forwarded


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
            read_only = True                                         # this step only reads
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
                     404: "not found: check the organization, project and ids.",
                     429: "rate limited by Azure DevOps; try again later."}
            raise AdoError(f"HTTP {code}: {hints.get(code, 'request failed')} {snippet}".strip()) from None
        except urllib.error.URLError as exc:
            raise AdoError(f"could not reach Azure DevOps: {str(exc.reason)[:120]}") from None
        except ValueError:
            raise AdoError("Azure DevOps returned a response that is not JSON.") from None
    raise AdoError("gave up after repeated rate limiting.")


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def handle_starttag(self, tag: str, attrs: list) -> None:  # noqa: ANN001
        if tag in ("br", "p", "div", "li"):
            self.parts.append("\n")


def html_to_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    p = _Text()
    p.feed(value)
    text = html.unescape("".join(p.parts))
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def field_map(config: dict[str, Any]) -> dict[str, str]:
    process = config.get("process", "agile")
    mapping = {**_CORE, **_PRESETS.get(process, {}), **(config.get("field_map") or {})}
    return mapping


def normalize(item: dict[str, Any], mapping: dict[str, str], base: str, project: str | None) -> dict[str, Any]:
    f = item.get("fields", {})
    out: dict[str, Any] = {"id": item.get("id")}
    for name, ref in mapping.items():
        out[name] = f.get(ref)
    assigned = out.get("assigned_to")
    out["assigned_to"] = assigned.get("displayName") if isinstance(assigned, dict) else assigned
    out["tags"] = [t.strip() for t in str(out.get("tags") or "").split(";") if t.strip()]
    for key in ("description", "acceptance_criteria"):
        if key in out:
            out[key] = html_to_text(out[key])
    proj = urllib.parse.quote(project, safe="") if project else None
    out["url"] = f"{base}/{proj + '/' if proj else ''}_workitems/edit/{item.get('id')}"
    return out


class AdoQueryStep(StepBase):
    """Read work items with a WIQL query."""

    type_key = "ado-query"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"ado-query step {config.get('id', '?')!r}"
        if not isinstance(config.get("wiql"), str) or not config.get("wiql", "").strip():
            errors.append(f"{label}: 'wiql' (the query text) is required.")
        if not config.get("organization") and not config.get("base_url"):
            errors.append(f"{label}: give 'organization' (or 'base_url').")
        for key in ("organization", "project", "base_url", "pat_env", "process"):
            if key in config and not isinstance(config[key], str):
                errors.append(f"{label}: '{key}' must be a string.")
        if config.get("process", "agile") not in _PRESETS:
            errors.append(f"{label}: 'process' must be one of {sorted(_PRESETS)}.")
        if "field_map" in config and not (isinstance(config["field_map"], dict) and all(isinstance(v, str) for v in config["field_map"].values())):
            errors.append(f"{label}: 'field_map' must map names to Azure DevOps field reference names.")
        mi = config.get("max_items", 500)
        if isinstance(mi, bool) or not isinstance(mi, int) or not 1 <= mi <= 20000:
            errors.append(f"{label}: 'max_items' must be an integer from 1 to 20000.")
        if not isinstance(config.get("allow_truncated", False), bool):
            errors.append(f"{label}: 'allow_truncated' must be true or false.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise AdoError("\n".join(errors))
            cfg = {k: _render(v, context) for k, v in config.items()}
            base, pat = base_url(cfg), get_pat(cfg)
            project = cfg.get("project")
            proj = (urllib.parse.quote(project, safe="") + "/") if project else ""
            max_items = cfg.get("max_items", 500)
            mapping = field_map(cfg)

            result = call("POST", f"{base}/{proj}_apis/wit/wiql?api-version={_API}&$top={max_items + 1}", pat, {"query": cfg["wiql"]})
            ids = [w["id"] for w in result.get("workItems", []) if isinstance(w, dict) and "id" in w]
            truncated = len(ids) > max_items
            ids = ids[:max_items]

            items: list[dict[str, Any]] = []
            refs = ",".join(["System.Id"] + sorted(set(mapping.values())))
            for i in range(0, len(ids), _BATCH):
                chunk = ids[i:i + _BATCH]
                data = call("GET", f"{base}/{proj}_apis/wit/workitems?ids={','.join(map(str, chunk))}"
                                   f"&fields={urllib.parse.quote(refs, safe=',.')}&api-version={_API}", pat)
                items += [normalize(w, mapping, base, project) for w in data.get("value", [])]
            by_id = {w["id"]: w for w in items}
            items = [by_id[i] for i in ids if i in by_id]
            missing = [i for i in ids if i not in by_id]

            output = {"count": len(items), "items": items, "truncated": truncated, "missing_ids": missing,
                      "query_as_of": result.get("asOf"), "organization": cfg.get("organization"), "project": project,
                      "note": "Read-only. Field names follow the process preset and field_map; verify them for your organization."}
            if truncated and not cfg.get("allow_truncated", False):
                return StepResult(status=StepStatus.FAILED, output=output,
                                  error=f"ado-query step {step_id!r}: the query returned more than max_items ({max_items}); "
                                        "narrow the query or set allow_truncated: true. Nothing was silently cut.")
            if missing:
                return StepResult(status=StepStatus.FAILED, output=output,
                                  error=f"ado-query step {step_id!r}: {len(missing)} work item(s) could not be read.")
            return StepResult(status=StepStatus.COMPLETED, output=output)
        except AdoError as exc:
            return StepResult(status=StepStatus.FAILED, error=f"ado-query step {step_id!r} failed: {exc}")
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"ado-query step {step_id!r} failed: {type(exc).__name__}")
