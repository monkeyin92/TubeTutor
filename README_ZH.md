<div align="center">

<img src="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/logo.svg" width="84" height="84" alt="TubeTutor Logo" />

# TubeTutor

### **别再看摘要了，把视频读成课本。**

*一条链接，把单个技术视频或整套播放列表变成不缩水的中文互动精讲课本——内置费曼精讲、逐段防漏审计、互动图解动画与三模式编码练手台。本地运行，零 API Key 即可开用。*

<p>
  <a href="https://github.com/monkeyin92/TubeTutor/stargazers"><img src="https://img.shields.io/github/stars/monkeyin92/TubeTutor?style=flat-square&color=1448a8" alt="GitHub Stars" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-0f766e?style=flat-square" alt="License: MIT" /></a>
  <img src="https://img.shields.io/badge/Python-3.12+-1448a8?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+" />
  <img src="https://img.shields.io/badge/React-18-0f766e?style=flat-square&logo=react&logoColor=white" alt="React 18" />
  <img src="https://img.shields.io/badge/Tests-38%20passed-16a34a?style=flat-square" alt="Tests: 38 passed" />
</p>

<p>
  <a href="README.md">English</a> · <strong>简体中文</strong>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="#-快速开始">快速开始</a> ·
  <a href="#-为什么选择-tubetutor">为什么选它</a> ·
  <a href="#-核心亮点">核心亮点</a> ·
  <a href="#-支持的模型与本地自动发现">模型中心</a> ·
  <a href="#-路线图">路线图</a>
</p>

<img src="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/demo-preview.gif" alt="TubeTutor 演示动图 — 粘贴链接，把视频变成互动精讲课本" width="100%" />

<sub>▶ 完整 1080p 宣传片（58 秒，含本地 Qwen3-TTS 旁白与背景配乐）：<a href="promo/tubetutor-promo.mp4"><code>promo/tubetutor-promo.mp4</code></a> · <a href="docs/assets/promo-poster.png">查看封面</a></sub>

</div>

---

## 为什么选择 TubeTutor？

绝大多数「AI 视频摘要器」会把一节 90 分钟的硬核讲座压缩成 10 条看后即忘的要点——丢掉推导、前提、边界条件和所有真正让人学会的细节。TubeTutor 面向**深度学习与真正掌握**，而不是泛读划水。

| 维度 | 纯看原片 | 传统 AI 视频摘要器 | **TubeTutor** |
| :--- | :--- | :--- | :--- |
| **单视频 / 播放列表** | 手动逐集切换 | 通常只支持单视频 | **单一智能输入框**自动识别单视频、列表与混合链接，支持选集批量排队 |
| **知识完整度** | 完整但线性、难检索 | 高度压缩，细节大量丢失 | **Pass 1 费曼精讲 + Pass 2 逐段防漏审计**，只增补漏项绝不缩水 |
| **视觉直观度** | 反复拖动进度条 | 纯文字堆砌 | 声明式 `tt-figure` 互动动画、强制概念配图与 KaTeX 数学公式 |
| **主动编码练习** | 无 | 最多几道泛泛问答 | **三模式实战编码台**（核心填空 / 破坏性找 Bug / 架构挑刺）配隔离单测 |
| **学习连续性** | 自己记时间点 | 弱 / 无记忆 | 自动保存阅读书签，点击 **「继续阅读」** 直达上次小节与精确滚动位置 |
| **模型、成本与隐私** | 免费但受限平台 | 订阅制、数据上云 | 自动发现本地 **Codex / AGY Nano Banana / Claude CLI / MLX Qwen3-TTS / Ollama / LM Studio**，零 Key 亦可混搭云端 API |
| **知识沉淀复用** | 困在视频里 | 手动复制纯文本 | 一键导出 **Obsidian / Typora 友好带图 Markdown ZIP** |

---

## 核心亮点

