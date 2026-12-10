"""Spec Kit workflow step: release record.

A release goes through stages (define, build, verify, secure, package, approval)
that happen on different days and are run by different roles. This step keeps one
JSON record per release and answers one question: "did every stage pass for the
code we are about to release?"

Actions
* ``init``    create the record for a version with its required stages. Never overwrites.
* ``record``  append the result of one stage (``passed`` or ``skipped`` with a reason).
              Evidence files are hashed. Failures are not recorded: a stage that did not
              pass simply has no entry.
* ``check``   verify the record. Fails unless: the hash chain is intact, every required
              stage has a latest entry that passed, evidence files still match their
              hashes, and for commit-bound stages no code changed after the stage ran.
* ``show``    summarize the record (read only).

What the record is, and is not
* Each entry carries the hash of the one before it, so an edited or removed entry is
  detected. That is tamper-EVIDENCE for accidents and casual edits. Someone who can
  rewrite the whole file can recompute the hashes; the git history of the record is
  the real audit trail. An entry is a recorded fact about a run, not a signature.
* "Code changed" means files outside the record folder, Spec Kit's own run state
  (``.specify/workflows/runs``) and ``ignore_paths`` differ between the stage's commit and now,
  or are uncommitted. Commits that only touch the
  record do not count, so committing the record does not invalidate the stages.
* ``by`` is the git user name. It says who ran the step, not who is accountable.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from specify_cli.workflows.base import StepBase, StepContext, StepResult, StepStatus
from specify_cli.workflows.expressions import evaluate_expression

_SCHEMA = "sheen.release-record/1"
_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_STAGE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
_ACTIONS = ("init", "record", "check", "show")
_DEFAULT_STAGES = [{"name": "define", "commit_bound": False}, {"name": "build", "commit_bound": True},
                   {"name": "verify", "commit_bound": True}, {"name": "secure", "commit_bound": True},
                   {"name": "package", "commit_bound": False}]
_EXTRA_STAGES = ("approval",)
_MAX_EVIDENCE_BYTES = 200 * 1024 * 1024


class RecordError(RuntimeError):
    """An error that is safe to show."""


def _render(value: Any, context: StepContext) -> Any:
    if isinstance(value, str) and "{{" in value:
        return evaluate_expression(value, context)
    if isinstance(value, list):
        return [_render(v, context) for v in value]
    if isinstance(value, dict):
        return {k: _render(v, context) for k, v in value.items()}
    return value


def _git(root: Path, *args: str) -> str | None:
    try:
        p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout.rstrip("\n") if p.returncode == 0 else None


def _norm_prefixes(prefixes: list[str]) -> list[str]:
    return [p.replace("\\", "/").strip("/") + "/" for p in prefixes if p.strip("/\\")]


def _outside(paths: list[str], prefixes: list[str]) -> list[str]:
    pre = _norm_prefixes(prefixes)
    return [p for p in paths if not any((p.replace("\\", "/") + "/").startswith(x) for x in pre)]


def git_state(root: Path, ignore: list[str]) -> dict[str, Any]:
    commit = _git(root, "rev-parse", "HEAD")
    if commit is None:
        return {"available": False}
    status = _git(root, "status", "--porcelain", "--untracked-files=all") or ""
    changed = []
    for line in status.splitlines():
        path = line[3:].strip().strip('"')
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        changed.append(path)
    dirty = _outside(changed, ignore)
    return {"available": True, "commit": commit, "branch": _git(root, "rev-parse", "--abbrev-ref", "HEAD"),
            "dirty_outside_record": bool(dirty), "dirty_files": dirty[:10], "by": _git(root, "config", "user.name") or "unknown"}


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _entry_hash(prev: str, body: dict[str, Any]) -> str:
    return hashlib.sha256((prev + json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)).encode("utf-8")).hexdigest()


def chain_issues(rec: dict[str, Any]) -> list[str]:
    issues, prev = [], ""
    for n, e in enumerate(rec.get("entries", []), 1):
        body = {k: v for k, v in e.items() if k not in ("hash", "prev_hash")}
        if e.get("seq") != n:
            issues.append(f"entry {n}: sequence is {e.get('seq')}; an entry was removed or reordered")
        if e.get("prev_hash") != prev:
            issues.append(f"entry {n}: does not follow the previous entry; the record was edited")
        if e.get("hash") != _entry_hash(prev, body):
            issues.append(f"entry {n}: its content does not match its hash; the record was edited")
        prev = e.get("hash") or ""
    return issues


def load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise RecordError(f"release record not found: {path} (run init first)")
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise RecordError(f"release record is not valid JSON: {exc}") from None
    if not isinstance(rec, dict) or rec.get("schema") != _SCHEMA or not isinstance(rec.get("entries"), list):
        raise RecordError("this file is not a release record (wrong schema).")
    return rec


def _stages(spec: Any) -> list[dict[str, Any]]:
    out = []
    for s in spec:
        if isinstance(s, str):
            item = {"name": s.lstrip("~"), "commit_bound": not s.startswith("~")}      # "~package" = not tied to the code
        else:
            item = {"name": s.get("name"), "commit_bound": bool(s.get("commit_bound", True))}
        if not isinstance(item["name"], str) or not _STAGE.match(item["name"]):
            raise RecordError(f"invalid stage name {item['name']!r} (lowercase letters, digits and dashes).")
        out.append(item)
    if len({s["name"] for s in out}) != len(out):
        raise RecordError("duplicate stage names.")
    return out


def _parse_stage_text(text: str) -> list[dict[str, Any]]:
    """'define,~package' -> stages tied to the code, except names starting with '~' (for example ~package), which are not."""
    names = [t for t in re.split(r"[,\s]+", text.strip()) if t]
    return [{"name": n.lstrip("~"), "commit_bound": not n.startswith("~")} for n in names]


def latest_by_stage(rec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for e in rec["entries"]:
        latest[e["stage"]] = e
    return latest


def check_record(rec: dict[str, Any], root: Path, rec_dir_prefix: str, ignore: list[str], allow_skipped: bool,
                 allow_no_git: bool) -> dict[str, Any]:
    issues = chain_issues(rec)
    latest = latest_by_stage(rec)
    state = git_state(root, [rec_dir_prefix, *ignore])
    ignore_all = [rec_dir_prefix, *ignore]
    rows = []
    for st in rec.get("required_stages", []):
        name, bound = st["name"], st["commit_bound"]
        e = latest.get(name)
        row: dict[str, Any] = {"stage": name, "commit_bound": bound, "status": "ok", "issues": []}
        if e is None:
            row["status"] = "missing"
            row["issues"].append("no passing result recorded")
        else:
            row.update({"seq": e["seq"], "recorded_utc": e["utc"], "by": e.get("by"), "commit": (e.get("git") or {}).get("commit"), "summary": e.get("summary")})
            if e["status"] == "skipped" and not allow_skipped:
                row["status"] = "skipped"
                row["issues"].append(f"skipped ({e.get('summary')}); skipping is not allowed for this check")
            for ev in e.get("evidence", []):
                p = Path(ev["path"])
                p = p if p.is_absolute() else root / p
                if not p.is_file():
                    row["issues"].append(f"evidence missing: {ev['path']}")
                elif _sha(p) != ev["sha256"]:
                    row["issues"].append(f"evidence changed since it was recorded: {ev['path']}")
            if bound and e["status"] == "passed":
                g = e.get("git") or {}
                if not g.get("available") or not g.get("commit"):
                    if not allow_no_git:
                        row["issues"].append("recorded outside a git repository, so it cannot be tied to the code")
                elif g.get("dirty_outside_record"):
                    row["issues"].append("recorded while code had uncommitted changes, so the result is not tied to a commit")
                elif not state["available"]:
                    if not allow_no_git:
                        row["issues"].append("cannot read git now, so code changes cannot be checked")
                elif g["commit"] != state["commit"]:
                    diff = _git(root, "diff", "--name-only", g["commit"], state["commit"])
                    if diff is None:
                        row["issues"].append("the commit it ran on is not in this repository's history")
                    else:
                        changed = _outside([x for x in diff.splitlines() if x], ignore_all)
                        if changed:
                            row["issues"].append(f"code changed after this stage ran ({len(changed)} file(s), for example {changed[0]})")
                if state["available"] and state["dirty_outside_record"] and not any("uncommitted" in i for i in row["issues"]):
                    row["issues"].append("the working tree has uncommitted code changes, so it is not the code this stage ran on")
        if row["issues"] and row["status"] == "ok":
            row["status"] = "problem"
        rows.append(row)
    ready = not issues and all(r["status"] == "ok" or (r["status"] == "skipped" and allow_skipped and not r["issues"]) for r in rows)
    return {"ready": ready, "chain_ok": not issues, "chain_issues": issues, "stages": rows,
            "head": state.get("commit"), "version": rec.get("version"), "entries": len(rec["entries"])}


class ReleaseRecordStep(StepBase):
    """Keep and check a release record."""

    type_key = "release-record"

    def validate(self, config: dict[str, Any]) -> list[str]:
        errors = super().validate(config)
        label = f"release-record step {config.get('id', '?')!r}"
        action = config.get("action")
        if action not in _ACTIONS:
            errors.append(f"{label}: 'action' must be one of {list(_ACTIONS)}.")
        if not isinstance(config.get("version"), (str, int, float)) or not str(config.get("version")).strip():
            errors.append(f"{label}: 'version' is required.")
        for key in ("record", "target"):
            if key in config and not isinstance(config[key], str):
                errors.append(f"{label}: '{key}' must be a path string.")
        stages = config.get("stages")
        if stages is not None and not isinstance(stages, (str, list)):
            errors.append(f"{label}: 'stages' must be a list or a comma-separated string.")
        if action == "record":
            if not isinstance(config.get("stage"), str) or not config.get("stage"):
                errors.append(f"{label}: 'stage' is required for record.")
            if config.get("status", "passed") not in ("passed", "skipped"):
                errors.append(f"{label}: 'status' must be passed or skipped (failures are not recorded).")
            if config.get("status") == "skipped" and len(str(config.get("summary") or "").strip()) < 10:
                errors.append(f"{label}: a skipped stage needs a 'summary' that says why (at least 10 characters).")
            ev = config.get("evidence", [])
            if not isinstance(ev, list) or not all(isinstance(e, str) for e in ev):
                errors.append(f"{label}: 'evidence' must be a list of file paths.")
        for key in ("allow_skipped", "allow_no_git"):
            if not isinstance(config.get(key, False), bool):
                errors.append(f"{label}: '{key}' must be true or false.")
        ip = config.get("ignore_paths", [])
        if not isinstance(ip, list) or not all(isinstance(p, str) for p in ip):
            errors.append(f"{label}: 'ignore_paths' must be a list of folder prefixes.")
        return errors

    def execute(self, config: dict[str, Any], context: StepContext) -> StepResult:
        step_id = config.get("id", "?")
        try:
            errors = self.validate(config)
            if errors:
                raise RecordError("\n".join(errors))
            cfg = {k: _render(v, context) for k, v in config.items()}
            root = Path(cfg.get("target") or context.project_root or ".").resolve()
            version = str(cfg["version"]).strip()
            if not _VERSION.match(version):
                raise RecordError("version may contain only letters, digits, dots, dashes and underscores.")
            rel = (cfg.get("record") or f"releases/{version}/record.json").replace("\\", "/")
            path = (root / rel).resolve()
            try:
                path.relative_to(root)
            except ValueError:
                raise RecordError("the record file must be inside the project, so it can be committed and reviewed.") from None
            rec_prefix = str(path.parent.relative_to(root)).replace("\\", "/")
            # Spec Kit writes its own run state here on every workflow run; it is never "code".
            ignore = [".specify/workflows/runs", *[str(p) for p in cfg.get("ignore_paths", [])]]
            action = cfg["action"]

            if action == "init":
                if path.exists():
                    raise RecordError(f"{rel} already exists; a record is never overwritten.")
                raw = cfg.get("stages")
                stages = _stages(_parse_stage_text(raw) if isinstance(raw, str) and raw.strip() else raw if isinstance(raw, list) and raw else _DEFAULT_STAGES)
                rec = {"schema": _SCHEMA, "version": version, "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       "required_stages": stages, "entries": []}
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
                return StepResult(status=StepStatus.COMPLETED, output={"record": str(path), "path": rel, "version": version, "required_stages": stages,
                                                                         "note": "Commit this file. Stages are recorded when they pass."})

            rec = load(path)
            if rec.get("version") != version:
                raise RecordError(f"this record is for version {rec.get('version')!r}, not {version!r}.")

            if action == "record":
                issues = chain_issues(rec)
                if issues:
                    raise RecordError("refusing to add to a record that was edited: " + "; ".join(issues[:3]))
                stage = cfg["stage"]
                allowed = {s["name"] for s in rec["required_stages"]} | set(_EXTRA_STAGES)
                if stage not in allowed:
                    raise RecordError(f"stage {stage!r} is not one of this release's stages: {sorted(allowed)}.")
                g = git_state(root, [rec_prefix, *ignore])
                evidence = []
                total = 0
                for e in cfg.get("evidence", []):
                    p = Path(e)
                    p = p if p.is_absolute() else root / p
                    if not p.is_file():
                        raise RecordError(f"evidence file not found: {e}. Evidence that does not exist is not recorded.")
                    size = p.stat().st_size
                    total += size
                    if total > _MAX_EVIDENCE_BYTES:
                        raise RecordError("evidence is larger than 200 MB; record the manifest file instead.")
                    stored = e.replace("\\", "/")
                    try:
                        stored = p.resolve().relative_to(root).as_posix()
                    except ValueError:
                        stored = str(p.resolve())
                    evidence.append({"path": stored, "sha256": _sha(p), "bytes": size})
                body = {"seq": len(rec["entries"]) + 1, "stage": stage, "status": cfg.get("status", "passed"),
                        "summary": str(cfg.get("summary") or "")[:500], "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "by": g.get("by", "unknown"), "git": {k: g.get(k) for k in ("available", "commit", "branch", "dirty_outside_record", "dirty_files")},
                        "evidence": evidence}
                prev = rec["entries"][-1]["hash"] if rec["entries"] else ""
                entry = {**body, "prev_hash": prev, "hash": _entry_hash(prev, body)}
                rec["entries"].append(entry)
                path.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
                warn = []
                bound = next((s["commit_bound"] for s in rec["required_stages"] if s["name"] == stage), stage == "approval")
                if bound and g.get("dirty_outside_record"):
                    warn.append("code has uncommitted changes, so this entry cannot be tied to a commit and `check` will reject it. Commit first, then re-run the stage.")
                return StepResult(status=StepStatus.COMPLETED, output={"record": str(path), "seq": entry["seq"], "stage": stage, "status": entry["status"],
                                                                         "commit": g.get("commit"), "evidence": evidence, "warnings": warn})

            result = check_record(rec, root, rec_prefix, ignore, cfg.get("allow_skipped", False), cfg.get("allow_no_git", False))
            latest = latest_by_stage(rec)
            result["approved"] = "approval" in latest and latest["approval"]["status"] == "passed"
            result["summary"] = (f"{sum(1 for s in result['stages'] if s['status'] == 'ok')} of {len(result['stages'])} stages ok"
                                 + ("" if result["chain_ok"] else "; the record was edited") + ("; approved" if result["approved"] else ""))
            result["record"] = str(path)
            result["note"] = ("A hash chain detects edits to a record; it is not a signature. A recorded stage is a fact about a run, not an approval. "
                              "Not recorded: stages that failed.")
            if action == "check" and not result["ready"]:
                problems = [f"{s['stage']}: {s['status']} ({'; '.join(s['issues'][:2])})" for s in result["stages"] if s["status"] != "ok"]
                problems += result["chain_issues"][:2]
                return StepResult(status=StepStatus.FAILED, output=result, error=f"release-record step {step_id!r}: release {version} is NOT ready. " + " | ".join(problems))
            return StepResult(status=StepStatus.COMPLETED, output=result)
        except RecordError as exc:
            return StepResult(status=StepStatus.FAILED, error=f"release-record step {step_id!r} failed: {exc}")
        except Exception as exc:  # noqa: BLE001
            return StepResult(status=StepStatus.FAILED, error=f"release-record step {step_id!r} failed: {type(exc).__name__}: {exc}")
