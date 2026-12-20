# Claude Wrapped

**Your year with Claude, as a Spotify-Wrapped-style story.** A Claude skill that turns your own usage into a tap-through mobile story and a share card for LinkedIn. It is built on one rule: **it only ever counts.**

> **[▶ Try the live demo](https://mythora-studio.github.io/claude-wrapped/examples/demo.html)** with sample data. It's made for phones; on a computer, narrow the browser window.

## What you get

Up to fourteen full-screen slides (any without data are skipped) with bold colour fields, count-up numbers and one picture each:

| Slide | What it shows |
|---|---|
| Showing up | Days active, longest streak, a calendar heatmap |
| Sessions | Conversations and sessions, prompts, hours with Claude (tracked time from Reflect, when the export has it), a month-by-month chart |
| Words | How much Claude wrote for you, as a shelf of novels |
| Your clock | 24-hour radial chart, peak hour, night owl or early bird |
| Top genres | Broad themes (coding, writing, research, data…) |
| Toolbox | Your most-used moves: terminal, edits, web search, connectors… |
| Shipped | Lines written, files touched, commits, test runs, languages |
| Delegation | Subagents, connectors, skills, approved plans |
| Go-to model | Your model mix |
| Busiest day | Your biggest day and your longest focused session |
| Power features | How many of 12 advanced features you used |
| Personality | Your archetype: Orchestrator, Architect, Shipper, Researcher, Wordsmith, Analyst, Night Owl, Marathoner or Explorer |
| Share card | A 1080×1350 PNG plus a ready-to-paste post caption |

Slides with no data are skipped.

## Privacy by design

Wrapped-style posts only work if people feel safe posting them. So:

- **Everything runs on your machine.** The scripts import only Python's standard library and none of its networking modules, and the page makes no network requests: fonts are embedded, and the only web address in it is the "Make yours" link to this repo. CI checks both on every change.
- **Counts only.** The output file holds numbers plus labels from fixed allowlists, for example "Python" or "Web search".
- **A privacy gate.** Before anything is written, every key and every string in the output is checked. Keys must be in a fixed schema, or, in label fields such as tools or topics, in that field's allowlist. String values must be in the combined label allowlist or match the strict date or model-name pattern. Anything unexpected aborts the run. `render.py` re-checks, so a hand-edited file can't slip through.
- **The page embeds only what it shows.** `render.py` drops every field the slides don't use, and turns the calendar into heatmap levels 1–4 and the clock into 0–100 bars.
- **Never in the output:** prompt text, file paths, folder or project names, git branches, conversation titles, connector names, custom skill or command names, email addresses.
- **Topics are classified locally.** Prompts are matched against broad keyword themes in memory. Only the theme counts are kept.
- **Claude is told not to read your transcripts.** That is an instruction in the skill, not a technical lock. What is technically guaranteed is that the scripts' output holds only counts and allowlisted labels.

### What a shared page shows

The story is made to be shared, so know what's on it. Anyone who opens your page can see:

- **exactly which days you were active** and roughly how busy each one was (the calendar heatmap, four levels);
- **your peak hour** and how your activity spreads over the day;
- **the date of your busiest day**, and its prompt count;
- **totals**: prompts, sessions, words, lines, tools, topics, models, features and so on.

The **share image** (the PNG from the last slide) shows only your archetype and totals: days active, prompts, words, lines or sessions, subagents or streak, power features. No dates, no hours. **If you don't want to share dates, post the PNG instead of the page.**

Review [`collect_stats.py`](skills/claude-wrapped/scripts/collect_stats.py). It is one readable file, standard library only.

## Install

**Claude Code (plugin):**

```bash
/plugin marketplace add Mythora-Studio/claude-wrapped
/plugin install claude-wrapped@claude-wrapped
```

**Claude Code (plain skill):**

```bash
git clone https://github.com/Mythora-Studio/claude-wrapped
cp -r claude-wrapped/skills/claude-wrapped ~/.claude/skills/
```

**Claude.ai / Claude desktop:** zip the `skills/claude-wrapped` folder and upload it under Settings → Capabilities → Skills.

## Use

Ask Claude:

> Make my Claude Wrapped for 2026

Claude runs the collector, shows you the headline numbers to approve, renders the story and publishes or opens it.

### Get your whole year

- **Claude Code** keeps transcripts for **30 days** by default. To keep next year's full history, add `"cleanupPeriodDays": 400` to `~/.claude/settings.json`.
- **Claude.ai chats:** go to Settings → Privacy → **Export data**. The export covers your whole account across devices: chats from web, desktop and mobile, Claude Code sessions in the cloud, Claude Design chats, your artifacts, and the time Reflect tracked. You get a `manifest-….json` with several download links. Open `conversations`, `claude_code_cloud`, `reflections`, `design_chats` and `artifact_data` in the browser where you're signed in to claude.ai. Then point Claude at your Downloads folder, or run the collector yourself:

```bash
python3 skills/claude-wrapped/scripts/collect_stats.py --year 2026 --export ~/Downloads
```

```bash
python3 skills/claude-wrapped/scripts/render.py
```

Both write to `~/claude-wrapped/` (created if needed). If the export holds several accounts, the collector stops and asks you to point it at one export; `--allow-multiple-accounts` reads them all.

- **In Claude.ai**, upload the export **zip files unopened**, not the JSON files inside them.
- **When you're done, delete the export files from Downloads** (the zips and any unzipped folders). They hold your full chat history.

Claude Code sessions that ran **locally on another computer** aren't in the export. Copy that machine's `~/.claude/projects` folder to, say, `~/other-mac/projects`, then add `--claude-dir ~/.claude --claude-dir ~/other-mac`. It also keeps only 30 days by default.

Want to see it without your data? Pass `--demo` to the collector.

## How it was designed

The structure follows what makes the best yearly recaps spread:

- **Story format, one fact per screen.** Spotify Wrapped's tap-through cards with progress bars, and Lovable's yearly recap for builders.
- **A personality reveal near the end.** Spotify's listening personalities showed that a defensible, flattering label is what people share. Each archetype here comes from a transparent scoring rule, and its "evidence" pills show why you got it.
- **A share card sized for the feed** (4:5), separate from the story.
- **No fake percentiles.** Without everyone's data, "top 1%" claims would be made up. Comparisons are to your own year only.

## Pinning a version

To install a version you've reviewed instead of whatever is newest, add the marketplace at a release tag:

```bash
/plugin marketplace add Mythora-Studio/claude-wrapped#v1.0.1
```

Or pin it to an exact commit, using the full 40-character commit SHA:

```bash
/plugin marketplace add Mythora-Studio/claude-wrapped#<commit-sha>
```

A commit pin is stricter than a tag: a tag can be moved to a different commit later, a commit SHA can't.

Each [release](https://github.com/Mythora-Studio/claude-wrapped/releases) lists the SHA-256 of `collect_stats.py` and `render.py`, so you can check the files you run (`shasum -a 256 <file>`).

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The tests use only made-up data in `tests/fixtures/` and run on Python 3.8 and 3.12 in CI. Security issues: see [SECURITY.md](SECURITY.md).

## Repository layout

```
.claude-plugin/          plugin and marketplace manifests
skills/claude-wrapped/
  SKILL.md               instructions Claude follows
  scripts/collect_stats.py
  scripts/render.py
  assets/template.html   the mobile story (vanilla JS, no build)
  assets/fonts/          the embedded fonts and their licence (SIL OFL 1.1)
tests/                   unittest suite with synthetic fixtures
examples/demo.html       rendered with sample data
```

## License

MIT. The embedded fonts (Sofia Sans Condensed, Instrument Sans) are under the SIL Open Font License 1.1. Unofficial community project, not affiliated with or endorsed by Anthropic. "Claude" is a trademark of Anthropic.