- **单一智能粘贴框** — 直接粘贴普通视频、纯播放列表（`playlist?list=` / `PL...`）或混合链接（`watch?v=...&list=...`）。支持在线预览选集、编辑系列名、过滤已导入剧集，失败任务可一键「断点继续」。
- **费曼式无损精讲 + Pass 2 防漏审计** — 混合章节智能切片保留原视频语义边界（5～8 分钟一段）。Pass 1 用通俗中文教材风讲清原理、双语术语、公式与代码；Pass 2 对照原字幕定向补全遗漏前提、数据与边界条件，绝不重写原稿防缩水。
- **互动图解与强制概念配图** — 内置 XSS 安全的声明式 `tt-figure` 交互组件（分步动画、对比表、流程图、公式拆解、矩阵），并自动调用生图模型补充概念插画；生图未就绪时自动暂停并引导配置，不会默默丢图。
- **三模式主动编码练手台** — 拒绝无意义的逐行抄样板代码，只练最核心的 20～50 行：**核心填空（`fill_core`）**自带模拟数据与隔离单测，**破坏性找 Bug（`bug_hunt`）**亲手排查生产级隐蔽缺陷，**架构挑刺（`arch_critique`）**追问并发与设计权衡。
- **零 API Key 本地发现与环境红绿灯** — 一键探测本机 Codex CLI、Antigravity CLI（含 Nano Banana 生图）、Claude CLI、MLX Qwen3-TTS / STT、Ollama 与 LM Studio，也可自由混搭任意 OpenAI 兼容 API。顶栏实时监测核心依赖（`ffmpeg`、`yt-dlp`），缺失项亮红灯并给出分平台一键复制安装命令。
- **精读体验与本地知识沉淀** — 自动记忆首页、系列列表与单节阅读进度，返回后一键直达上次位置；内置流式 **AI 私教**（支持划词即问）、本地 **Qwen3-TTS** 有声精讲、`⌘K` 快速跳转、双源悬浮小窗（YouTube ⇄ 本地 `raw.mp4`）与 **Obsidian / Typora 带图 ZIP 导出**。

---

## 界面预览

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/home-dark.png" />
  <img src="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/home-light.png" alt="TubeTutor 首页 — 随 GitHub 亮暗主题自动切换" width="100%" />
</picture>

<div align="center"><sub>课程库首页 — 随 GitHub 亮色 / 深色主题自动切换预览。</sub></div>

<br />

| 三栏互动精读工作台 &amp; AI 私教 | 三模式编码实战练手台 |
| :---: | :---: |
| <img src="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/workbench-lecture.png" alt="TubeTutor 三栏精读工作台" width="100%" /> | <img src="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/workbench-practice.png" alt="TubeTutor 三模式实战练手台" width="100%" /> |

| 可视化模型中心与本地自动发现 | 1080p 宣传片（Qwen3-TTS 配音） |
| :---: | :---: |
| <img src="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/settings-models.png" alt="TubeTutor 模型与设置中心" width="100%" /> | <a href="promo/tubetutor-promo.mp4"><img src="https://cdn.jsdelivr.net/gh/monkeyin92/TubeTutor@main/docs/assets/promo-poster.png" alt="TubeTutor 1080p 宣传片封面" width="100%" /></a> |

---

## 快速开始

30 秒本地启动——**无需手改 `.env`**：

```bash
git clone https://github.com/monkeyin92/TubeTutor.git && cd TubeTutor
chmod +x start.sh && ./start.sh
# 或构建前端并使用单端口生产模式：
./start.sh --prod
```

1. 打开 **`http://127.0.0.1:5173`**（`--prod` 模式打开 **`http://127.0.0.1:8000`**）。
   > 若本机开启了 HTTP 系统代理（如 `127.0.0.1:7890`），请使用 `127.0.0.1` 而非 `localhost` 访问，避免代理拦截。
2. 点击右上角 **「模型与设置」**，一键自动连接本机 CLI / 模型或填入任意 OpenAI 兼容 API，保存即实时热生效。
3. 粘贴任意 YouTube 视频或播放列表链接，点击开始生成。

<details>
<summary><strong>环境依赖与手动 <code>.env</code> 配置</strong></summary>

