#!/bin/bash
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "请先运行安装.command"
  read -r -p "按回车关闭窗口"
  exit 1
fi
.venv/bin/python -m agent.configure_keys
read -r -p "按回车关闭窗口"
