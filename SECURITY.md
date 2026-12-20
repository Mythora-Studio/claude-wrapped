# Security policy

## Reporting a vulnerability

Please report security or privacy problems **privately**, not in a public issue.

1. Open the repository's **Security** tab.
2. Click **Report a vulnerability**. This uses GitHub's private vulnerability reporting, so only the maintainers see your report.

Please include what you found, how to reproduce it (with made-up data, never real transcripts or exports), and what an attacker or a viewer of a shared page could learn or do.

You can expect a first reply within a week. Fixes are released as a new tagged version, and the release notes credit you unless you'd rather stay anonymous.

## What counts

Anything that could expose a user's private data is in scope. For example:

- text from prompts, file names, project names, paths, emails or account IDs reaching the stats file, the rendered page or the share image;
- the privacy gate letting an unexpected string through;
- the rendered page making a network request, or running script from an untrusted source;
- the scripts writing outside the folders they document.

## Supported versions

Only the latest release is supported.
