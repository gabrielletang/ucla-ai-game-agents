#!/bin/bash
# 双击参加正式比赛。比赛期间保持本进程运行。
set -euo pipefail
cd "$(dirname "$0")"

finish() {
  local result=$?
  trap - EXIT
  echo "比赛进程已停止（退出码 $result）。若比赛仍在进行，请根据上方提示修复并重启。"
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
run_log="logs/tournament-$(date +%Y%m%d-%H%M%S).txt"
echo "先确认平台 Tournaments 页面已选择 Register my agent，并停止已有测试赛进程。"
echo "实际对局会调用已配置的 LLM API。日志保存在 $run_log；按 Ctrl+C 停止。"
echo "比赛结束前请保持窗口打开，并确保电脑不会睡眠。"
if command -v caffeinate >/dev/null 2>&1; then
  caffeinate -dimsu .venv/bin/python -u -m agent --tournament 2>&1 | tee "$run_log"
else
  .venv/bin/python -u -m agent --tournament 2>&1 | tee "$run_log"
fi
