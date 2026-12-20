#!/usr/bin/env python3
"""
Claude Wrapped - privacy-safe usage stats collector.

Reads local Claude usage data and writes a stats.json that contains ONLY
aggregate numbers and labels from fixed allowlists. It never outputs prompt
text, file paths, project or folder names, branch names, conversation titles,
connector names you configured, custom skill names, or anything you typed.

Sources (any combination):
  * Claude Code transcripts      ~/.claude/projects/**/*.jsonl  (auto-detected)
  * Claude.ai data export        --export <folder | .zip | conversations.json>

Usage:
  python3 collect_stats.py [--year 2026] [--export PATH] [--out stats.json]
  python3 collect_stats.py --demo --out stats.json      # sample data

Standard library only. Python 3.8+.
"""
import argparse
import collections
import datetime as dt
import glob
import hashlib
import json
import os
import re
import sys
import zipfile

# --------------------------------------------------------------------------
# Allowlists: the only labels that can ever appear in the output.
# --------------------------------------------------------------------------

BUILTIN_TOOLS = {
    "Bash": "Terminal", "Read": "Read files", "Edit": "Edit files",
    "MultiEdit": "Edit files", "Write": "Write files", "Glob": "Find files",
    "Grep": "Search code", "WebSearch": "Web search", "WebFetch": "Read the web",
    "Task": "Subagents", "Agent": "Subagents", "TodoWrite": "Task lists",
    "NotebookEdit": "Notebooks", "Skill": "Skills", "ExitPlanMode": "Plan mode",
    "AskUserQuestion": "Clarifying questions", "BashOutput": "Terminal",
    "KillShell": "Terminal", "SlashCommand": "Slash commands",
    # claude.ai tool names
    "web_search": "Web search", "web_fetch": "Read the web",
    "artifacts": "Artifacts", "repl": "Code execution",
    "analysis": "Code execution", "code_execution": "Code execution",
    "bash_tool": "Code execution", "create_file": "Write files",
    "str_replace": "Edit files", "view": "Read files",
    "google_drive_search": "Connectors", "conversation_search": "Memory",
    "recent_chats": "Memory", "image_search": "Web search",
    "memory_read": "Memory", "memory_append": "Memory", "memory_str_replace": "Memory",
    "memory_write": "Memory", "memory": "Memory",
    "TaskCreate": "Task lists", "TaskUpdate": "Task lists", "TaskList": "Task lists",
    "TaskGet": "Task lists", "ask_user_input_v0": "Clarifying questions",
    "present_files": "Files shared", "SendUserFile": "Files shared",
    "PushNotification": "Notifications", "ReadNotifications": "Notifications",
    "ScheduleWakeup": "Scheduling", "CronCreate": "Scheduling",
    "SubagentHandback": "Subagents", "SendMessage": "Subagents",
    "EnterPlanMode": "Plan mode",
}
# Housekeeping calls that would only inflate the totals.
IGNORED_TOOLS = {"ToolSearch", "tool_search", "TaskOutput", "TaskStop"}
# claude.ai names its built-in integrations "<integration>:<tool>"; these are product features,
# not user-specific connectors, so they get a label. Any other "<x>:<y>" name is a connector.
# Claude Design's own tool names, mapped onto the shared labels above.
DESIGN_TOOL_ALIASES = {"str_replace_edit": "Edit", "read_file": "Read", "grep": "Grep",
                       "write_file": "Write", "run_script": "code_execution",
                       "eval_js": "code_execution", "fork_verifier_agent": "Agent",
                       "list_files": "Glob"}
DESIGN_PREVIEW_TOOLS = {"show_html", "save_screenshot", "multi_screenshot", "view_image"}
ARTIFACT_KIND = {"claude_design": "Designs", "claude_design_systems": "Design systems",
                 "code": "Apps & code", "application/vnd.ant.react": "Apps & code",
                 "text/html": "Apps & code", "html": "Apps & code", "react": "Apps & code",
                 "text/markdown": "Documents", "markdown": "Documents", "document": "Documents",
                 "image/svg+xml": "Visuals", "svg": "Visuals", "mermaid": "Visuals",
                 "application/vnd.ant.mermaid": "Visuals"}
BUILTIN_INTEGRATIONS = {"claude-in-chrome": "Browser use", "visualize": "Visuals",
                        "computer-use": "Computer use"}

# Public, built-in slash commands only (custom commands could be revealing).
BUILTIN_COMMANDS = {
    "/init", "/review", "/compact", "/clear", "/model", "/config", "/cost",
    "/memory", "/mcp", "/agents", "/plugin", "/resume", "/context", "/usage",
    "/security-review", "/code-review", "/simplify", "/loop", "/schedule",
    "/hooks", "/permissions", "/export", "/rewind", "/plan", "/fast", "/stats",
}

# Public skills shipped by Anthropic. Custom skill names are only counted.
PUBLIC_SKILLS = {
    "pdf": "PDF", "docx": "Word", "xlsx": "Excel", "pptx": "PowerPoint",
    "skill-creator": "Skill creator", "frontend-design": "Frontend design",
    "deep-research": "Deep research", "dataviz": "Data viz",
    "canvas-design": "Canvas design", "algorithmic-art": "Generative art",
    "webapp-testing": "Web app testing", "mcp-builder": "MCP builder",
    "brand-guidelines": "Brand guidelines", "theme-factory": "Themes",
    "doc-coauthoring": "Doc co-authoring", "internal-comms": "Internal comms",
    "claude-api": "Claude API", "code-review": "Code review",
    "simplify": "Simplify", "security-review": "Security review",
}

EXT_LANG = {
    "py": "Python", "ipynb": "Python", "js": "JavaScript", "mjs": "JavaScript",
    "cjs": "JavaScript", "jsx": "JavaScript", "ts": "TypeScript",
    "tsx": "TypeScript", "html": "HTML", "htm": "HTML", "css": "CSS",
    "scss": "CSS", "sass": "CSS", "less": "CSS", "md": "Markdown",
    "mdx": "Markdown", "json": "JSON", "jsonl": "JSON", "yml": "YAML",
    "yaml": "YAML", "toml": "TOML", "sql": "SQL", "sh": "Shell", "bash": "Shell",
    "zsh": "Shell", "go": "Go", "rs": "Rust", "java": "Java", "kt": "Kotlin",
    "swift": "Swift", "rb": "Ruby", "php": "PHP", "c": "C", "h": "C",
    "cpp": "C++", "cc": "C++", "hpp": "C++", "cs": "C#", "vue": "Vue",
    "svelte": "Svelte", "astro": "Astro", "r": "R", "lua": "Lua", "dart": "Dart",
    "scala": "Scala", "ex": "Elixir", "exs": "Elixir", "tf": "Terraform",
    "csv": "CSV", "xml": "XML", "svg": "SVG", "txt": "Text", "tex": "LaTeX",
    "dockerfile": "Docker", "prisma": "Prisma", "graphql": "GraphQL",
}

