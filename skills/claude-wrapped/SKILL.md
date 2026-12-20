---
name: claude-wrapped
description: Make a Spotify-Wrapped-style "year in review" of the user's Claude usage as a mobile story page with a shareable summary image, built only from privacy-safe counts. Use when the user asks for their Claude Wrapped, Claude year in review, yearly recap or usage stats, or wants to show off how they use Claude (for example on LinkedIn).
---

# Claude Wrapped

Turns a year of Claude usage into a full-screen, tap-through story (like Spotify Wrapped) and a 1080×1350 share card. Everything is computed locally by `scripts/collect_stats.py`. Its output holds only counts and labels from fixed allowlists, and a privacy gate refuses to write anything else.

## Privacy rules (follow them strictly)

- **Never open, read, grep, `cat` or summarise** the transcript files under `~/.claude/projects/` or a Claude.ai export yourself. Only the script reads them. You read only the stats JSON it writes.
- Never put prompt text, file paths, folder or project names, branch names, conversation titles, connector names, custom skill names or email addresses into the page, the caption or your reply.
- Don't edit the stats JSON to add text. `render.py` re-runs the privacy gate and will refuse it.
- Before you publish anything, show the user the key numbers and let them confirm.
- These rules are instructions to you, Claude. They are not a technical lock: what is technically guaranteed is only that the scripts' output holds counts and allowlisted labels. Say so honestly if the user asks.

## Workflow

`SKILL_DIR` is the folder that contains this file.

1. **Pick the year.** Default to the current year. In January, ask whether they mean last year.

2. **Find the data.**
   - *Claude Code* transcripts in `~/.claude/projects` (and `$CLAUDE_CONFIG_DIR`) are found automatically. Claude Code deletes transcripts after 30 days by default (`cleanupPeriodDays`), so this alone often covers only about a month.
   - *Claude.ai chats* need the user's data export: claude.ai → Settings → Privacy → **Export data**. The export covers the whole account on every device: web, desktop and mobile chats, Claude Code sessions run in the cloud, Claude Design chats, artifacts (counted by kind, never named), and Reflect's tracked time. Newer exports arrive as a `manifest-….json` listing several download links (`conversations-000.zip`, `claude_code_cloud-000.zip`, `reflections-000.zip`, …), and each link only works while signed in to claude.ai. The wrapped needs `conversations`, `claude_code_cloud`, `reflections`, `design_chats` and `artifact_data`; the others (memories, projects, account data) are not needed. Ask the user to open those links in their own signed-in browser. Don't ask for cookies or tokens. Then pass the folder they landed in, usually `~/Downloads`. Zipped or unzipped both work, and duplicates are read once.
   - *In Claude.ai itself*, ask the user to upload the export **zip files unopened**, not the JSON files inside them, and pass the uploaded paths to `--export`. Never open or unzip them yourself.
   - If the script says it found exports from several accounts, ask the user which export is theirs. Use `--allow-multiple-accounts` only if they say all of them are theirs.
   - *Claude Code and Cowork sessions that ran locally* (in a terminal, or the desktop app's Code and Cowork tabs) are not in the export. It lives in `~/.claude` on each machine. Mention this if the user worked on several computers.
   - If they have no export yet, go ahead with what exists and tell them a full year needs the export.

3. **Collect.**
   ```bash
   python3 "$SKILL_DIR/scripts/collect_stats.py" --year 2026 [--export ~/Downloads]
   ```
   It writes `~/claude-wrapped/claude-wrapped-stats.json` (the folder is created if needed). Add more `--export` flags for several exports. `--demo` writes sample data.

4. **Review with the user.** Read `~/claude-wrapped/claude-wrapped-stats.json`. Report in 4–6 lines: active days, longest streak, prompts, sessions, words by Claude, power features unlocked, and the archetype. Before rendering, tell them plainly that **anyone who sees the page sees which days they were active, how busy each day was (the heatmap), their busiest date and their peak hour**. The share image shows none of that, only totals and the archetype. Ask whether to go ahead.

5. **Render.**
   ```bash
   python3 "$SKILL_DIR/scripts/render.py" [--repo-url https://github.com/<owner>/claude-wrapped]
   ```
   It reads the stats file above and writes `~/claude-wrapped/claude-wrapped-2026.html`. Use the repo URL of wherever this skill was installed from, if you know it. Otherwise leave the default. The URL must be a plain `https://` address.

6. **Deliver.**
   - If you have a tool that publishes HTML artifacts or pages, publish the HTML file. It is fully self-contained (fonts embedded) and makes no network requests. Then give the user the link.
   - Otherwise open the file in the browser (`open` on macOS, `xdg-open` on Linux) and tell the user where it is.
   - Mention the final slide. **Save share image** gives a PNG sized for LinkedIn and Instagram (in sandboxed viewers, long-press or right-click the image). **Copy post text** copies a ready-made caption. If they don't want to share dates, suggest posting the PNG instead of the page.
   - Remind them to **delete the export files from Downloads** (the zips and any unzipped folders) once they're happy, since those hold their full chat history.

7. **Offer a caption.** If they want a post, write one from the stats only: numbers, archetype and feature count. Keep the privacy line ("counts only, no prompts or project names").

## What the story shows

Intro → days active plus a calendar heatmap → sessions plus a month chart → words written by Claude (as novels) → usage clock with peak hour → top genres (broad topic themes) → most-used tools → code shipped (lines, files, commits, tests, languages) → delegation (subagents, connectors, skills, plans) → go-to model → busiest day → power features unlocked → personality archetype → share card.

A slide is skipped when its data is empty, for example a chat-only user gets no code slide.

Archetypes: Orchestrator, Architect, Shipper, Researcher, Wordsmith, Analyst, Night Owl, Marathoner, Explorer. Scoring rules are in `archetype()` in `collect_stats.py`.

## Files

- `scripts/collect_stats.py`: reader, aggregator, archetype scoring, privacy gate (standard library only, Python 3.8+)
- `scripts/render.py`: puts the stats into `assets/template.html`
- `assets/template.html`: the mobile story (vanilla JS, no build step)
