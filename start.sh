#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
MODE="dev"

if [[ "${1:-}" == "--prod" ]]; then
  MODE="prod"
fi

echo "==> TubeTutor 启动检查（模式: $MODE）"

for cmd in uv pnpm ffmpeg; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "错误：未找到 $cmd，请先安装后重试（详见 README.md）。" >&2
    exit 1
  fi
done

if [[ ! -f "$ROOT_DIR/.env" ]]; then
  cp "$ROOT_DIR/.env.example" "$ROOT_DIR/.env"
  echo "==> 已从 .env.example 自动生成 .env，请确认其中的 LLM_PROVIDER / 模型配置。"
fi

# 读取后端绑定地址与端口（默认强制绑定 127.0.0.1，避免本机代理拦截 localhost）
BACKEND_HOST="127.0.0.1"
BACKEND_PORT="8000"
if grep -qE '^BACKEND_HOST=' "$ROOT_DIR/.env"; then
  BACKEND_HOST="$(grep -E '^BACKEND_HOST=' "$ROOT_DIR/.env" | tail -n1 | cut -d= -f2- | tr -d ' "\r')"
fi
if grep -qE '^BACKEND_PORT=' "$ROOT_DIR/.env"; then
  BACKEND_PORT="$(grep -E '^BACKEND_PORT=' "$ROOT_DIR/.env" | tail -n1 | cut -d= -f2- | tr -d ' "\r')"
fi
BACKEND_HOST="${BACKEND_HOST:-127.0.0.1}"
BACKEND_PORT="${BACKEND_PORT:-8000}"

echo "==> 同步后端依赖 (uv sync)..."
(cd "$BACKEND_DIR" && uv sync --quiet)

if [[ ! -d "$FRONTEND_DIR/node_modules" ]]; then
  echo "==> 安装前端依赖 (pnpm install)..."
  (cd "$FRONTEND_DIR" && pnpm install)
fi

if [[ "$MODE" == "prod" ]]; then
  echo "==> 构建前端生产包 (pnpm run build)..."
  (cd "$FRONTEND_DIR" && pnpm run build)
  echo "==> 启动单端口服务：http://${BACKEND_HOST}:${BACKEND_PORT}"
  cd "$BACKEND_DIR"
  exec uv run uvicorn app.main:app --host "$BACKEND_HOST" --port "$BACKEND_PORT"
fi

PIDS=()
cleanup() {
  echo ""
  echo "==> 正在关闭 TubeTutor 进程..."
  for pid in "${PIDS[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

echo "==> 启动后端 FastAPI：http://${BACKEND_HOST}:${BACKEND_PORT}"
(cd "$BACKEND_DIR" && uv run uvicorn app.main:app --reload --host "$BACKEND_HOST" --port "$BACKEND_PORT") &
PIDS+=($!)

echo "==> 启动前端 Vite：http://127.0.0.1:5173"
(cd "$FRONTEND_DIR" && pnpm run dev) &
PIDS+=($!)

echo ""
echo "=========================================================="
echo "  TubeTutor 已启动！"
echo "  前端页面：http://127.0.0.1:5173"
echo "  后端接口：http://${BACKEND_HOST}:${BACKEND_PORT}/api/health"
echo "  提示：如本机配置了 HTTP 代理，请务必使用 127.0.0.1 访问"
echo "  按 Ctrl+C 一键退出"
echo "=========================================================="
wait