SHELL_TOOLS = {
    "git", "npm", "npx", "pnpm", "yarn", "bun", "node", "deno", "python",
    "python3", "pip", "pip3", "uv", "poetry", "pytest", "docker", "kubectl",
    "make", "cargo", "go", "curl", "gh", "brew", "ls", "cat", "grep", "rg",
    "find", "sed", "awk", "jq", "ffmpeg", "psql", "sqlite3", "supabase",
    "vercel", "terraform", "aws", "gcloud", "ssh", "tsc", "eslint", "prettier",
    "swift", "xcodebuild", "java", "mvn", "gradle", "ruby", "rails", "php",
    "composer", "dotnet", "flutter", "wrangler", "firebase", "netlify",
}

# Topic "genres": keyword lists (English + German). Prompts are scanned in
# memory only; just the category counts are written out.
TOPICS = {
    "Coding": r"\b(code|bug|function|error|debug|refactor|api|deploy|test|"
              r"typescript|python|javascript|react|component|build|compile|"
              r"repo|commit|merge|endpoint|backend|frontend|stack trace|fehler)\b",
    "Writing": r"\b(write|rewrite|draft|essay|email|blog|post|article|copy|"
               r"tone|proofread|edit this|headline|caption|schreib|text|brief)\b",
    "Research": r"\b(research|compare|sources?|study|explain|what is|why does|"
                r"how does|summari[sz]e|overview|recherch|vergleich|erklär)\b",
    "Data": r"\b(data|csv|excel|sheet|sql|query|chart|graph|dashboard|metric|"
            r"analy[sz]e|analysis|statistic|table|daten|auswertung)\b",
    "Design": r"\b(design|ui|ux|layout|figma|logo|colou?r|font|style|mockup|"
              r"landing page|website|gestalt)\b",
    "Business": r"\b(strategy|market|customer|sales|pricing|revenue|pitch|"
                r"business|plan|okr|linkedin|campaign|kunde|angebot|marketing)\b",
    "Learning": r"\b(learn|teach|understand|tutorial|course|quiz|lernen|"
                r"verstehen|beginner|example)\b",
    "Automation": r"\b(automat\w*|workflow|script|pipeline|cron|schedule|agent|"
                  r"mcp|integration|webhook|zapier|n8n)\b",
    "Creative": r"\b(story|poem|idea|brainstorm|name|video|script|youtube|"
                r"image|music|game|creative|idee)\b",
}
TOPIC_RE = {k: re.compile(v, re.I) for k, v in TOPICS.items()}
POLITE_RE = re.compile(r"\b(please|pls|thanks|thank you|thx|danke|bitte|"
                       r"merci|gracias|grazie|cheers)\b", re.I)
# Wrapper tags whose content is not the user's own words. The tag name is captured on its
# own so the closing tag matches even when the opening tag carries attributes.
SYSTEM_TAG_RE = re.compile(
    r"<(system-reminder|command-[a-z]+|local-command-[a-z]+|user-prompt-submit-hook|"
    r"pasted_content)(?:\s[^>]*)?>.*?</\1\s*>", re.S)

# --------------------------------------------------------------------------


def parse_ts(s):
    if not s:
        return None
    try:
        if isinstance(s, (int, float)):
            return dt.datetime.fromtimestamp(s / 1000 if s > 1e11 else s)
        s = s.strip().replace("Z", "+00:00")
        # normalise fractional seconds to exactly 6 digits (exports use 0-9 digits)
        s = re.sub(r"(T\d{2}:\d{2}:\d{2})(?:\.(\d+))?", lambda m: m.group(1) + "." + (m.group(2) or "").ljust(6, "0")[:6], s, count=1)
        t = dt.datetime.fromisoformat(s)
        if t.tzinfo is not None:
            t = t.astimezone().replace(tzinfo=None)  # local wall-clock time
        return t
    except Exception:
        return None


def model_label(m):
    """claude-opus-4-5-20251101 -> 'Opus 4.5'. Anything else -> None."""
    if not m or not isinstance(m, str):
        return None
    m = m.lower()
    fam = re.search(r"(opus|sonnet|haiku|fable)", m)
    if not fam or "claude" not in m and not m.startswith(fam.group(1)):
        return None
    nums = re.findall(r"(?<![0-9])(\d{1,2})(?![0-9])", m)
    ver = ".".join(nums[:2]) if nums else ""
    return (fam.group(1).capitalize() + (" " + ver if ver else "")).strip()


def words(text):
    return len(re.findall(r"\w+", text or ""))


