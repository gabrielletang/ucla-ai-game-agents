#!/bin/bash
# 双击安装依赖、初始化上游源码并运行离线测试；不调用付费模型或比赛 API。
set -euo pipefail
cd "$(dirname "$0")"

finish() {
  local result=$?
  trap - EXIT
  if [ "$result" -ne 0 ]; then
    echo "流程已停止（退出码 $result）。请检查上方提示；日志保存在安装结果.txt。"
  fi
  if [ -t 0 ]; then read -r -p "按回车关闭窗口" || true; fi
  exit "$result"
}
trap finish EXIT
trap 'exit 130' INT
exec > >(tee "安装结果.txt") 2>&1

echo "== 1. 检查 Python 版本（需要 3.11+）=="
python_cmd=""
for candidate in python3.13 python3.12 python3.11 python3.14 python3 /usr/local/bin/python3 /opt/homebrew/bin/python3; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    python_cmd="$candidate"
    break
  fi
done
if [ -z "$python_cmd" ]; then
  echo "未找到 Python 3.11+。请从 https://www.python.org/downloads/ 安装后再运行。"
  exit 1
fi
"$python_cmd" --version

echo "== 2. 创建环境并安装项目依赖 =="
if [ ! -d .venv ]; then "$python_cmd" -m venv .venv; fi
if [ ! -x .venv/bin/python ] || ! .venv/bin/python -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
  echo "现有 .venv 不可用或 Python 低于 3.11。请先重命名该目录，再重新运行安装。"
  exit 1
fi
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e ".[dev]"

echo "== 3. 初始化固定版本的上游源码 =="
if ! command -v git >/dev/null 2>&1; then
  echo "未找到 Git。macOS 可运行 xcode-select --install 安装命令行工具后重试。"
  exit 1
fi
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "当前目录不是 Git checkout。请先通过 Git clone 获取项目，再运行安装。"
  exit 1
fi
git submodule update --init --recursive

echo "== 4. 运行离线测试（隔离密钥，不调用真实 API）=="
.venv/bin/python -m pytest tests -q

echo "== 5. 本地配置检查（不验证在线凭据，不产生模型费用）=="
if .venv/bin/python -m agent.preflight; then
  echo "安装与本地检查完成。可以运行测试赛.command 开始测试对局。"
else
  echo "依赖安装和离线测试已完成，但配置未就绪。"
  echo "密钥缺失时请双击 设置密钥.command，或运行 .venv/bin/python -m agent.configure_keys。"
  echo "模型 Key 与平台 Official Agent Key 只保存在本地 .env；配置后重新运行本地检查。"
  exit 1
fi