| 依赖 | 说明 | macOS | Linux (Ubuntu/Debian) | Windows |
| :--- | :--- | :--- | :--- | :--- |
| **FFmpeg** | 必需（抽帧 / 音频转换） | `brew install ffmpeg` | `sudo apt install -y ffmpeg` | `winget install Gyan.FFmpeg` |
| **uv** | 必需（Python 环境） | `curl -LsSf https://astral.sh/uv/install.sh \| sh` | 同左 | `powershell -c "irm https://astral.sh/uv/install.ps1 \| iex"` |
| **Node.js 20+ &amp; pnpm** | 必需（前端构建） | `brew install node && npm i -g pnpm` | NodeSource + `npm i -g pnpm` | `winget install OpenJS.NodeJS.LTS` |
| **Codex / AGY / Claude CLI** | 可选（免 Key 本地调用） | 按各自官方 CLI 安装登录 | 同左 | 同左 |
| **mlx-audio (Qwen3-TTS)** | 可选（Apple Silicon 朗读） | `uv pip install mlx-audio` | — | — |

如需使用环境变量预设：

```bash
cp .env.example .env
# 编辑 LLM_API_KEY、LLM_BASE_URL、LLM_MODEL、YTDLP_PROXY、YTDLP_COOKIES_FROM_BROWSER 等
```

</details>

---

## 支持的模型与本地自动发现

所有能力槽位均可在网页 **「模型与设置」** 中独立配置与混搭，保存后无需重启立即热生效：

| 能力槽位 | 本地运行（零 API Key） | 第三方 API（OpenAI 兼容） |
| :--- | :--- | :--- |
| **主精讲 LLM**（多模态） | Codex CLI · Antigravity CLI · Claude Code CLI · Ollama · LM Studio | OpenAI · Gemini · OpenRouter · 百炼 · vLLM · 任意 `/v1` 接口 |
| **防漏审计 &amp; 导读 LLM** | Codex CLI · Antigravity CLI · Claude Code CLI · Ollama · LM Studio | 任意 OpenAI 兼容对话模型 |
| **AI 私教**（流式答疑） | Codex CLI · Antigravity CLI · Claude Code CLI · Ollama · LM Studio | 任意 OpenAI 兼容对话模型 |
| **概念配图生图** | Codex CLI 原生生图 · Antigravity Nano Banana | DALL-E · GPT-Image · Flux · Seedream · 任意 `/images/generations` |
| **有声精讲 TTS** | 本地 MLX **Qwen3-TTS**（Apple Silicon） | 兼容 `/audio/speech` 的云端语音接口 |
| **无字幕 STT** | 本地 MLX Whisper / `mlx-audio` STT | OpenAI Whisper / 兼容 `/audio/transcriptions` 接口 |

---

## 技术架构与开发者参考

<details>
<summary><strong>系统架构与技术栈</strong></summary>

```mermaid
flowchart LR
    U["视频 / 播放列表链接"] --> E["Extractor\nyt-dlp + FFmpeg + phash"]
    E --> C["Hybrid Chunker\n5–8 分钟章节边界"]
    C --> G1["Pass 1 · 费曼精讲\ntt-figure + 概念配图"]
    G1 --> G2["Pass 2 · 防漏审计\n定向补全不缩水"]
    G2 --> G3["Pass 3 · 全局导读\n知识脉络 + 术语表"]
    G3 --> DB[("SQLite WAL\n断点续传与持久化")]
    DB --> UI["React 18 工作台\nAI 私教 · 测验 · 练手台 · TTS"]
```

- **后端**：Python 3.12+（`uv`）、FastAPI、SQLite（WAL 模式）、`yt-dlp`、FFmpeg、`imagehash`、OpenAI Python SDK。
- **前端**：React 18、TypeScript、Vite、Tailwind CSS、`react-markdown`、`remark-math`、`rehype-katex`、`rehype-highlight`、`mermaid`（`strict` + `DOMPurify` 安全渲染）。

</details>

<details>
<summary><strong>目录结构</strong></summary>

