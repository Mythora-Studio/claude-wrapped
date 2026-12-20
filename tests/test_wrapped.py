"""Tests for claude-wrapped. Standard library only; run with:

    python3 -m unittest discover -s tests -v

Every test uses the synthetic data in tests/fixtures/. The scripts run with HOME pointed
at a temporary folder, so they can never read a real ~/.claude or write into it.
"""
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "claude-wrapped", "scripts")
TEMPLATE = os.path.join(ROOT, "skills", "claude-wrapped", "assets", "template.html")
FIX = os.path.join(ROOT, "tests", "fixtures")
sys.path.insert(0, SCRIPTS)

import collect_stats as cs  # noqa: E402
import render  # noqa: E402

# Planted in every fixture; none of these may appear in any output.
SECRETS = ["ACME", "acme", "kunde_mueller", "payroll", "/Users/x", "11111111-", "22222222-",
           "notes.txt", "acme-secret-skill", "acme-deploy"]


class Sandbox:
    """A temporary HOME so the scripts can't touch the real ~/.claude or ~/claude-wrapped."""

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        return self

    def __exit__(self, *a):
        self.tmp.cleanup()

    def run(self, script, *args):
        env = {"HOME": self.home, "PATH": os.environ.get("PATH", ""), "PYTHONIOENCODING": "utf-8"}
        return subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, script), *args],
                              capture_output=True, text=True, env=env, cwd=self.home)


def read(path, mode="r"):
    with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as fh:
        return fh.read()


def collect(sb, *args):
    out = os.path.join(sb.home, "stats.json")
    p = sb.run("collect_stats.py", "--year", "2026", "--claude-dir",
               os.path.join(FIX, "claude_home"), "--out", out, *args)
    data = json.loads(read(out)) if p.returncode == 0 else None
    return p, data


def assert_no_secrets(tc, text):
    for s in SECRETS:
        tc.assertNotIn(s, text, f"planted secret leaked: {s!r}")


# --------------------------------------------------------------------------- 2. gate
class PrivacyGateTest(unittest.TestCase):
    BAD = ["acme_payroll_migration", "kunde_mueller", "Acme Corp", "/Users/x/project",
           "name@example.com"]

    def test_blocks_bad_values_and_keys(self):
        for bad in self.BAD:
            for obj in ({"first_day": bad}, {"sources": [bad]}, {"archetype": {"name": bad}},
                        {"tools": {bad: 1}}, {"topics": {bad: 1}}, {"surfaces": {bad: 1}},
                        {"calendar": {bad: 1}}, {"models": {bad: 1}}, {bad: 1},
                        {"time": {bad: 1}}):
                with self.subTest(obj=obj), self.assertRaises(cs.PrivacyError) as cm:
                    cs.privacy_check(obj)
                self.assertNotIn(bad, str(cm.exception))   # the message never echoes the value

    def test_passes_demo(self):
        cs.privacy_check(cs.demo(2026))

    def test_passes_real_shaped_output(self):
        with Sandbox() as sb:
            p, data = collect(sb, "--export", os.path.join(FIX, "export_a"))
            self.assertEqual(p.returncode, 0, p.stderr)
            cs.privacy_check(data)
            self.assertGreater(data["prompts"], 0)

    def test_labels_only_count_in_their_own_field(self):
        with self.assertRaises(cs.PrivacyError):
            cs.privacy_check({"tools": {"Python": 1}})    # a language is not a tool label
        with self.assertRaises(cs.PrivacyError):
            cs.privacy_check({"calendar": {"Opus 4.5": 1}})


# --------------------------------------------------------------------------- 5. tags
class SystemTagTest(unittest.TestCase):
    def strip(self, s):
        return cs.SYSTEM_TAG_RE.sub("", s).strip()

    def test_pasted_content_without_attributes(self):
        self.assertEqual(self.strip("<pasted_content>secret</pasted_content>hello"), "hello")

    def test_pasted_content_with_attributes(self):
        self.assertEqual(self.strip('<pasted_content id="x" name="a b">secret\nmore</pasted_content >hi'), "hi")

    def test_other_tags(self):
        for tag in ("system-reminder", "command-name", "local-command-stdout", "user-prompt-submit-hook"):
            self.assertEqual(self.strip(f'<{tag} a="1">x</{tag}>ok'), "ok")
            self.assertEqual(self.strip(f"<{tag}>x</{tag}>ok"), "ok")

    def test_pasted_words_are_not_counted(self):
        acc = cs.Acc(2026)
        acc.add_prompt(cs.parse_ts("2026-01-01T10:00:00Z"),
                       '<pasted_content id="p">code bug deploy debug</pasted_content>write a poem', "s", None)
        self.assertNotIn("Coding", acc.topics)
        self.assertEqual(acc.prompts[0][1], 3)