class Acc:
    """Accumulates everything in memory; only aggregates leave."""

    def __init__(self, year):
        self.year = year
        self.prompts = []           # (datetime, n_words) per human prompt
        self.prompt_days = collections.Counter()
        self.sessions = {}          # id -> [first, last, source]
        self.session_times = collections.defaultdict(list)
        self.tokens = collections.Counter()
        self.models = collections.Counter()
        self.tools = collections.Counter()
        self.mcp_servers = set()
        self.mcp_calls = 0
        self.skill_calls = 0
        self.skills_distinct = set()
        self.public_skills = collections.Counter()
        self.agents = 0
        self.plan_mode = 0
        self.commands = collections.Counter()
        self.custom_commands = 0
        self.langs = collections.Counter()
        self.lines_written = 0
        self.files_touched = set()
        self.shell = collections.Counter()
        self.git_commits = 0
        self.test_runs = 0
        self.web = 0
        self.interrupts = 0
        self.polite = 0
        self.topics = collections.Counter()
        self.surfaces = collections.Counter()
        self.attachments = 0
        self.projects = 0
        self.seen_msg = set()
        self.seen_tool = set()
        self.sources = set()
        self.time_days = {}         # date -> (seconds, unfocused_seconds) from Reflect
        self.artifacts = collections.Counter()   # artifact category -> count (no titles)
        self.malformed = 0          # records that could not be parsed (count only, never content)
        self.owners = set()         # account ids seen in exports (kept in memory, never written)
        self.allow_multiple_accounts = False

    def _safe(self, fn, *args):
        """Run one record's parser; a malformed record is counted, never echoed."""
        try:
            fn(*args)
        except Exception:
            self.malformed += 1

    def in_year(self, t):
        return t is not None and t.year == self.year

    # ---- shared -----------------------------------------------------------
    def add_prompt(self, t, text, sid, surface):
        text = SYSTEM_TAG_RE.sub("", text or "").strip()
        if not text:
            return
        if text.startswith("[Request interrupted"):
            self.interrupts += 1
            return
        if text.startswith("Caveat:") or text.startswith("<"):
            return
        n = words(text)
        self.prompts.append((t, n))
        self.prompt_days[t.date()] += 1
        if POLITE_RE.search(text):
            self.polite += 1
        for k, rx in TOPIC_RE.items():
            if rx.search(text):
                self.topics[k] += 1
        if surface:
            self.surfaces[surface] += 1
        self.touch(sid, t)

    def touch(self, sid, t, source=None):
        s = self.sessions.setdefault(sid, [t, t, source])
        if t < s[0]:
            s[0] = t
        if t > s[1]:
            s[1] = t
        self.session_times[sid].append(t)

    def add_tool(self, name, inp):
        inp = inp if isinstance(inp, dict) else {}
        if name in IGNORED_TOOLS:
            return
        server = None
        if name.startswith("mcp__"):
            server = name.split("__")[1] if name.count("__") >= 1 else ""
            for k, v in BUILTIN_INTEGRATIONS.items():
                if server.endswith(k.replace("-", "_")) or server.endswith(k):
                    self.tools[v] += 1
                    return
        elif ":" in name and name not in BUILTIN_TOOLS:
            server = name.split(":", 1)[0]
            if server in BUILTIN_INTEGRATIONS:
                self.tools[BUILTIN_INTEGRATIONS[server]] += 1
                return
        if server is not None:
            self.mcp_calls += 1
            self.mcp_servers.add(server)  # only the COUNT is exported
            self.tools["Connectors"] += 1
            return
        label = BUILTIN_TOOLS.get(name)
        if label:
            self.tools[label] += 1
        else:
            self.tools["Other tools"] += 1
        if name in ("Task", "Agent"):
            self.agents += 1
        elif name == "ExitPlanMode":
            self.plan_mode += 1
        elif name == "Skill":
            self.skill_calls += 1
            sk = str(inp.get("skill") or inp.get("command") or "")
            self.skills_distinct.add(sk)
            short = sk.split(":")[-1]
            if short in PUBLIC_SKILLS:
                self.public_skills[PUBLIC_SKILLS[short]] += 1
        elif name in ("WebSearch", "WebFetch", "web_search", "web_fetch"):
            self.web += 1
        elif name in ("Write", "Edit", "MultiEdit", "NotebookEdit", "create_file", "str_replace"):
            path = str(inp.get("file_path") or inp.get("notebook_path") or inp.get("path") or "")
            base = os.path.basename(path).lower()
            ext = "dockerfile" if base == "dockerfile" else (base.rsplit(".", 1)[-1] if "." in base else "")
            if ext in EXT_LANG:
                self.langs[EXT_LANG[ext]] += 1
            if path:
                self.files_touched.add(hash(path))  # count only
            body = inp.get("content") or inp.get("new_string") or inp.get("new_str") or inp.get("file_text") or ""
            if name == "MultiEdit":
                body = "\n".join(str(e.get("new_string", "")) for e in inp.get("edits", []) if isinstance(e, dict))
            if isinstance(body, str) and body:
                self.lines_written += body.count("\n") + 1
        elif name == "Bash":
            cmd = str(inp.get("command") or "")
            for seg in re.split(r"&&|\|\||;|\|", cmd):
                tok = seg.strip().split()
                while tok and ("=" in tok[0] or tok[0] in ("sudo", "cd", "time", "env")):
                    if tok[0] == "cd":
                        tok = []
                        break
                    tok = tok[1:]
                if tok:
                    first = os.path.basename(tok[0])
                    if first in SHELL_TOOLS:
                        self.shell[first] += 1
            if re.search(r"\bgit\s+commit\b", cmd):
                self.git_commits += 1
            if re.search(r"\b(pytest|jest|vitest|mocha|playwright test|npm (run )?test|"
                         r"pnpm (run )?test|yarn test|go test|cargo test|rspec|phpunit)\b", cmd):
                self.test_runs += 1

    # ---- Claude Code ------------------------------------------------------
    def read_claude_code(self, root):
        files = glob.glob(os.path.join(root, "projects", "**", "*.jsonl"), recursive=True)
        if not files:
            return 0
        self.sources.add("Claude Code")
        for f in files:
            try:
                fh = open(f, encoding="utf-8", errors="replace")
            except OSError:
                continue
            with fh:
                for line in fh:
                    if not line.strip():
                        continue
                    try:
                        d = json.loads(line)
                    except Exception:
                        self.malformed += 1
                        continue
                    if isinstance(d, dict):
                        self._safe(self._cc_record, d)
                    else:
                        self.malformed += 1
        return len(files)

    def _cc_record(self, d):
        typ = d.get("type")
        if typ not in ("user", "assistant"):
            return
        t = parse_ts(d.get("timestamp"))
        if not self.in_year(t):
            return
        sid = "cc:" + str(d.get("sessionId", ""))
        msg = d.get("message") or {}
        surface = {"cli": "Terminal", "claude-desktop": "Desktop app",
                   "claude-vscode": "VS Code", "sdk-cli": "Agent SDK",
                   "sdk-ts": "Agent SDK", "sdk-py": "Agent SDK",
                   "claude-jetbrains": "JetBrains", "remote": "Web"}.get(d.get("entrypoint"), "Claude Code")
        if typ == "user":
            if d.get("isMeta") or d.get("isSidechain") or d.get("toolUseResult") is not None:
                self.touch(sid, t, "code")
                return
            c = msg.get("content")
            if isinstance(c, str):
                text = c
            elif isinstance(c, list):
                if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
                    self.touch(sid, t, "code")
                    return
                text = "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
            else:
                return
            m = re.search(r"<command-name>\s*(/[\w:-]+)", text or "")
            if m:
                cmd = m.group(1)
                if cmd in BUILTIN_COMMANDS:
                    self.commands[cmd] += 1
                else:
                    self.custom_commands += 1
                self.touch(sid, t, "code")
                return
            self.add_prompt(t, text, sid, surface)
            self.sessions[sid][2] = "code"
            return
        # assistant
        self.touch(sid, t, "code")
        mid = msg.get("id") or d.get("uuid")
        if mid and mid not in self.seen_msg:
            self.seen_msg.add(mid)
            u = msg.get("usage") or {}
            self.tokens["input"] += int(u.get("input_tokens") or 0)
            self.tokens["output"] += int(u.get("output_tokens") or 0)
            self.tokens["cache_read"] += int(u.get("cache_read_input_tokens") or 0)
            self.tokens["cache_write"] += int(u.get("cache_creation_input_tokens") or 0)
            ml = model_label(msg.get("model"))
            if ml:
                self.models[ml] += 1
        for b in msg.get("content") or []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                tid = b.get("id")
                if tid in self.seen_tool:
                    continue
                self.seen_tool.add(tid)
                self.add_tool(str(b.get("name", "")), b.get("input"))

    # ---- Claude.ai export --------------------------------------------------
    def read_export(self, path):
        ex = load_export(path)
        if ex is None:
            return 0
        self.malformed += ex["malformed"]
        owners = self.owners | ex["owners"]
        if len(owners) > 1 and not self.allow_multiple_accounts:
            print(f"Found exports from {len(owners)} accounts. Point --export at one export, "
                  f"or pass --allow-multiple-accounts.", file=sys.stderr)
            sys.exit(2)
        self.owners = owners
        for recs in ex["cloud"]:
            self.read_cloud(recs)
        for rows in ex["time"]:
            self.read_time(rows)
        for chat in ex["design"]:
            self._safe(self.read_design, chat, owners)
        self.read_artifacts(ex["artifacts"], owners)
        convs = ex["conversations"]
        self.projects += ex["projects"]
        n = 0
        for c in convs:
            if not isinstance(c, dict):
                self.malformed += 1
                continue
            acct = (c.get("account") or {}).get("uuid") if isinstance(c.get("account"), dict) else None
            if owners and acct and str(acct) not in owners:
                continue  # not this account's conversation
            n += 1
            self.sources.add("Claude.ai")
            sid = "ai:" + str(c.get("uuid", id(c)))
            for m in c.get("chat_messages") or []:
                self._safe(self._chat_message, sid, m)
        return n

    def _chat_message(self, sid, m):
        t = parse_ts(m.get("created_at"))
        if not self.in_year(t):
            return
        sender = m.get("sender")
        content = m.get("content") or []
        text = m.get("text") or "\n".join(
            b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
        if sender == "human":
            self.add_prompt(t, text, sid, "Claude.ai")
            if sid in self.sessions:
                self.sessions[sid][2] = "chat"
            self.attachments += len(m.get("attachments") or []) + len(m.get("files") or [])
            return
        self.touch(sid, t, "chat")
        # export has no token counts: estimate (about 0.75 words per token)
        self.tokens["output_est"] += int(words(text) / 0.75)
        for b in content:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                self.add_tool(str(b.get("name", "")), b.get("input"))

    # ---- Claude Code on the web (claude_code_cloud/session_transcripts.json) --
    def read_cloud(self, recs):
        if not recs:
            return
        self.sources.add("Claude Code")
        for r in recs:
            if not isinstance(r, dict):
                self.malformed += 1
                continue
            self._safe(self._cloud_record, r)

    def _cloud_record(self, r):
        t = parse_ts(r.get("created_at"))
        if not self.in_year(t):
            return
        sid = "cloud:" + str(r.get("session_id", ""))
        blocks = [b for b in (r.get("content") or []) if isinstance(b, dict)]
        if r.get("role") == "user":
            # tool results, subagent turns and continuation chunks are not prompts
            if r.get("parent_tool_use_id") or any(b.get("type") == "tool_result" for b in blocks):
                self.touch(sid, t, "code")
                return
            text = "\n".join(b.get("text") or "" for b in blocks
                             if b.get("type") == "text" and not b.get("continues_previous_block"))
            m = re.search(r"<command-name>\s*(/[\w:-]+)", text)
            if m:
                if m.group(1) in BUILTIN_COMMANDS:
                    self.commands[m.group(1)] += 1
                else:
                    self.custom_commands += 1
                self.touch(sid, t, "code")
                return
            self.add_prompt(t, text, sid, "Cloud")
            if sid in self.sessions:
                self.sessions[sid][2] = "code"
            else:
                self.touch(sid, t, "code")
            return
        self.touch(sid, t, "code")
        for b in blocks:
            if b.get("type") != "tool_use" or b.get("continues_previous_block"):
                continue
            tid = b.get("tool_use_id")
            if tid:
                if tid in self.seen_tool:
                    continue
                self.seen_tool.add(tid)
            inp = b.get("input")
            if isinstance(inp, str):
                try:
                    inp = json.loads(inp)
                except Exception:
                    inp = {}
            self.add_tool(str(b.get("name") or ""), inp)
        for b in blocks:
            if b.get("type") == "text":
                self.tokens["output_est"] += int(words(b.get("text") or "") / 0.75)

    # ---- Claude Design (design_chats/<chat>.json) ---------------------------
    def read_design(self, chat, owners):
        sid = "design:" + str(chat.get("uuid", id(chat)))
        found = False
        for m in chat.get("messages") or []:
            if not isinstance(m, dict):
                self.malformed += 1
                continue
            try:
                found |= self._design_message(sid, m, owners)
            except Exception:
                self.malformed += 1
        if found:
            self.sources.add("Claude Design")
            if sid in self.sessions:
                self.sessions[sid][2] = "design"

    def _design_message(self, sid, m, owners):
        """Returns True when the message falls in the year."""
        c = m.get("content") if isinstance(m.get("content"), dict) else {}
        t = parse_ts(c.get("timestamp") or m.get("created_at"))
        if not self.in_year(t):
            return False
        if m.get("role") == "user":
            author = c.get("authorAccountUuid")
            if author and owners and str(author) not in owners:
                return True  # a collaborator's message in a shared project
            self.add_prompt(t, str(c.get("content") or ""), sid, "Claude Design")
            if sid in self.sessions:
                self.sessions[sid][2] = "design"
            return True
        self.touch(sid, t, "design")
        self.tokens["output_est"] += int(words(str(c.get("content") or "")) / 0.75)
        for b in c.get("contentBlocks") or []:
            tc = b.get("toolCall") if isinstance(b, dict) else None
            if not isinstance(tc, dict):
                continue
            name = str(tc.get("name") or "")
            if name in ("done",):
                continue
            if name in DESIGN_PREVIEW_TOOLS:
                self.tools["Design previews"] += 1
                continue
            self.add_tool(DESIGN_TOOL_ALIASES.get(name, name), tc.get("input"))
        return True

    # ---- artifacts (artifact_data/.../artifacts.json): counted by category only ----
    def read_artifacts(self, rows, owners):
        for r in rows:
            self._safe(self._artifact, r, owners)

    def _artifact(self, r, owners):
        t = parse_ts(r.get("created_at"))
        if not self.in_year(t):
            return
        if owners and r.get("owner_account") and str(r["owner_account"]) not in owners:
            return
        self.artifacts[ARTIFACT_KIND.get(str(r.get("type") or ""), "Other")] += 1

    # ---- Reflect "time spent" (reflections/<account>/time_spent.json) ------
    def read_time(self, rows):
        for x in rows or []:
            self._safe(self._time_row, x)

    def _time_row(self, x):
        d = dt.date.fromisoformat(str(x.get("date", ""))[:10])
        if d.year != self.year:
            return
        sec = int(x.get("seconds") or 0)
        unf = int(x.get("unfocused_seconds") or 0)
        self.time_days[d] = max(self.time_days.get(d, (0, 0)), (sec, unf))

    # ---- output --------------------------------------------------------------
    def result(self):
        if not self.prompts:
            return None
        days = sorted(self.prompt_days)
        streak = best = 1
        best_end = days[0]
        for a, b in zip(days, days[1:]):
            streak = streak + 1 if (b - a).days == 1 else 1
            if streak > best:
                best, best_end = streak, b
        hours = [0] * 24
        weekdays = [0] * 7
        months = [0] * 12
        for t, _ in self.prompts:
            hours[t.hour] += 1
            weekdays[t.weekday()] += 1
            months[t.month - 1] += 1
        n = len(self.prompts)
        night = sum(hours[h] for h in (22, 23, 0, 1, 2, 3, 4))
        early = sum(hours[h] for h in (5, 6, 7))
        busiest_day, busiest_count = self.prompt_days.most_common(1)[0]

        # active time: sum of gaps < 30 min inside each session
        active_min = 0.0
        longest_session = 0.0
        for ts in self.session_times.values():
            ts.sort()
            s = sum(min((b - a).total_seconds(), 1800) for a, b in zip(ts, ts[1:])
                    if (b - a).total_seconds() < 1800) / 60
            active_min += s
            longest_session = max(longest_session, s)
        lens = [w for _, w in self.prompts]
        code_sessions = sum(1 for s in self.sessions.values() if s[2] == "code")
        design_sessions = sum(1 for s in self.sessions.values() if s[2] == "design")
        chat_sessions = sum(1 for s in self.sessions.values() if s[2] == "chat")

        tok = dict(self.tokens)
        out_tokens = tok.get("output", 0) + tok.get("output_est", 0)
        features = {
            "Subagents": self.agents > 0,
            "Connectors (MCP)": self.mcp_calls > 0,
            "Skills": self.skill_calls > 0,
            "Plan mode": self.plan_mode > 0 or self.commands.get("/plan", 0) > 0,
            "Web research": self.web > 0,
            "Agentic coding": self.lines_written > 0,
            "Terminal": self.tools.get("Terminal", 0) > 0,
            "Multiple models": len(self.models) > 1,
            "Artifacts": self.tools.get("Artifacts", 0) > 0 or sum(self.artifacts.values()) > 0,
            "Code execution": self.tools.get("Code execution", 0) > 0,
            "Git workflow": self.git_commits > 0,
            "Automated tests": self.test_runs > 0,
        }

        res = {
            "schema": 1,
            "year": self.year,
            "generated": dt.date.today().isoformat(),
            "sources": sorted(self.sources),
            "days_active": len(days),
            "longest_streak": best,
            "streak_end": best_end.isoformat(),
            "first_day": days[0].isoformat(),
            "busiest_day": busiest_day.isoformat(),
            "busiest_day_prompts": busiest_count,
            "calendar": {d.isoformat(): c for d, c in self.prompt_days.items()},
            "prompts": n,
            "sessions": len(self.sessions),
            "code_sessions": code_sessions,
            "chat_sessions": chat_sessions,
            "design_sessions": design_sessions,
            "active_hours": round(active_min / 60, 1),
            "longest_session_min": round(longest_session),
            "hours": hours,
            "weekdays": weekdays,
            "months": months,
            "night_share": round(night / n, 3),
            "early_share": round(early / n, 3),
            "weekend_share": round((weekdays[5] + weekdays[6]) / n, 3),
            "avg_prompt_words": round(sum(lens) / n, 1),
            "longest_prompt_words": max(lens),
            "polite_share": round(self.polite / n, 3),
            "interrupts": self.interrupts,
            "tokens": {
                "input": tok.get("input", 0),
                "output": out_tokens,
                "cache_read": tok.get("cache_read", 0),
                "cache_write": tok.get("cache_write", 0),
                "output_is_estimate": tok.get("output", 0) == 0 and tok.get("output_est", 0) > 0,
            },
            "words_by_claude": int(out_tokens * 0.75),
            "models": dict(self.models.most_common(6)),
            "tools": dict(self.tools.most_common(12)),
            "tool_calls": sum(self.tools.values()),
            "connectors_used": len(self.mcp_servers),
            "connector_calls": self.mcp_calls,
            "skills_used": len(self.skills_distinct),
            "skill_calls": self.skill_calls,
            "public_skills": dict(self.public_skills.most_common(5)),
            "subagents": self.agents,
            "plan_mode": self.plan_mode,
            "commands": dict(self.commands.most_common(5)),
            "custom_commands": self.custom_commands,
            "languages": dict(self.langs.most_common(8)),
            "lines_written": self.lines_written,
            "files_touched": len(self.files_touched),
            "shell": dict(self.shell.most_common(6)),
            "git_commits": self.git_commits,
            "test_runs": self.test_runs,
            "web_lookups": self.web,
            "topics": dict(self.topics.most_common(6)),
            "surfaces": dict(self.surfaces.most_common(5)),
            "attachments": self.attachments,
            "chat_projects": self.projects,
            "features": features,
        }
        if self.artifacts:
            res["artifacts"] = {"made": sum(self.artifacts.values()),
                                "by_kind": dict(self.artifacts.most_common())}
        if self.time_days:
            td = sorted(self.time_days)
            tot = sum(v[0] for v in self.time_days.values())
            unf = sum(v[1] for v in self.time_days.values())
            bd = max(td, key=lambda d: self.time_days[d][0])
            res["time"] = {
                "hours": round(tot / 3600, 1),
                "focused_hours": round((tot - unf) / 3600, 1),
                "since": td[0].isoformat(),
                "days": sum(1 for v in self.time_days.values() if v[0] > 0),
                "best_day": bd.isoformat(),
                "best_day_hours": round(self.time_days[bd][0] / 3600, 1),
            }
        res["archetype"] = archetype(res)
        return res


# Files we read from a Claude.ai export. Older exports are one zip; newer ones arrive as
# several zips (conversations-000.zip, claude_code_cloud-000.zip, reflections-000.zip,
# design_chats-000.zip, artifact_data-000.zip, ...) listed in a manifest. Everything else in
# the export (memories, projects' content, account data, login history, channels) is never opened.
EXPORT_ZIP_RE = re.compile(r"^(data-.*|(conversations|projects|reflections|claude_code_cloud|"
                           r"design_chats|artifact_data)-\d+)\.zip$")


def _export_kind(name):
    parts = name.replace("\\", "/").split("/")
    base = parts[-1]
    if base.startswith("channel_"):
        return None
    if base in ("conversations.json", "projects.json", "session_transcripts.json",
                "time_spent.json", "artifacts.json"):
        return base
    if base.endswith(".json") and any(p.startswith("design_chats") for p in parts[:-1]):
        return "design"
    return None


MAX_FILE_BYTES = 2 * 1024 ** 3   # skip any single file or zip member over 2 GiB


def _export_part(name, raw, ex, seen):
    """Parse one export file by its name; identical files are read once."""
    kind = _export_kind(name)
    if not kind:
        return
    h = hashlib.sha1(raw).hexdigest()
    if h in seen:
        return
    seen.add(h)
    try:
        d = json.loads(raw)
    except Exception:
        ex["malformed"] += 1
        return
    if kind == "conversations.json" and isinstance(d, list):
        ex["conversations"] += d
        ex["owners"].update(str(c["account"]["uuid"]) for c in d
                            if isinstance(c, dict) and isinstance(c.get("account"), dict)
                            and c["account"].get("uuid"))
    elif kind == "projects.json" and isinstance(d, list):
        ex["projects"] += len(d)
    elif kind == "session_transcripts.json":
        recs = d.get("claude_code_cloud") if isinstance(d, dict) else d
        if isinstance(recs, list):
            ex["cloud"].append(recs)
    elif kind == "time_spent.json":
        rows = d.get("reflections") if isinstance(d, dict) else d
        if isinstance(d, dict) and d.get("account_uuid"):
            ex["owners"].add(str(d["account_uuid"]))
        if isinstance(rows, list):
            ex["time"].append(rows)
    elif kind == "artifacts.json":
        rows = d.get("artifacts") if isinstance(d, dict) else d
        if isinstance(rows, list):
            ex["artifacts"] += [r for r in rows if isinstance(r, dict)]
    elif kind == "design" and isinstance(d, dict) and isinstance(d.get("messages"), list):
        ex["design"].append(d)


def _read_zip(path, ex, seen):
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            if not _export_kind(info.filename):
                continue
            if info.file_size > MAX_FILE_BYTES:
                ex["skipped"] += 1
                continue
            _export_part(info.filename, z.read(info), ex, seen)


def load_export(path):
    """Collect the usable parts of a Claude.ai export.

    `path` may be the export folder (or a folder such as Downloads holding the unzipped
    parts and/or the export zips), a single export zip, or one of the JSON files.
    Returns a dict of the parts found, or None. Errors are reported by type and count
    only: no file names, paths or field values are printed.
    """
    path = os.path.expanduser(path)
    ex = {"conversations": [], "projects": 0, "cloud": [], "time": [], "design": [],
          "artifacts": [], "owners": set(), "malformed": 0, "skipped": 0}
    seen = set()

    def read_file(fp, name):
        if os.path.getsize(fp) > MAX_FILE_BYTES:
            ex["skipped"] += 1
            return
        with open(fp, "rb") as fh:
            _export_part(name, fh.read(), ex, seen)

    def read_zip(fp):
        # Any failure inside one zip (corrupt, encrypted, unsupported compression, zlib
        # error...) counts as malformed; the other zips and files are still read.
        try:
            _read_zip(fp, ex, seen)
        except Exception:
            ex["malformed"] += 1

    try:
        if os.path.isdir(path):
            root_depth = path.rstrip(os.sep).count(os.sep)
            for dp, dns, fns in os.walk(path):
                dns[:] = [d for d in dns if not d.startswith(".")]
                if dp.count(os.sep) - root_depth >= 3:
                    dns[:] = []
                for fn in fns:
                    fp = os.path.join(dp, fn)
                    rel = os.path.relpath(fp, path)
                    if _export_kind(rel):
                        read_file(fp, rel)
                    elif EXPORT_ZIP_RE.match(fn) and zipfile.is_zipfile(fp):
                        read_zip(fp)
        elif zipfile.is_zipfile(path):
            read_zip(path)
        else:
            read_file(path, os.path.basename(path))
    except Exception as e:
        print(f"! Could not read the export ({type(e).__name__}).", file=sys.stderr)
        return None
    if ex["skipped"]:
        print(f"! Skipped {ex['skipped']} file(s) over 2 GiB.", file=sys.stderr)
    if not any(ex[k] for k in ("conversations", "cloud", "time", "design", "artifacts")):
        print("! No Claude.ai export files found at that path.", file=sys.stderr)
        return None
    return ex


ARCHETYPES = {
    "orchestrator": ("The Orchestrator", "You don't prompt, you conduct. Subagents, connectors and skills worked in concert while you set the direction."),
    "architect": ("The Architect", "Plan first, build second. You thought in systems and let Claude handle the scaffolding."),
    "shipper": ("The Shipper", "Commit, test, repeat. You turned conversations into working software at a relentless pace."),
    "researcher": ("The Researcher", "Curious by default. You used Claude to dig, compare and make sense of the world."),
    "wordsmith": ("The Wordsmith", "Every sentence earned its place. You and Claude drafted, cut and polished until it sang."),
    "analyst": ("The Analyst", "Numbers told you stories. You turned raw data into answers worth acting on."),
    "nightowl": ("The Night Owl", "While the world slept, you built. Your best ideas arrived after dark."),
    "marathoner": ("The Marathoner", "Consistency is your superpower. You showed up day after day and stacked the wins."),
    "explorer": ("The Explorer", "You tried a bit of everything, and found new ways to work along the way."),
}


def archetype(r):
    n = max(r["prompts"], 1)
    topics = r["topics"]
    tshare = {k: v / n for k, v in topics.items()}
    s = {
        "orchestrator": (r["subagents"] + r["connector_calls"] / 3 + r["skill_calls"]) / n * 4,
        "architect": (r["plan_mode"] * 6 + r["commands"].get("/plan", 0) * 6) / n + tshare.get("Design", 0) * 0.4,
        "shipper": (r["git_commits"] * 2 + r["test_runs"]) / n + (r["lines_written"] / n) / 400,
        "researcher": r["web_lookups"] / n + tshare.get("Research", 0) * 0.9,
        "wordsmith": tshare.get("Writing", 0) * 1.1,
        "analyst": tshare.get("Data", 0) * 1.1,
        "nightowl": r["night_share"] * 1.6,
        "marathoner": r["longest_streak"] / 30,
        "explorer": 0.25,
    }
    key = max(s, key=s.get)
    name, blurb = ARCHETYPES[key]
    return {"key": key, "name": name, "blurb": blurb}


def demo(year):
    """Plausible sample data so the template can be previewed."""
    import random
    rnd = random.Random(42)
    cal = {}
    d = dt.date(year, 1, 6)
    while d <= dt.date(year, 12, 18):
        wk = d.weekday() >= 5
        ramp = 0.45 + 0.5 * (d.timetuple().tm_yday / 365)
        if rnd.random() < (0.35 if wk else 0.82) * ramp + 0.1:
            cal[d.isoformat()] = max(1, int(rnd.gauss(14, 9) * ramp + 3))
        d += dt.timedelta(days=1)
    prompts = sum(cal.values())
    hours = [1, 0, 0, 0, 0, 1, 3, 9, 22, 41, 55, 60, 38, 44, 58, 61, 54, 47, 33, 29, 36, 40, 27, 9]
    scale = prompts / sum(hours)
    hours = [round(h * scale) for h in hours]
    months = [0] * 12
    weekdays = [0] * 7
    for k, v in cal.items():
        months[int(k[5:7]) - 1] += v
        weekdays[dt.date.fromisoformat(k).weekday()] += v
    hours[-1] += prompts - sum(hours)
    days = sorted(cal)
    busiest = max(cal, key=cal.get)
    r = {
        "schema": 1, "year": year, "generated": dt.date.today().isoformat(), "demo": True,
        "sources": ["Claude Code", "Claude.ai"],
        "days_active": len(cal), "longest_streak": 23, "streak_end": f"{year}-10-17",
        "first_day": days[0], "busiest_day": busiest, "busiest_day_prompts": cal[busiest],
        "calendar": cal, "prompts": prompts, "sessions": 612, "code_sessions": 388,
        "chat_sessions": 224, "active_hours": 641.5, "longest_session_min": 312,
        "hours": hours, "weekdays": weekdays, "months": months,
        "night_share": round(sum(hours[h] for h in (22,23,0,1,2,3,4)) / prompts, 3), "early_share": 0.02,
        "weekend_share": round((weekdays[5] + weekdays[6]) / prompts, 3),
        "avg_prompt_words": 38.4, "longest_prompt_words": 1840, "polite_share": 0.31,
        "interrupts": 214,
        "tokens": {"input": 9_400_000, "output": 4_870_000, "cache_read": 612_000_000,
                   "cache_write": 41_000_000, "output_is_estimate": False},
        "words_by_claude": 3_652_500,
        "models": {"Opus 4.5": 5210, "Sonnet 4.5": 3880, "Opus 5": 2440, "Haiku 4.5": 610},
        "tools": {"Read files": 9120, "Terminal": 7340, "Edit files": 6180, "Search code": 3020,
                  "Connectors": 1460, "Write files": 1290, "Subagents": 640, "Web search": 588,
                  "Skills": 212, "Task lists": 940, "Plan mode": 96},
        "tool_calls": 30886, "connectors_used": 9, "connector_calls": 1460,
        "skills_used": 14, "skill_calls": 212,
        "public_skills": {"PDF": 31, "Excel": 22, "Frontend design": 18},
        "subagents": 640, "plan_mode": 96, "commands": {"/compact": 81, "/init": 12, "/review": 9},
        "custom_commands": 44,
        "languages": {"TypeScript": 2310, "Python": 1480, "Markdown": 990, "CSS": 520,
                      "SQL": 310, "HTML": 240},
        "lines_written": 148_300, "files_touched": 2140,
        "shell": {"git": 2210, "npm": 1340, "python3": 880, "ls": 640, "curl": 210},
        "git_commits": 486, "test_runs": 702, "web_lookups": 588,
        "topics": {"Coding": 2210, "Automation": 980, "Writing": 720, "Data": 610,
                   "Business": 420, "Design": 380},
        "surfaces": {"Desktop app": 2010, "Terminal": 1240, "Claude.ai": 1020, "VS Code": 310},
        "attachments": 188, "chat_projects": 7,
        "features": {"Subagents": True, "Connectors (MCP)": True, "Skills": True, "Plan mode": True,
                     "Web research": True, "Agentic coding": True, "Terminal": True,
                     "Multiple models": True, "Artifacts": True, "Code execution": True,
                     "Git workflow": True, "Automated tests": False},
        "design_sessions": 46,
        "artifacts": {"made": 38, "by_kind": {"Apps & code": 17, "Designs": 12, "Documents": 6,
                                              "Design systems": 3}},
        "time": {"hours": 186.4, "focused_hours": 151.2, "since": f"{year}-10-05", "days": 58,
                 "best_day": f"{year}-11-18", "best_day_hours": 7.9},
    }
    r["archetype"] = archetype(r)
    return r


# --------------------------------------------------------------------------
# Privacy gate: every string in the output must be an allowlisted label,
# a date, or a fixed key. Anything else aborts.
# --------------------------------------------------------------------------
FEATURE_KEYS = {"Subagents", "Connectors (MCP)", "Skills", "Plan mode", "Web research",
                "Agentic coding", "Terminal", "Multiple models", "Artifacts", "Code execution",
                "Git workflow", "Automated tests"}
SURFACES = {"Terminal", "Desktop app", "VS Code", "Agent SDK", "JetBrains", "Web", "Cloud",
            "Claude Code", "Claude Design", "Claude.ai"}
SOURCES = {"Claude Code", "Claude.ai", "Claude Design"}
TOOL_LABELS = (set(BUILTIN_TOOLS.values()) | set(BUILTIN_INTEGRATIONS.values())
               | {"Connectors", "Other tools", "Design previews"})
ARTIFACT_LABELS = set(ARTIFACT_KIND.values()) | {"Other"}

# Every key the collector (and render.py) may write, at any depth, outside the label dicts.
SCHEMA_KEYS = {
    "schema", "year", "generated", "demo", "sources", "days_active", "longest_streak",
    "streak_end", "first_day", "busiest_day", "busiest_day_prompts", "calendar", "prompts",
    "sessions", "code_sessions", "chat_sessions", "design_sessions", "active_hours",
    "longest_session_min", "hours", "peak_hour", "weekdays", "months", "night_share",
    "early_share", "weekend_share", "avg_prompt_words", "longest_prompt_words", "polite_share",
    "interrupts", "tokens", "input", "output", "cache_read", "cache_write", "output_is_estimate",
    "words_by_claude", "models", "tools", "tool_calls", "connectors_used", "connector_calls",
    "skills_used", "skill_calls", "public_skills", "subagents", "plan_mode", "commands",
    "custom_commands", "languages", "lines_written", "files_touched", "shell", "git_commits",
    "test_runs", "web_lookups", "topics", "surfaces", "attachments", "chat_projects", "features",
    "artifacts", "made", "by_kind", "time", "hours", "focused_hours", "since", "days",
    "best_day", "best_day_hours", "archetype", "key", "name", "blurb",
}

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MODEL_RE = re.compile(r"^(Opus|Sonnet|Haiku|Fable)( \d{1,2}(\.\d{1,2})?)?$")

# Dicts whose keys are labels rather than schema keys: field -> test for one key.
LABEL_FIELDS = {
    "calendar": DATE_RE.match,
    "models": MODEL_RE.match,
    "tools": TOOL_LABELS.__contains__,
    "public_skills": set(PUBLIC_SKILLS.values()).__contains__,
    "commands": BUILTIN_COMMANDS.__contains__,
    "languages": set(EXT_LANG.values()).__contains__,
    "shell": SHELL_TOOLS.__contains__,
    "topics": set(TOPICS).__contains__,
    "surfaces": SURFACES.__contains__,
    "features": FEATURE_KEYS.__contains__,
    "by_kind": ARTIFACT_LABELS.__contains__,
}

# String values may only be one of these labels, a date or a model label.
SAFE_VALUES = (TOOL_LABELS | set(PUBLIC_SKILLS.values()) | BUILTIN_COMMANDS
               | set(EXT_LANG.values()) | SHELL_TOOLS | set(TOPICS) | SURFACES | SOURCES
               | FEATURE_KEYS | ARTIFACT_LABELS | set(ARCHETYPES)
               | {a[0] for a in ARCHETYPES.values()} | {a[1] for a in ARCHETYPES.values()})


class PrivacyError(ValueError):
    pass


def privacy_check(obj, path="$", field=None):
    """Raise PrivacyError unless every key and string is on an allowlist.

    The message names only the JSON path, never the offending text.
    """
    if isinstance(obj, dict):
        label_ok = LABEL_FIELDS.get(field)
        for k, v in obj.items():
            ok = isinstance(k, str) and (bool(label_ok(k)) if label_ok else k in SCHEMA_KEYS)
            if not ok:
                raise PrivacyError(f"Privacy gate blocked an unexpected key in {path}")
            privacy_check(v, f"{path}.{k}" if not label_ok else f"{path}[label]", k if not label_ok else None)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            privacy_check(v, f"{path}[{i}]", field)
    elif isinstance(obj, str):
        if not (obj in SAFE_VALUES or DATE_RE.match(obj) or MODEL_RE.match(obj)):
            raise PrivacyError(f"Privacy gate blocked an unexpected string at {path}")
    elif obj is None or isinstance(obj, (bool, int, float)):
        return
    else:
        raise PrivacyError(f"Privacy gate blocked an unexpected value type at {path}")


# Outputs go to their own folder in the home directory, never the current folder: in
# Claude Code that is usually a work repository, where `git add .` would pick them up.
DEFAULT_OUT_DIR = os.path.join("~", "claude-wrapped")


def default_out(name):
    d = os.path.expanduser(DEFAULT_OUT_DIR)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, name)


