#!/bin/bash
# 双击参加 Testing 测试局；运行当前 checkout，不自动更新代码。
set -euo pipefail
cd "$(dirname "$0")"

finish() {
  local result=$?
  trap - EXIT
  echo "测试赛进程已停止（退出码 $result）。"
  if [ -t 0 ]; then read -r -p "按回车关闭窗口" || true; fi
  exit "$result"
}
trap finish EXIT
trap 'exit 130' INT

if [ ! -x .venv/bin/python ]; then
  echo "缺少运行环境，请先双击 安装.command。"
  exit 1
fi
echo "先运行本地配置检查；此步骤不调用真实 API。"
if ! .venv/bin/python -m agent.preflight; then
  echo "配置检查未通过。请按提示初始化源码或双击 设置密钥.command，然后重试。"
  exit 1
fi
mkdir -p logs
run_log="logs/test-$(date +%Y%m%d-%H%M%S).txt"
echo "测试赛模式启动。到平台 Testing 页面开局，座位选 Mine (self-hosted)。"
echo "实际对局会调用已配置的 LLM API。日志保存在 $run_log；按 Ctrl+C 停止。"
.venv/bin/python -u -m agent --match 2>&1 | tee "$run_log"