```text
TubeTutor/
├── .env.example                 # 可选环境变量配置模板
├── start.sh                     # 一键启动脚本（支持 --prod 单端口模式）
├── LICENSE                      # MIT 开源协议
├── docs/assets/                 # 品牌 Logo、演示动图与界面截图
├── promo/tubetutor-promo.mp4    # 1080p 项目宣传片（含 Qwen3-TTS 旁白）
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py              # FastAPI 入口、CORS 与 SPA 托管
│   │   ├── config.py            # .env 配置与 CLI 路径探测
│   │   ├── settings_store.py    # 运行时设置、掩码与本地探测
│   │   ├── db.py                # SQLite WAL 持久化与幂等迁移
│   │   ├── schemas.py           # Pydantic API 与流水线模型
│   │   ├── routers/             # health / settings / courses / playlists / study
│   │   └── pipeline/            # extractor / chunker / llm / generator / image_gen / tts / practice / exporter / runner
│   └── tests/                   # 后端单元与集成测试（38 个 pytest 用例）
└── frontend/
    ├── vite.config.ts           # 绑定 127.0.0.1 并代理 /api
    └── src/
        ├── pages/               # HomePage / PlaylistDetailPage / CoursePage / SettingsPage
        ├── components/          # AppTopNav / GitHubLink / HealthBadge / LecturePane / InteractiveFigure / PracticeLabTab / ...
        ├── utils/               # format / readingHistory
        ├── api/client.ts        # REST + SSE 进度与流式私教
        └── types/course.ts
```

</details>

<details>
<summary><strong>运行测试与构建</strong></summary>

```bash
# 后端单元与集成测试（38 个 pytest 用例）
cd backend && uv run pytest -v

# 前端类型检查与生产构建
cd frontend && pnpm run build
```

</details>

<details>
<summary><strong>常见问题与排障</strong></summary>

- **顶栏「运行环境」亮红灯**：点击查看缺失的核心必需依赖（通常是 `ffmpeg` 或 `yt-dlp`），复制对应系统的安装命令执行后，点击底部「环境检测」即可恢复绿灯。
- **生成课程提示「待配生图」并暂停**：为确保每节精讲都配备清晰图解，请前往 **「模型与设置 → 概念配图生图」** 绑定 Codex CLI、Antigravity Nano Banana 或第三方生图 API，随后点击「断点继续」。
- **YouTube 提示人机验证 / HTTP 403**：在 **「模型与设置 → 网络与抓取」** 中填写代理地址或选择浏览器 Cookie（如 `chrome`）。
- **服务重启或单集失败**：任务状态与进度已持久化至 SQLite，点击 **「断点继续」** 即可直接复用已下载视频、关键帧与已完成小节。

</details>

---

## 路线图

- **Now（已完成）**
  - [x] 单一智能粘贴框：自动识别单视频与播放列表，支持选集导入与批量队列
  - [x] Pass 1 费曼精讲 + Pass 2 防漏审计 + `tt-figure` 互动图解 + 强制概念配图
  - [x] 三模式实战编码练手台（`fill_core` / `bug_hunt` / `arch_critique`）
  - [x] 零 API Key 本地 CLI 自动发现、Qwen3-TTS 朗读与阅读进度断点续读
- **Next（近期计划）**
  - [ ] Bilibili 与本地 `.mp4` / 音频文件导入
  - [ ] 一键 `docker-compose.yml` 容器化部署
- **Later（远期规划）**
  - [ ] 基于核心概念与测验导出 Anki 间隔重复闪卡
  - [ ] 多语言精讲教材输出（英文、日文与双语学习版）

---

## 参与贡献

欢迎提交 Issue、功能建议与 Pull Request！提交 PR 前请确认 `cd backend && uv run pytest -v` 与 `cd frontend && pnpm run build` 均通过。

---

## Star History

<a href="https://star-history.com/#monkeyin92/TubeTutor&amp;Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=monkeyin92/TubeTutor&amp;type=Date&amp;theme=dark" />
    <img src="https://api.star-history.com/svg?repos=monkeyin92/TubeTutor&amp;type=Date" alt="Star History Chart" width="100%" />
  </picture>
</a>

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
