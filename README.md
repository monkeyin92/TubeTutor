<div align="center">

<img src="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/logo.svg" width="84" height="84" alt="TubeTutor Logo" />

# TubeTutor

### **Don't summarize videos. Study them.**

*Turn any YouTube lecture or entire playlist into a lossless, interactive Chinese textbook — with Feynman-style teaching, zero-loss audits, interactive diagrams, and hands-on coding labs. Local-first. Zero API key required.*

<p>
  <a href="https://github.com/monkeyin92/TubeTutor/stargazers"><img src="https://img.shields.io/github/stars/monkeyin92/TubeTutor?style=flat-square&color=1448a8" alt="GitHub Stars" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-0f766e?style=flat-square" alt="License: MIT" /></a>
  <img src="https://img.shields.io/badge/Python-3.12+-1448a8?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+" />
  <img src="https://img.shields.io/badge/React-18-0f766e?style=flat-square&logo=react&logoColor=white" alt="React 18" />
  <img src="https://img.shields.io/badge/Tests-38%20passed-16a34a?style=flat-square" alt="Tests: 38 passed" />
</p>

<p>
  <strong>English</strong> · <a href="README_ZH.md">简体中文</a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="#-quick-start">Quick Start</a> ·
  <a href="#-why-tubetutor">Why TubeTutor</a> ·
  <a href="#-highlights">Highlights</a> ·
  <a href="#-supported-models--local-auto-discovery">Model Hub</a> ·
  <a href="#-roadmap">Roadmap</a>
</p>

<img src="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/demo-preview.gif" alt="TubeTutor Demo — Paste a video or playlist link, study an interactive monograph" width="100%" />

<sub>▶ Watch the full 1080p promo video (58s, local Qwen3-TTS voiceover &amp; music): <a href="promo/tubetutor-promo.mp4"><code>promo/tubetutor-promo.mp4</code></a> · <a href="docs/assets/promo-poster.png">Poster preview</a></sub>

</div>

---

## Why TubeTutor?

Most "AI video summarizers" compress a 90-minute lecture into 10 forgettable bullet points — stripping away proofs, edge cases, diagrams, and everything that actually teaches you. TubeTutor is built for **deep technical mastery**, not skimming.

| Dimension | Watching Raw Video | AI Video Summarizers | **TubeTutor** |
| :--- | :--- | :--- | :--- |
| **Single Video & Playlists** | Manual switching | Usually single video only | One smart paste box auto-detects videos, playlists & mixed URLs with batch queueing |
| **Knowledge Fidelity** | Complete, but linear & hard to search | Aggressive compression; drops crucial nuance | **Pass 1 Feynman lecture + Pass 2 zero-loss audit** appends missed premises & edge cases without shrinking |
| **Visual Intuition** | Pause & scrub slides | Wall of plain text | Declarative `tt-figure` interactive animations, mandatory concept illustrations & KaTeX math |
| **Active Coding Practice** | None | Generic quiz at best | **3-mode coding lab** (`fill_core`, `bug_hunt`, `arch_critique`) with isolated unit tests |
| **Study Continuity** | Remember timestamps yourself | Weak / nonexistent | Auto-saved reading bookmarks & **1-click *Continue Reading*** straight to the exact section & scroll offset |
| **Models, Cost & Privacy** | Free (platform-locked) | Cloud subscription, data leaves machine | Auto-discovers local **Codex / AGY Nano Banana / Claude CLI / MLX Qwen3-TTS / Ollama / LM Studio** — zero API key — or any OpenAI-compatible API |
| **Knowledge Reuse** | Trapped in video | Copy-paste raw text | 1-click **Obsidian / Typora-ready Markdown ZIP** export with embedded images |

---

## Highlights

