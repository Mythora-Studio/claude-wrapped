#!/usr/bin/env python3
"""
Render claude-wrapped-stats.json into a single self-contained HTML story.

Usage:
  python3 render.py [--stats claude-wrapped-stats.json] [--out claude-wrapped-2026.html]
                    [--repo-url https://github.com/<you>/claude-wrapped]
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from collect_stats import privacy_check  # noqa: E402

DEFAULT_REPO = "https://github.com/Mythora-Studio/claude-wrapped"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stats", default="claude-wrapped-stats.json")
    ap.add_argument("--out")
    ap.add_argument("--repo-url", default=os.environ.get("CLAUDE_WRAPPED_REPO", DEFAULT_REPO))
    a = ap.parse_args()

    with open(a.stats, encoding="utf-8") as fh:
        data = json.load(fh)
    privacy_check(data)  # re-check: a hand-edited file must still be clean

    tpl_path = os.path.join(HERE, "..", "assets", "template.html")
    with open(tpl_path, encoding="utf-8") as fh:
        tpl = fh.read()

    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    repo = json.dumps(a.repo_url).replace("</", "<\\/")
    html = tpl.replace("/*__WRAPPED_DATA__*/null", blob).replace(
        '/*__REPO_URL__*/"' + DEFAULT_REPO + '"', repo)

    out = a.out or f"claude-wrapped-{data.get('year', 'year')}.html"
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(f"Wrote {out} ({len(html) // 1024} KB). Open it in a browser, or publish it as an artifact.")


if __name__ == "__main__":
    main()
