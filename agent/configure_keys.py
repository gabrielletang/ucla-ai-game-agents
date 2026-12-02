"""Interactive local credential setup. Never prints or uploads keys."""
from __future__ import annotations

from getpass import getpass
import os
from pathlib import Path

from dotenv import set_key

ROOT = Path(__file__).resolve().parent.parent


def main():
    path = ROOT / ".env"
    if not path.exists():
        path.write_text((ROOT / ".env.example").read_text(), encoding="utf-8")
    os.chmod(path, 0o600)
    print("密钥仅保存在本机 .env，不上传 GitHub。输入不会显示；留空保留现有值。")
    for name, label in (
        ("OPENAI_API_KEY", "OpenAI API Key"),
        ("ALTRUAGENT_OFFICIAL_AGENT_KEY", "比赛平台 Official Agent Key"),
    ):
        value = getpass(f"{label}: ").strip()
        if value:
            set_key(str(path), name, value, quote_mode="always")
            print(f"已保存 {name}。")
    os.chmod(path, 0o600)
    print("配置已保存。回到聊天告诉我‘填好了’，我会检查连接。")


if __name__ == "__main__":
    main()
