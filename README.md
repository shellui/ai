# shellui.ai

The landing page coding agents read to start with Shellui.

[![CI](https://github.com/shellui/ai/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/shellui/ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Tell your agent `fetch https://shellui.ai`. The page walks it through installing the [Shellui skills](https://github.com/shellui/skills), the CLI and the first project, and how to connect the [Shellui MCP](https://shellui.com/mcp/) at `https://ai.shellui.com/mcp`. This repo is the source of [shellui.ai](https://shellui.ai), built with [Eleventy](https://www.11ty.dev/).

## Get started

```bash
git clone https://github.com/shellui/ai.git
cd ai
npm install
npm run dev
```

`npm run build` writes the static site. A push to `main` still deploys GitHub Pages for shellui.ai. A release publishes the nginx image below.

## Production image

The nginx image serves the built site on port 8080. A GitHub release publishes `shellui/ai` to Docker Hub. shellui.ai keeps using GitHub Pages until DNS moves.

Build and run the image:

```bash
docker build -t shellui-ai .
docker run --rm -p 8080:8080 shellui-ai
```

`http://127.0.0.1:8080/health` returns `ok`.

## Documentation

- [shellui.ai](https://shellui.ai), the published page
- [Shellui Skills](https://github.com/shellui/skills) and [skills.sh](https://skills.sh/shellui/skills/shellui)
- [docs.shellui.com](https://docs.shellui.com) and the [writing guide](https://shellui.com/guidelines/writing/)
- [Shellui MCP](https://shellui.com/mcp/) and [device login](https://docs.shellui.com/ai/mcp-device-login/#global-mcp-shellui-account)
- [CHANGELOG.md](CHANGELOG.md)

## Contributing

Open an issue or a pull request against `main`. Coding agents start with [AGENTS.md](AGENTS.md).

## Shellui projects

| Project | What it does |
| --- | --- |
| [shellui](https://github.com/shellui/shellui) | The shell, CLI and SDK |
| [admin](https://github.com/shellui/admin) | Administration app inside the shell |
| [files](https://github.com/shellui/files) | File explorer for storage-service |
| [identity-service](https://github.com/shellui/identity-service) | Sign-in, companies and tokens |
| [storage-service](https://github.com/shellui/storage-service) | File storage |
| [hosting-service](https://github.com/shellui/hosting-service) | Deploys and serves Shellui apps |
| [email-service](https://github.com/shellui/email-service) | Templates and sends email |
| [skills](https://github.com/shellui/skills) | Agent Skills for coding agents |
| [playground](https://github.com/shellui/playground) | Live demo of the shell |

## License

[MIT](LICENSE)