- **One Smart Paste Box** — Drop a single video, a full `playlist?list=` URL, or a mixed `watch?v=...&list=...` link. Preview episodes, pick what to import, filter already-added lectures, and resume failed runs from the exact checkpoint.
- **Feynman Pedagogy + Pass 2 Zero-Loss Audit** — Hybrid chapter chunking keeps natural topic boundaries (5–8 min segments). Pass 1 teaches intuitively in Chinese with bilingual terminology, KaTeX math, and code blocks; Pass 2 diffs against the original transcript and surgically appends missed premises, numbers, and caveats instead of rewriting.
- **Interactive Diagrams & Mandatory Concept Illustrations** — Renders XSS-safe declarative `tt-figure` widgets (step-by-step animations, comparison tables, flows, formula breakdowns, matrices) and auto-generates clean conceptual illustrations. If no image backend is configured, the pipeline pauses cleanly and guides you to enable one — never silently dropping visuals.
- **3-Mode Hands-On Coding Lab** — Stop copy-pasting boilerplate. Practice only the 20–50 lines that matter via **Fill-in-the-Core** (`fill_core` with ready-made unit tests), **Bug Hunt** (`bug_hunt` with subtle injected production bugs), and **Architecture Critique** (`arch_critique` probing concurrency & trade-offs).
- **Zero-API-Key Local Discovery & Health Monitor** — Automatically detects installed CLI agents, local MLX Qwen3-TTS/STT, Ollama, and LM Studio, and mixes freely with any OpenAI-compatible cloud API. The live top-bar health pill highlights missing core dependencies (`ffmpeg`, `yt-dlp`) with OS-specific copyable install commands.
- **Reading Ergonomics & Portable Knowledge** — Auto-saves your last-read view, module, and scroll position across home & playlist cards. Includes a streaming **AI Tutor** with highlight-to-ask, local **Qwen3-TTS** audiobook playback, `⌘K` quick jump, dual-source floating video player (YouTube ⇄ local `raw.mp4`), and **Obsidian / Typora Markdown ZIP** export.

---

## Interface Preview

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/home-dark.png" />
  <img src="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/home-light.png" alt="TubeTutor Home — Adapts automatically to GitHub Light and Dark mode" width="100%" />
</picture>

<div align="center"><sub>Home Library — automatically switches between Light &amp; Dark preview with your GitHub theme.</sub></div>

<br />

| Three-Pane Interactive Workbench &amp; AI Tutor | Three-Mode Coding Practice Lab |
| :---: | :---: |
| <img src="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/workbench-lecture.png" alt="TubeTutor Interactive Lecture Workbench" width="100%" /> | <img src="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/workbench-practice.png" alt="TubeTutor Coding Practice Lab" width="100%" /> |

| Visual Model Hub &amp; Local Auto-Discovery | 1080p Promo Video (Qwen3-TTS Voiceover) |
| :---: | :---: |
| <img src="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/settings-models.png" alt="TubeTutor Settings and Model Discovery Hub" width="100%" /> | <a href="promo/tubetutor-promo.mp4"><img src="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/promo-poster.png" alt="TubeTutor 1080p Promo Poster" width="100%" /></a> |

---

## Quick Start

Start locally in under 30 seconds — **no `.env` editing required**:

```bash
git clone https://github.com/monkeyin92/TubeTutor.git && cd TubeTutor
chmod +x start.sh && ./start.sh
# Or build & serve on a single production port:
./start.sh --prod
```

1. Open **`http://127.0.0.1:5173`** (or **`http://127.0.0.1:8000`** with `--prod`).
   > Use `127.0.0.1` instead of `localhost` if your machine runs a local HTTP proxy (e.g., `127.0.0.1:7890`).
2. Click **Models & Settings** in the top bar to auto-connect local CLIs/models or add any OpenAI-compatible API — changes hot-reload immediately.
3. Paste any YouTube video or playlist URL and hit **Start**.

<details>
<summary><strong>Prerequisites &amp; Manual <code>.env</code> Setup</strong></summary>