# --------------------------------------------------------------------------- 4. export
class ExportReadingTest(unittest.TestCase):
    def test_full_run_leaks_nothing(self):
        with Sandbox() as sb:
            p, data = collect(sb, "--export", os.path.join(FIX, "export_a"))
            self.assertEqual(p.returncode, 0, p.stderr)
            assert_no_secrets(self, p.stdout + p.stderr + json.dumps(data))
            self.assertEqual(set(data["sources"]), {"Claude Code", "Claude.ai", "Claude Design"})
            self.assertEqual(data["artifacts"]["made"], 3)
            self.assertEqual(data["design_sessions"], 1)
            self.assertIn("Design previews", data["tools"])

    def test_owner_filter_skips_collaborators(self):
        with Sandbox() as sb:
            p, data = collect(sb, "--export", os.path.join(FIX, "export_a"))
            # design chat: 1 own prompt, the collaborator's message is skipped
            self.assertEqual(data["surfaces"].get("Claude Design"), 1)

    def test_conversations_of_other_accounts_are_skipped(self):
        a = cs.load_export(os.path.join(FIX, "export_a"))
        b = cs.load_export(os.path.join(FIX, "export_b"))
        mixed = dict(a, conversations=a["conversations"] + b["conversations"])  # owners: account A only
        acc = cs.Acc(2026)
        with mock.patch.object(cs, "load_export", return_value=mixed):
            n = acc.read_export("ignored")
        self.assertEqual(n, 3)   # all three of A's conversations count, B's is skipped
        self.assertNotIn("ai:z1", acc.sessions)

    def test_multiple_accounts_stop_without_flag(self):
        with Sandbox() as sb:
            p, _ = collect(sb, "--export", os.path.join(FIX, "export_a"),
                           "--export", os.path.join(FIX, "export_b"))
            self.assertEqual(p.returncode, 2)
            self.assertIn("Found exports from 2 accounts", p.stderr)
            assert_no_secrets(self, p.stdout + p.stderr)

    def test_multiple_accounts_allowed_with_flag(self):
        with Sandbox() as sb:
            p, data = collect(sb, "--export", os.path.join(FIX, "export_a"),
                              "--export", os.path.join(FIX, "export_b"), "--allow-multiple-accounts")
            self.assertEqual(p.returncode, 0, p.stderr)

    def test_malformed_records_are_counted_not_printed(self):
        with Sandbox() as sb:
            p, data = collect(sb, "--export", os.path.join(FIX, "export_a"))
            self.assertRegex(p.stderr, r"skipped \d+ malformed record")
            assert_no_secrets(self, p.stderr)

    def test_zip_with_size_cap(self):
        with tempfile.TemporaryDirectory() as d:
            z = os.path.join(d, "conversations-000.zip")
            with zipfile.ZipFile(z, "w") as zf:
                zf.write(os.path.join(FIX, "export_a", "conversations.json"), "conversations.json")
            self.assertEqual(len(cs.load_export(z)["conversations"]), 3)
            old = cs.MAX_FILE_BYTES
            cs.MAX_FILE_BYTES = 10
            try:
                self.assertIsNone(cs.load_export(z))      # the only member is "too big"
            finally:
                cs.MAX_FILE_BYTES = old

    def test_broken_zip_member_does_not_drop_the_rest(self):
        good = read(os.path.join(FIX, "export_a", "conversations.json"), "rb")
        with tempfile.TemporaryDirectory() as d:
            with zipfile.ZipFile(os.path.join(d, "conversations-000.zip"), "w") as zf:
                zf.writestr("conversations.json", good)
            bad = os.path.join(d, "conversations-001.zip")
            with zipfile.ZipFile(bad, "w") as zf:
                zf.writestr("conversations.json", b"[" + b" " * 64 + b"]")
            raw = bytearray(read(bad, "rb"))
            for sig, off in ((b"PK\x03\x04", 8), (b"PK\x01\x02", 10)):   # set the compression
                i = raw.index(sig)                                       # method to 99, which
                raw[i + off:i + off + 2] = (99).to_bytes(2, "little")    # zipfile can't read
            with open(bad, "wb") as fh:
                fh.write(bytes(raw))
            with self.assertRaises(NotImplementedError):
                with zipfile.ZipFile(bad) as zf:
                    zf.read("conversations.json")
            ex = cs.load_export(d)
            self.assertIsNotNone(ex)
            self.assertEqual(len(ex["conversations"]), 3)
            self.assertEqual(ex["malformed"], 1)

    def test_nanosecond_timestamps(self):
        self.assertEqual(cs.parse_ts("2026-05-01T10:00:00.123456789Z").year, 2026)
        self.assertEqual(cs.parse_ts("2026-05-01T10:00:00.12345678Z").year, 2026)
        self.assertEqual(cs.parse_ts("2026-05-01T10:00:00Z").year, 2026)


