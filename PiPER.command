#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    echo '请先按 README.MD 的 macOS 安装步骤创建 .venv。'
    exit 1
fi
exec .venv/bin/python piper_ui.py