| Dependency | Role | macOS | Linux (Ubuntu/Debian) | Windows |
| :--- | :--- | :--- | :--- | :--- |
| **FFmpeg** | Required (frame extraction &amp; audio) | `brew install ffmpeg` | `sudo apt install -y ffmpeg` | `winget install Gyan.FFmpeg` |
| **uv** | Required (Python environment) | `curl -LsSf https://astral.sh/uv/install.sh \| sh` | Same as macOS | `powershell -c "irm https://astral.sh/uv/install.ps1 \| iex"` |
| **Node.js 20+ &amp; pnpm** | Required (frontend) | `brew install node && npm i -g pnpm` | NodeSource + `npm i -g pnpm` | `winget install OpenJS.NodeJS.LTS` |
| **Codex / AGY / Claude CLI** | Optional (zero-API-key local agents) | Official CLI + login | Same as macOS | Same as macOS |
| **mlx-audio (Qwen3-TTS)** | Optional (Apple Silicon voiceover) | `uv pip install mlx-audio` | — | — |

If you prefer environment variables over the web Settings UI:

```bash
cp .env.example .env
# Edit LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, YTDLP_PROXY, YTDLP_COOKIES_FROM_BROWSER, etc.
```

</details>

---

## Supported Models & Local Auto-Discovery

Mix and match providers **per capability slot** from the web Settings UI — every change hot-reloads without restarting:

| Capability Slot | Local (Zero API Key) | Third-Party API (OpenAI-Compatible) |
| :--- | :--- | :--- |
| **Lecture LLM** *(multimodal)* | Codex CLI · Antigravity CLI · Claude Code CLI · Ollama · LM Studio | OpenAI · Gemini · OpenRouter · DashScope · vLLM · any `/v1` endpoint |
| **Audit &amp; Summary LLM** | Codex CLI · Antigravity CLI · Claude Code CLI · Ollama · LM Studio | Any OpenAI-compatible chat model |
| **AI Tutor** *(streaming Q&amp;A)* | Codex CLI · Antigravity CLI · Claude Code CLI · Ollama · LM Studio | Any OpenAI-compatible chat model |
| **Concept Illustrations** | Codex CLI native image gen · Antigravity Nano Banana | DALL-E · GPT-Image · Flux · Seedream · any `/images/generations` endpoint |
| **Voiceover TTS** | Local MLX **Qwen3-TTS** *(Apple Silicon)* | OpenAI-compatible `/audio/speech` providers |
| **No-Subtitle STT** | Local MLX Whisper / `mlx-audio` STT | OpenAI Whisper / compatible `/audio/transcriptions` providers |

---

## Architecture & Developer Reference

<details>
<summary><strong>System Architecture &amp; Tech Stack</strong></summary>

```mermaid
flowchart LR
    U["Video / Playlist URL"] --> E["Extractor\nyt-dlp + FFmpeg + phash"]
    E --> C["Hybrid Chunker\n5–8 min chapter boundaries"]
    C --> G1["Pass 1 · Feynman Lecture\ntt-figure + concept illustrations"]
    G1 --> G2["Pass 2 · Zero-Loss Audit\nsurgical supplement pass"]
    G2 --> G3["Pass 3 · Global Overview\nknowledge map + glossary"]
    G3 --> DB[("SQLite WAL\ncheckpoints & persistence")]
    DB --> UI["React 18 Workbench\nAI Tutor · Quiz · Practice Lab · TTS"]
```

- **Backend**: Python 3.12+ (`uv`), FastAPI, SQLite (WAL mode), `yt-dlp`, FFmpeg, `imagehash`, OpenAI Python SDK.
- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS, `react-markdown`, `remark-math`, `rehype-katex`, `rehype-highlight`, `mermaid` (`strict` + `DOMPurify`).

</details>

<details>
<summary><strong>Project Structure</strong></summary>