# --------------------------------------------------------------------------- 6. output
class OutputLocationTest(unittest.TestCase):
    def test_defaults_to_home_folder(self):
        with Sandbox() as sb:
            p = sb.run("collect_stats.py", "--demo")
            self.assertEqual(p.returncode, 0, p.stderr)
            stats = os.path.join(sb.home, "claude-wrapped", "claude-wrapped-stats.json")
            self.assertTrue(os.path.exists(stats))
            p = sb.run("render.py")
            self.assertEqual(p.returncode, 0, p.stderr)
            year = json.loads(read(stats))["year"]
            self.assertTrue(os.path.exists(os.path.join(sb.home, "claude-wrapped", f"claude-wrapped-{year}.html")))
            self.assertEqual([f for f in os.listdir(sb.home) if f != "claude-wrapped"], [])


# --------------------------------------------------------------------------- 1, 7. render
def template_reads():
    """Every stats path the template reads, e.g. {'prompts', 'time.hours', 'tokens.input'}."""
    src = read(TEMPLATE)
    nested = {"tokens", "time", "artifacts", "archetype"}   # objects whose sub-keys are read
    aliases = dict(re.findall(r"const (\w+) = (?:D && )?D\.(\w+)", src))
    reads = set()
    for m in re.finditer(r"\bD\.([a-z_]+)(?:\.([a-z_]+))?", src):
        top, sub = m.group(1), m.group(2)
        reads.add(top)
        if sub and top in nested:
            reads.add(f"{top}.{sub}")
    for alias, top in aliases.items():
        reads.add(top)
        if top in nested:
            reads.update(f"{top}.{sub}" for sub in re.findall(rf"\b{alias}\.([a-z_]+)", src))
    return reads


def blob_paths(blob):
    paths = set()
    for k, v in blob.items():
        paths.add(k)
        if isinstance(render.PAGE_FIELDS.get(k), set):
            paths.update(f"{k}.{s}" for s in v)
    return paths


class PageFieldsTest(unittest.TestCase):
    def test_blob_and_template_agree(self):
        demo = cs.demo(2026)
        blob = render.page_data(demo)
        reads = template_reads()
        have = blob_paths(blob)
        self.assertEqual(have - reads, set(), "blob carries fields the template never reads")
        self.assertEqual(reads - have, set(), "template reads fields the blob lacks")

    def test_blob_is_reduced(self):
        blob = render.page_data(cs.demo(2026))
        self.assertTrue(set(blob["calendar"].values()) <= {1, 2, 3, 4})
        self.assertEqual(max(blob["hours"]), 100)
        self.assertEqual(blob["peak_hour"], cs.demo(2026)["hours"].index(max(cs.demo(2026)["hours"])))
        for gone in ("sources", "weekdays", "shell", "surfaces", "streak_end", "schema", "generated"):
            self.assertNotIn(gone, blob)
        self.assertNotIn("best_day", blob["time"])
        cs.privacy_check(blob)

    def test_only_clock_reads_hours(self):
        # D.hours are rounded 0-100 bar heights: anything else must use D.peak_hour.
        src = read(TEMPLATE)
        start = src.index("function clock(")
        end = src.index("\n}\n", start)
        outside = src[:start] + src[end:]
        self.assertIsNone(re.search(r"\bD\.hours\b", outside),
                          "template code outside clock() reads D.hours")
        self.assertIn("const h = D.hours", src[start:end])

    def test_heatmap_levels_match_template_logic(self):
        cal = {f"2026-01-{d:02d}": v for d, v in enumerate([1, 2, 3, 4, 5, 6, 7, 8, 9, 50], 1)}
        lv = render.heatmap_levels(cal)
        # quartiles of [1..9, 50]: t = (vals[2]=3, vals[4]=5, vals[7]=8)
        self.assertEqual([lv[f"2026-01-{d:02d}"] for d in range(1, 11)], [1, 1, 1, 2, 2, 3, 3, 3, 4, 4])

    def test_rendered_page_embeds_only_the_blob(self):
        with Sandbox() as sb:
            p, data = collect(sb, "--export", os.path.join(FIX, "export_a"))
            out = os.path.join(sb.home, "page.html")
            r = sb.run("render.py", "--stats", os.path.join(sb.home, "stats.json"), "--out", out)
            self.assertEqual(r.returncode, 0, r.stderr)
            html = read(out)
            blob = json.loads(re.search(r"window\.WRAPPED = (\{.*?\});\n", html).group(1).replace("<\\/", "</"))
            self.assertEqual(blob, render.page_data(data))
            assert_no_secrets(self, html)


