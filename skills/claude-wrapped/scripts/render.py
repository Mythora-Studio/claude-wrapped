#!/usr/bin/env python3
"""
Render claude-wrapped-stats.json into a single self-contained HTML story.

Only the fields the page actually draws are embedded (PAGE_FIELDS), and only as
precisely as the page shows them: the activity calendar becomes heatmap levels 1-4
and the hour-of-day histogram becomes 0-100 bar heights plus the peak hour.

Usage:
  python3 render.py [--stats ~/claude-wrapped/claude-wrapped-stats.json]
                    [--out ~/claude-wrapped/claude-wrapped-2026.html]
                    [--repo-url https://github.com/<you>/claude-wrapped]
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from collect_stats import PrivacyError, default_out, privacy_check  # noqa: E402

DEFAULT_REPO = "https://github.com/Mythora-Studio/claude-wrapped"
REPO_URL_RE = re.compile(r"^https://[A-Za-z0-9./_-]+$")

# Placeholders in template.html. Each must appear exactly once.
DATA_PLACEHOLDER = "/*__WRAPPED_DATA__*/null"
REPO_PLACEHOLDER = '"__WRAPPED_REPO_URL__"'

# Every field the template reads. True embeds the field as is; a set embeds only those
# sub-keys. Fields not listed here never reach the page.
PAGE_FIELDS = {
    "year": True, "demo": True,
    "days_active": True, "longest_streak": True, "first_day": True,
    "busiest_day": True, "busiest_day_prompts": True,
    "calendar": True,            # replaced by heatmap levels, see heatmap_levels()
    "prompts": True, "sessions": True, "design_sessions": True,
    "active_hours": True, "longest_session_min": True,
    "hours": True,               # replaced by 0-100 bar heights, see page_data()
    "peak_hour": True,           # derived from the raw hours before they are scaled
    "months": True,
    "night_share": True, "early_share": True, "weekend_share": True,
    "avg_prompt_words": True, "polite_share": True,
    "tokens": {"input", "cache_read", "cache_write", "output_is_estimate"},
    "words_by_claude": True,
    "models": True, "tools": True, "tool_calls": True,
    "connectors_used": True, "connector_calls": True,
    "skills_used": True, "skill_calls": True, "subagents": True, "plan_mode": True,
    "languages": True, "lines_written": True, "files_touched": True,
    "git_commits": True, "test_runs": True, "web_lookups": True,
    "topics": True, "features": True,
    "artifacts": {"made", "by_kind"},
    "time": {"hours", "since"},
    "archetype": {"name", "blurb"},
}


def heatmap_levels(cal):
    """Same thresholds the template used: quartiles of the active days' prompt counts."""
    vals = sorted(v for v in cal.values() if v)
    if not vals:
        return {}

    def q(p):
        return vals[int((len(vals) - 1) * p)] or 1

    t = (q(.25), q(.5), q(.8))
    return {d: (1 if v <= t[0] else 2 if v <= t[1] else 3 if v <= t[2] else 4)
            for d, v in cal.items() if v}


def page_data(stats):
    """Build the blob embedded in the page from PAGE_FIELDS only."""
    out = {}
    for key, spec in PAGE_FIELDS.items():
        if key == "peak_hour" or key not in stats:
            continue
        val = stats[key]
        if isinstance(spec, set):
            if not isinstance(val, dict):
                continue
            val = {k: v for k, v in val.items() if k in spec}
        out[key] = val
    if "calendar" in out:
        out["calendar"] = heatmap_levels(out["calendar"])
    hours = stats.get("hours")
    if isinstance(hours, list) and len(hours) == 24:
        top = max(hours) or 1
        out["peak_hour"] = hours.index(max(hours))
        out["hours"] = [round(h / top * 100) for h in hours]
    return out


def fill(tpl, placeholder, value):
    n = tpl.count(placeholder)
    if n != 1:
        sys.exit(f"Template error: expected the placeholder {placeholder} exactly once, found {n}.")
    return tpl.replace(placeholder, value)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stats", help="stats file (default: ~/claude-wrapped/claude-wrapped-stats.json)")
    ap.add_argument("--out", help="HTML to write (default: ~/claude-wrapped/claude-wrapped-<year>.html)")
    ap.add_argument("--repo-url", default=os.environ.get("CLAUDE_WRAPPED_REPO", DEFAULT_REPO))
    a = ap.parse_args()

    if not REPO_URL_RE.match(a.repo_url):
        sys.exit("--repo-url must be a plain https:// address (letters, digits, . / _ - only).")

    stats_path = a.stats or os.path.expanduser(os.path.join("~", "claude-wrapped", "claude-wrapped-stats.json"))
    with open(stats_path, encoding="utf-8") as fh:
        data = json.load(fh)

    try:
        privacy_check(data)        # a hand-edited stats file must still be clean
        blob_data = page_data(data)
        privacy_check(blob_data)   # and so must exactly what goes into the page
    except PrivacyError as e:
        sys.exit(f"Stopped: {e}. Nothing was written.")

    tpl_path = os.path.join(HERE, "..", "assets", "template.html")
    with open(tpl_path, encoding="utf-8") as fh:
        tpl = fh.read()

    blob = json.dumps(blob_data, separators=(",", ":")).replace("</", "<\\/")
    html = fill(tpl, DATA_PLACEHOLDER, blob)
    html = fill(html, REPO_PLACEHOLDER, json.dumps(a.repo_url))

    out = a.out or default_out(f"claude-wrapped-{blob_data.get('year', 'year')}.html")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(f"Wrote {out} ({len(html) // 1024} KB). Open it in a browser, or publish it as an artifact.")


if __name__ == "__main__":
    main()
