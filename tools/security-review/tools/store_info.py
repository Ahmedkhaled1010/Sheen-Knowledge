"""Read-only helper, run as a SUBPROCESS by the orchestrator (python -B -I tools/store_info.py ...).

It resolves the signed snapshot store with the vendored engine's own code (engine.core.snapshot.resolve, which uses snapdist) and prints one JSON
object {OSV ecosystem: resolve-result + "status": status.json of the store}. It never writes anything, never touches the network, and never
imports anything from the project under review. The orchestrator itself never imports the vendored engine; this helper is the only bridge.

usage: store_info.py <engine_dir> <effective_engine_config.json> <eco,eco,...>
"""
import json
import sys

OSV = {"nuget": "NuGet", "npm": "npm"}


def main(argv):
    if len(argv) != 4:
        print("usage: store_info.py <engine_dir> <engine_config.json> <ecosystems>", file=sys.stderr)
        return 64
    engine_dir, cfg_path, ecos = argv[1], argv[2], argv[3]
    sys.path.insert(0, engine_dir)
    from engine.core import snapshot  # noqa: E402  (vendored engine, resolved at run time)
    from snapdist import store  # noqa: E402
    with open(cfg_path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    st = cfg.get("snapshot_store")
    if not st:
        print("engine config has no snapshot_store", file=sys.stderr)
        return 64
    out = {}
    for e in [x.strip().lower() for x in ecos.split(",") if x.strip()]:
        osv = OSV[e]
        r = snapshot.resolve(cfg, osv)
        r["status"] = store.read_status(st["root"], osv)
        out[osv] = r
    print(json.dumps(out, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