class RenderHardeningTest(unittest.TestCase):
    def test_rejects_bad_repo_urls(self):
        with Sandbox() as sb:
            sb.run("collect_stats.py", "--demo")
            for bad in ("javascript:alert(1)", "http://example.com", "https://x.com/a?b=c",
                        'https://x.com/"onmouseover=1', "https://x.com/<script>"):
                p = sb.run("render.py", "--repo-url", bad)
                self.assertNotEqual(p.returncode, 0, bad)
            p = sb.run("render.py", "--repo-url", "https://github.com/someone/claude-wrapped")
            self.assertEqual(p.returncode, 0, p.stderr)

    def test_placeholders_must_appear_exactly_once(self):
        with self.assertRaises(SystemExit):
            render.fill("no placeholder here", render.DATA_PLACEHOLDER, "{}")
        with self.assertRaises(SystemExit):
            render.fill(render.DATA_PLACEHOLDER * 2, render.DATA_PLACEHOLDER, "{}")
        tpl = read(TEMPLATE)
        self.assertEqual(tpl.count(render.DATA_PLACEHOLDER), 1)
        self.assertEqual(tpl.count(render.REPO_PLACEHOLDER), 1)


# --------------------------------------------------------------------------- 3, 8. network
ALLOWED_IMPORTS = {"argparse", "collections", "datetime", "glob", "hashlib", "json", "os",
                   "random", "re", "sys", "zipfile", "collect_stats"}


class NetworkFreeTest(unittest.TestCase):
    def test_scripts_import_only_allowed_modules(self):
        for name in ("collect_stats.py", "render.py"):
            tree = ast.parse(read(os.path.join(SCRIPTS, name)))
            for node in ast.walk(tree):
                mods = []
                if isinstance(node, ast.Import):
                    mods = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    mods = [node.module or ""]
                elif isinstance(node, ast.Call) and getattr(node.func, "id", "") == "__import__":
                    self.fail(f"{name}: dynamic import")
                for m in mods:
                    self.assertIn(m.split(".")[0], ALLOWED_IMPORTS, f"{name} imports {m}")

    def test_template_makes_no_requests(self):
        src = read(TEMPLATE)
        urls = set(re.findall(r"https?://[^\s\"'`)<>]+", src))
        self.assertEqual(urls, set(), f"template contains URLs: {urls}")
        for bad in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "@import", "EventSource"):
            self.assertNotIn(bad, src)
        self.assertIsNone(re.search(r"<script[^>]*\bsrc\s*=", src, re.I))
        self.assertIsNone(re.search(r"<link[^>]*rel=[\"']?(stylesheet|preconnect|preload)", src, re.I))

    def test_rendered_page_only_links_the_repo(self):
        with Sandbox() as sb:
            sb.run("collect_stats.py", "--demo")
            out = os.path.join(sb.home, "p.html")
            sb.run("render.py", "--out", out, "--repo-url", "https://github.com/someone/claude-wrapped")
            urls = set(re.findall(r"https?://[^\s\"'`)<>]+", read(out)))
            self.assertEqual(urls, {"https://github.com/someone/claude-wrapped"})

    def test_fonts_are_embedded_from_the_bundled_files(self):
        import base64
        src = read(TEMPLATE)
        fonts = os.path.join(ROOT, "skills", "claude-wrapped", "assets", "fonts")
        for f in ("SofiaSansCondensed-latin.woff2", "InstrumentSans-latin.woff2"):
            b64 = base64.b64encode(read(os.path.join(fonts, f), "rb")).decode()
            self.assertIn(b64, src, f)
        self.assertIn("SIL Open Font License", read(os.path.join(fonts, "OFL.txt")))


if __name__ == "__main__":
    unittest.main()
