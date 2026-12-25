# TubeTutor

**把视频转化为可精读的中文交互式课本** — *Turn videos and playlists into interactive Chinese study monographs.*

[![License: MIT](https://img.shields.io/badge/License-MIT-1448a8.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12+-0f766e.svg)](https://www.python.org/)
[![React 18](https://img.shields.io/badge/React-18-1448a8.svg)](https://react.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-0f766e.svg)](https://fastapi.tiangolo.com/)
[![SQLite WAL](https://img.shields.io/badge/SQLite-WAL-475569.svg)](https://www.sqlite.org/)

TubeTutor 是一个面向技术教程、学术讲座与系列课程的**全自动本地深度学习 Web 应用**。只需在一个粘贴框里输入单个视频或整套播放列表链接（支持英文与中文视频），即可自动完成字幕提取、关键帧筛选、章节切片、费曼式无损中文精讲、防漏审计、互动图解与三模式实战编码练手台生成。

<p align="center">
  <img src="docs/assets/home-light.png" alt="TubeTutor 首页" width="100%" />
</p>

## 宣传片预览

<p align="center">
  <a href="promo/tubetutor-promo.mp4">
    <img src="docs/assets/promo-poster.png" alt="点击观看 TubeTutor 1080p 宣传片" width="90%" />
  </a>
  <br />
  <sub>1080p 宣传片（含本地 Qwen3-TTS 旁白与背景配乐）：<a href="promo/tubetutor-promo.mp4"><code>promo/tubetutor-promo.mp4</code></a></sub>
</p>

---

## 核心特性

### 1. 单一智能粘贴框 · 单视频与播放列表自动识别
- 首页共用**一个输入框**，自动识别普通视频链接、纯播放列表链接（`playlist?list=` / `PL...` ID）与混合链接（`watch?v=...&list=...`）。
- 播放列表支持在线**预览选集**、编辑系列名、全选 / 仅选前 5 集 / 过滤已导入、关键词筛选，以及批量排队生成与「全部断点继续」。
- 支持英文、中文等多语言视频（字幕缺失时可切换本地 `mlx-audio` 或云端 Whisper STT 兜底）。

### 2. 费曼式无损中文精讲 + 逐段防漏审计 + 强制可视化图解
- **混合章节智能切片**：保留原视频 Chapters 边界；过短章节自动合并，超长章节按 5～8 分钟句子边界拆分。
- **Pass 1（费曼精讲）**：拒绝空洞摘要，将原视频知识点还原为通俗易懂的中文教材精讲，支持 KaTeX 数学公式、高亮代码块、核心概念与随堂测验。
- **Pass 2（防漏审计）**：对比原字幕逐段查漏，定向补全遗漏前提、专有名词与边界条件，绝不重写原稿防缩水。
- **互动图解与概念配图**：内置 XSS 安全的声明式 `tt-figure` 交互组件（分步动画、对比表、流程图、公式拆解、矩阵），并支持自动调用生图模型补充概念插画（生图未就绪时自动暂停并引导配置，不会默默丢图）。
- **Pass 3（全局导读）**：生成课程总览、可点击跳转的知识脉络图与双语术语词典。

### 3. 三模式主动编码实战练手台
围绕课程中最值得亲自动手的核心逻辑，提供三种拒绝「纯抄代码」的练手模式：
1. **核心填空（`fill_core`）**：脚手架、模拟数据与单元测试全部就绪，只留空核心 20～50 行，写完即跑隔离单测验证。
2. **破坏性排查 Bug（`bug_hunt`）**：在真实生产级代码中埋入隐蔽边界缺陷，亲手定位并修复。
3. **架构挑刺（`arch_critique`）**：围绕数据流、并发量与边界权衡追问设计决策。

### 4. 三栏交互式精读工作台
- **左栏（目录导航）**：学习进度条、课程总览、全局术语词典、章节分组列表与完成勾选（支持 `⌘K` 快速跳转与 `j`/`k` 切节）。
- **中栏（精讲课本）**：精装出版级排版、可调字号、暖白 / 深色双主题、代码一键复制、Mermaid 流程图缩放全屏、**本地 Qwen3-TTS 有声精讲播放器**与可折叠双语字幕区。
- **右栏（AI 私教 · 测验 · 实战练手）**：SSE 流式 **AI 私教**（支持中栏划词一键发问）、随堂测验即时批改、三模式实战编码台。
- **便携与导出**：右下角可拖拽双源悬浮小窗（YouTube 嵌入 ⇄ 本地 `raw.mp4` 精准跳转）；支持一键导出 **Obsidian / Typora 友好带图 Markdown ZIP 包**，以及随时清理原视频释放磁盘空间。

### 5. 可视化模型与环境中心（零 .env 负担）
- **自动发现本地能力**：一键检测并连接 **Codex CLI**、**Antigravity CLI（含 Nano Banana 生图）**、**Claude Code CLI**、**MLX Qwen3-TTS / STT**、**Ollama** 与 **LM Studio**。
- **自由混搭第三方 API**：填写任意 OpenAI 兼容 Base URL 与 API Key，自动拉取 `/models` 列表并按 LLM / 生图 / TTS / STT 分类选择。
- **运行环境红绿灯与安装指引**：顶栏实时区分「核心必需依赖（`ffmpeg / ffprobe`、`yt-dlp`）」与「可选本地工具」，缺失必需项时在首页亮红灯并给出分平台一键复制安装命令，底部内置「环境检测」按钮验证连通性。

---

## 界面预览

| 深色模式首页 | 三栏精读工作台（互动图解 + AI 私教） |
| :---: | :---: |
| ![深色模式首页](docs/assets/home-dark.png) | ![三栏精读工作台](docs/assets/workbench-lecture.png) |

| 三模式编码实战练手台 | 模型与设置中心 |
| :---: | :---: |
| ![实战练手台](docs/assets/workbench-practice.png) | ![模型与设置中心](docs/assets/settings-models.png) |

---

## 技术架构

```mermaid
flowchart LR
    U["粘贴视频 / 播放列表链接"] --> E["Extractor\nyt-dlp + FFmpeg + phash"]
    E --> C["Hybrid Chunker\n5-8 分钟章节切片"]
    C --> G1["Pass 1 · 费曼精讲\n图解动画 + 概念配图"]
    G1 --> G2["Pass 2 · 防漏审计\n定向补全不缩水"]
    G2 --> G3["Pass 3 · 全局导读\n知识脉络 + 术语表"]
    G3 --> DB[("SQLite WAL\n断点续传与持久化")]
    DB --> UI["React 三栏精读工作台\nAI 私教 / 测验 / 实战练手 / TTS"]
```

- **后端**：Python 3.12+（`uv` 管理依赖）、FastAPI、SQLite（WAL 模式）、`yt-dlp`、FFmpeg、`imagehash`、OpenAI Python SDK（兼容任意多模态 API 与本地 CLI）。
- **前端**：React 18、TypeScript、Vite、Tailwind CSS、`react-markdown`、`remark-math`、`rehype-katex`、`rehype-highlight`、`mermaid`（`strict` + `DOMPurify` 安全渲染）。

---

## 快速开始

### 环境要求

| 依赖 | 说明 | macOS | Linux (Ubuntu/Debian) | Windows |
| :--- | :--- | :--- | :--- | :--- |
| **FFmpeg** | 必需（抽帧 / 音频转换） | `brew install ffmpeg` | `sudo apt install -y ffmpeg` | `winget install Gyan.FFmpeg` |
| **uv** | 必需（Python 环境） | `curl -LsSf https://astral.sh/uv/install.sh \| sh` | 同左 | `powershell -c "irm https://astral.sh/uv/install.ps1 \| iex"` |
| **Node.js 20+ & pnpm** | 必需（前端构建） | `brew install node && npm i -g pnpm` | NodeSource + `npm i -g pnpm` | `winget install OpenJS.NodeJS.LTS` |
| **Codex / AGY / Claude CLI** | 可选（免 Key 本地调用） | 按各自官方 CLI 安装登录 | 同左 | 同左 |
| **mlx-audio (Qwen3-TTS)** | 可选（Apple Silicon 朗读） | `uv pip install mlx-audio` | — | — |

### 安装与启动

```bash
# 1. 克隆仓库
git clone https://github.com/monkeyin92/TubeTutor.git
cd TubeTutor

# 2. 复制配置模板（也可以启动后直接在网页「模型与设置」中可视化配置）
cp .env.example .env

# 3. 一键启动（开发模式：前端 127.0.0.1:5173 + 后端 127.0.0.1:8000）
chmod +x start.sh
./start.sh

# 或使用单端口生产模式（自动构建前端并托管在 127.0.0.1:8000）
./start.sh --prod
```

> **本地代理提示**：如果本机开启了 HTTP 系统代理（如 `127.0.0.1:7890`），请使用 **`http://127.0.0.1:5173`**（或生产模式 **`http://127.0.0.1:8000`**）访问，避免代理拦截 `localhost`。

### 配置模型

推荐启动后直接点击右上角 **「模型与设置」**：
- **本地连接**：自动扫描本机已安装的 Codex CLI、Antigravity CLI（含 Nano Banana 生图）、Claude CLI、MLX Qwen3-TTS、Ollama 与 LM Studio，点击连接即可使用。
- **第三方 API**：添加任意 OpenAI 兼容服务（OpenAI / Gemini / OpenRouter / 百炼 / vLLM 等），一键测试连接并获取模型列表。
- **按功能自由分配**：主精讲 LLM、防漏审计 LLM、AI 私教 LLM、概念配图生图、有声精讲 TTS 与无字幕 STT 可各自独立指定来源与模型，保存后实时热生效。

---

## 目录结构

```text
TubeTutor/
├── .env.example                 # 环境变量配置模板
├── start.sh                     # 一键启动脚本（支持 --prod 单端口模式）
├── LICENSE                      # MIT 开源协议
├── docs/assets/                 # README 截图与宣传片封面
├── promo/                       # 1080p 项目宣传片（tubetutor-promo.mp4）
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py              # FastAPI 入口、CORS 与 SPA 托管
│   │   ├── config.py            # .env 基础配置与 CLI 路径探测
│   │   ├── settings_store.py    # 运行时可视化设置、加密掩码与本地探测
│   │   ├── db.py                # SQLite WAL 持久化层与幂等迁移
│   │   ├── schemas.py           # Pydantic API 与流水线数据模型
│   │   ├── routers/             # health / settings / courses / playlists / study
│   │   └── pipeline/            # extractor / chunker / llm / generator / image_gen / tts / practice / exporter / runner
│   └── tests/                   # 后端单元与集成测试（24 个测试用例）
└── frontend/
    ├── vite.config.ts           # 绑定 127.0.0.1 并代理 /api
    └── src/
        ├── pages/               # HomePage / PlaylistDetailPage / CoursePage / SettingsPage
        ├── components/          # AppTopNav / HealthBadge / EnvironmentBanner / LecturePane / InteractiveFigure / PracticeLabTab / AiTutorTab / QuizTab / ...
        ├── api/client.ts        # REST + SSE 进度与流式私教
        └── types/course.ts
```

---

## 运行测试与构建

```bash
# 后端测试
cd backend && uv run pytest -v

# 前端类型检查与生产构建
cd frontend && pnpm run build
```

---

## 常见问题

- **顶栏「运行环境」亮红灯**：点击查看缺失的核心必需依赖（通常是 FFmpeg 或 yt-dlp），复制面板中的安装命令执行后，点击底部「环境检测」即可恢复绿灯。
- **生成课程时提示「待配生图」并暂停**：为了保证每篇精讲都具备直观图解，请点击提示前往「模型与设置 → 概念配图生图」绑定 Codex CLI、Antigravity Nano Banana 或第三方生图 API，随后点击「继续」。
- **YouTube 提示人机验证（Bot check）**：在「模型与设置 → 网络与抓取」中填写代理地址或选择浏览器 Cookie（如 `chrome`）。
- **服务重启或单集失败**：任务支持断点续传，已完成下载、抽帧与小节精讲均会安全复用，直接点击「断点继续」即可。

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源，欢迎提交 Issue 与 Pull Request 共建。