```text
TubeTutor/
├── .env.example                 # Optional environment variable template
├── start.sh                     # One-click dev & --prod launcher
├── LICENSE                      # MIT License
├── docs/assets/                 # Brand logo, demo GIF & UI screenshots
├── promo/tubetutor-promo.mp4    # 1080p promo video with Qwen3-TTS voiceover
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py              # FastAPI entry, CORS & SPA hosting
│   │   ├── config.py            # .env config & CLI path resolution
│   │   ├── settings_store.py    # Runtime UI settings, masking & local discovery
│   │   ├── db.py                # SQLite WAL layer & idempotent migrations
│   │   ├── schemas.py           # Pydantic API & pipeline models
│   │   ├── routers/             # health / settings / courses / playlists / study
│   │   └── pipeline/            # extractor / chunker / llm / generator / image_gen / tts / practice / exporter / runner
│   └── tests/                   # Backend test suite (38 pytest cases)
└── frontend/
    ├── vite.config.ts           # Bound to 127.0.0.1 with /api proxy
    └── src/
        ├── pages/               # HomePage / PlaylistDetailPage / CoursePage / SettingsPage
        ├── components/          # AppTopNav / GitHubLink / HealthBadge / LecturePane / InteractiveFigure / PracticeLabTab / ...
        ├── utils/               # format / readingHistory
        ├── api/client.ts        # REST + SSE progress & streaming AI tutor
        └── types/course.ts
```

</details>

<details>
<summary><strong>Running Tests &amp; Production Build</strong></summary>

```bash
# Backend unit & integration tests (38 pytest cases)
cd backend && uv run pytest -v

# Frontend typecheck & production build
cd frontend && pnpm run build
```

</details>

<details>
<summary><strong>Troubleshooting &amp; FAQ</strong></summary>

- **Top-bar environment badge is red**: Click it to see which required dependency is missing (usually `ffmpeg` or `yt-dlp`), run the copyable OS-specific install command, then click **Check Environment** at the bottom of the popover.
- **Course paused at "Image model required"**: TubeTutor enforces visual clarity rather than silently dropping diagrams. Open **Models & Settings → Concept Illustrations**, bind Codex CLI, Antigravity Nano Banana, or a third-party image API, then click **Resume**.
- **YouTube bot check / HTTP 403**: Open **Models & Settings → Network & Extraction** to configure a proxy URL or browser cookies (e.g., `chrome`).
- **Server restarted or a single episode failed**: Pipelines are checkpointed in SQLite — completed downloads, frames, and modules are reused automatically when you click **Resume from Checkpoint**.

</details>

---

## Roadmap

- **Now**
  - [x] Unified single paste box for single videos &amp; full playlists with episode picker
  - [x] Pass 1 Feynman lecture + Pass 2 zero-loss audit + `tt-figure` animations + mandatory illustrations
  - [x] 3-mode hands-on coding practice lab (`fill_core` / `bug_hunt` / `arch_critique`)
  - [x] Zero-API-key local CLI discovery, Qwen3-TTS playback &amp; reading bookmark resume
- **Next**
  - [ ] Bilibili &amp; local `.mp4` / audio file import
  - [ ] One-click `docker-compose.yml` deployment
- **Later**
  - [ ] Anki / spaced-repetition flashcard export from key concepts &amp; quizzes
  - [ ] Multilingual textbook output mode (English, Japanese &amp; bilingual study editions)

---

## Contributing

Issues, feature proposals, and pull requests are welcome! Before opening a PR, please run `cd backend && uv run pytest -v` and `cd frontend && pnpm run build`.

---

## Star History

<a href="https://star-history.com/#monkeyin92/TubeTutor&amp;Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=monkeyin92/TubeTutor&amp;type=Date&amp;theme=dark" />
    <img src="https://api.star-history.com/svg?repos=monkeyin92/TubeTutor&amp;type=Date" alt="Star History Chart" width="100%" />
  </picture>
</a>

---

## License

Released under the [MIT License](LICENSE).
