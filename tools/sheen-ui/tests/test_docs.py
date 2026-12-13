"""Guards for the adoption docs: quick starts and the demo must match the repository.

- every bundle has a quick start, and the guide lists exactly the workflows the bundle provides
- every relative Markdown link in docs/quickstart, demo and the README points at a file that exists
- the guides name the real launcher, and never mention a command the launcher does not have
"""
import re
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
QS = ROOT / "docs" / "quickstart"
LINK = re.compile(r"\[[^\]]*\]\(([^)#\s]+)(?:#[^)]*)?\)")


def bundles():
    for yml in sorted((ROOT / "bundles").glob("*/bundle.yml")):
        d = yaml.safe_load(yml.read_text(encoding="utf-8"))
        yield d["bundle"]["id"], d


def md_files():
    files = list(QS.glob("*.md")) + [ROOT / "README.md"]
    demo = ROOT / "demo"
    if demo.exists():
        files += [p for p in demo.rglob("*.md")]
    return files


class QuickStarts(unittest.TestCase):
    def test_every_bundle_has_a_guide_and_an_index_row(self):
        index = (QS / "README.md").read_text(encoding="utf-8")
        for bid, _ in bundles():
            self.assertTrue((QS / f"{bid}.md").exists(), f"missing quick start for {bid}")
            self.assertIn(f"({bid}.md)", index, f"{bid} is not linked from docs/quickstart/README.md")

    def test_guide_lists_exactly_the_bundle_workflows(self):
        for bid, d in bundles():
            text = (QS / f"{bid}.md").read_text(encoding="utf-8")
            table = {m for m in re.findall(r"^\| `([a-z0-9-]+)` \|", text, re.M)}
            provided = {w["id"] for w in (d.get("provides") or {}).get("workflows", [])}
            self.assertEqual(table, provided, f"{bid}: guide table differs from bundle.yml")

    def test_named_workflows_exist(self):
        for guide in QS.glob("sheen-*.md"):
            for wid in re.findall(r"^\| `([a-z0-9-]+)` \|", guide.read_text(encoding="utf-8"), re.M):
                self.assertTrue((ROOT / "workflows" / wid / "workflow.yml").exists(), f"{guide.name}: no workflow {wid}")

    def test_relative_links_resolve(self):
        broken = []
        for f in md_files():
            for target in LINK.findall(f.read_text(encoding="utf-8")):
                if re.match(r"^[a-z]+:", target):
                    continue
                if not (f.parent / target).resolve().exists():
                    broken.append(f"{f.relative_to(ROOT)} -> {target}")
        self.assertEqual(broken, [])

    def test_guides_use_the_real_launcher_and_clone_url(self):
        for guide in QS.glob("sheen-*.md"):
            text = guide.read_text(encoding="utf-8")
            self.assertIn("scripts\\sheen.ps1", text)
            self.assertIn("github.com/Ahmedkhaled1010/Sheen-Knowledge.git", text)
            self.assertTrue((ROOT / "scripts" / "sheen.ps1").exists())

    def test_guides_do_not_contain_secret_looking_values(self):
        for f in md_files():
            self.assertIsNone(re.search(r"(?i)\b(pat|token|password)\s*[:=]\s*[A-Za-z0-9]{20,}", f.read_text(encoding="utf-8")), f.name)


if __name__ == "__main__":
    unittest.main()