def main():
    ap = argparse.ArgumentParser(description="Collect privacy-safe Claude usage stats.")
    ap.add_argument("--year", type=int, default=dt.date.today().year)
    ap.add_argument("--claude-dir", action="append",
                    help="Claude Code config dir (default: ~/.claude and $CLAUDE_CONFIG_DIR)")
    ap.add_argument("--export", action="append", default=[],
                    help="Claude.ai data export: its folder (e.g. ~/Downloads with the unzipped "
                         "parts or the export zips), one .zip, or a single export JSON file")
    ap.add_argument("--allow-multiple-accounts", action="store_true",
                    help="combine exports from more than one Claude account")
    ap.add_argument("--out", help="stats file to write (default: ~/claude-wrapped/claude-wrapped-stats.json)")
    ap.add_argument("--demo", action="store_true", help="write sample data instead")
    a = ap.parse_args()
    out = a.out or default_out("claude-wrapped-stats.json")

    if a.demo:
        res = demo(a.year)
    else:
        acc = Acc(a.year)
        acc.allow_multiple_accounts = a.allow_multiple_accounts
        dirs = a.claude_dir or [d for d in {os.path.expanduser("~/.claude"),
                                             os.environ.get("CLAUDE_CONFIG_DIR", "")} if d]
        n_files = sum(acc.read_claude_code(os.path.expanduser(d)) for d in dirs if os.path.isdir(os.path.expanduser(d)))
        n_conv = sum(acc.read_export(p) for p in a.export)
        n_cloud = sum(1 for s in acc.sessions if s.startswith("cloud:"))
        n_design = sum(1 for s in acc.sessions if s.startswith("design:"))
        print(f"Scanned {n_files} Claude Code transcript files, {n_conv} Claude.ai conversations, "
              f"{n_cloud} Claude Code cloud sessions, {n_design} Claude Design chats, "
              f"{sum(acc.artifacts.values())} artifacts and {len(acc.time_days)} days of tracked time.")
        if acc.malformed:
            print(f"Note: skipped {acc.malformed} malformed record(s).", file=sys.stderr)
        res = acc.result()
        if not res:
            print(f"No usage found for {a.year}. Try --year, or add a Claude.ai export with --export.",
                  file=sys.stderr)
            sys.exit(2)
        if res["days_active"] < 30 and "Claude.ai" not in res["sources"]:
            print("Note: Claude Code keeps transcripts for 30 days by default (cleanupPeriodDays). "
                  "For a full year, add your Claude.ai export with --export.", file=sys.stderr)

    try:
        privacy_check(res)
    except PrivacyError as e:
        print(f"Stopped: {e}. Nothing was written.", file=sys.stderr)
        sys.exit(1)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    print(f"Wrote {out}: {res['prompts']} prompts over {res['days_active']} days "
          f"-> archetype '{res['archetype']['name']}'. Privacy gate passed.")


if __name__ == "__main__":
    main()
