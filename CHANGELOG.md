# Change Log

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](http://keepachangelog.com/)
and this project adheres to [Semantic Versioning](http://semver.org/).

<!---
## [Unreleased] - yyyy-mm-dd

### ✨ Feature – for new features
### 🛠 Improvements – for general improvements
### 🚨 Changed – for changes in existing functionality
### ⚠️ Deprecated – for soon-to-be removed features
### 📚 Documentation – for documentation update
### 🗑 Removed – for removed features
### 🐛 Bug Fixes – for any bug fixes
### 🔒 Security – in case of vulnerabilities
### 🏗 Chore – for tidying code

See for sample https://raw.githubusercontent.com/favoloso/conventional-changelog-emoji/master/CHANGELOG.md
-->

## [0.4.4] - 2026-12-14

### 🔒 Security

- The nginx access log omits the query string and the Referer header. IPv4 addresses are logged with 0 as the last octet, and IPv6 addresses keep the first 48 bits. The path and the user agent stop at 200 characters. `/health` is not logged. Set `SHELLUI_ACCESS_LOG_SYSLOG_ADDRESS` to a `host:port` UDP target to send the log to syslog. With that address set, syslog is the only access log. The syslog tag is `ai_site`. Without that address, the same log goes to stdout.
- With `SHELLUI_ACCESS_LOG_SYSLOG_ADDRESS` set, nginx writes the error log to that same UDP syslog target. The tag is `ai_site` and the level is `warn`. That log is not written to stderr. Without the address, the error log stays on stderr at level `crit`. An error line can still include the query string and the Referer. Its client field is the address of the proxy in front of the container.

### 🗑 Removed

- This change deletes the root `CNAME` file, the GitHub Pages Actions workflow, and the Eleventy `CNAME` passthrough.

### 🚨 Changed

- shellui.ai deploys as the `shellui/ai` Docker image. Coolify runs it on the virtual private server, and Caddy serves the site.
- IndexNow pings from its own workflow on a push to `main`.

### 📚 Documentation

- The README describes the Docker image deploy to the virtual private server.

## [0.4.3] - 2026-12-05

### 🛠 Improvements

- nginx caches hashed files under `/assets/` and `/img/` for one year as `immutable`. The unhashed root favicon files use `public, max-age=86400, stale-while-revalidate=604800`. HTML, `robots.txt`, `sitemap.xml`, `llms.txt`, and other entry points keep `no-cache` and ETag so deploys show up after a revalidation. Gzip now also covers `text/xml` and `application/xml`.

## [0.4.2] - 2026-12-05

### 🐛 Bug Fixes

- Redirects from the image are relative, such as `/assets` to `/assets/`. Behind a TLS proxy they no longer point to `http` and port 8080.

## [0.4.1] - 2026-12-04

### 🐛 Bug Fixes

- The image build runs the static site build on the runner's own platform, so the multi-arch publish no longer hangs building the arm64 image under emulation. The 0.4.0 image was never published.

## [0.4.0] - 2026-12-04

### 🔒 Security

- The production image serves the site with nginx. Responses send Content-Security-Policy (`script-src 'self'` plus hashes, `frame-ancestors 'none'`), `nosniff`, `Referrer-Policy`, `Permissions-Policy`, and HSTS without preload.
- `/health` returns 200.

### ✨ Feature

- A GitHub release publishes `shellui/ai` to Docker Hub. A push to `main` still deploys GitHub Pages.

## [0.3.2] - 2026-12-04

### 🔒 Security

- Skills install pins `shellui/skills` to commit `5e3612ac292080c8ed5449f770c0b30eb46db9bb`.
- GitHub Actions are pinned to commit SHAs. CI reads repository contents. Pages publish permissions stay on the deploy job.
- CI rejects `--yes`, and the tokens `-y` and `--all`, in the agent instructions, the page sources, and the built HTML.

## [0.3.1] - 2026-11-27

### 🚨 Changed

- Install commands pin the skills installer (1.9.0) and `@shellui/cli` (0.8.6), and drop `--yes`.
- Agent instructions tell the agent to show the commands and ask before installing.

## [0.3.0] - 2026-11-26

### ✨ Feature

- Homepage, agent instructions and llms.txt present the Shellui MCP at `https://ai.shellui.com/mcp`: sign-in and consent in the browser, Ask before changes as the default access level, and approval links for destructive actions.
- Agent instructions tell agents to suggest MCP only when asked for live Shellui data, and to leave sign-in, consent and approvals to the person.

### 🚨 Changed

- shellui.ai serves `/llms.txt`. The footer links to it instead of the docs map.

## [0.2.0] - 2026-10-30

### ✨ Feature

- Sitemap, robots.txt pointing to it, and an IndexNow ping after each deploy.

### 🛠 Improvements

- Agent-first title, heading and description: AI agents in your web shell.
- New header and footer with clear links to the Shellui main site and docs.
- Refreshed page: prompt-first hero, step cards with copy buttons, link cards, CSS-only dots background, inlined CSS.
- JSON-LD describes Shellui on shellui.com, with no separate Organization.
- Includes the PR #5 changes: shellui.com linked as the main site.

## [0.1.0] - 2026-09-22

### ✨ Feature

- First shellui.ai landing: agent fetch bootstrap with hidden `data-agent-instructions`, copy prompt, and CLI/skills happy path.
