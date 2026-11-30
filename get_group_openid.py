#!/usr/bin/env python3
"""一键获取 QQ 群的 group_openid。

用法：在 GitHub Actions 里手动运行 get_group_openid 工作流，然后在目标群里
@机器人 随便发一条消息。本脚本用官方 botpy 的 WebSocket 主动连接（无需公网 IP），
收到群 @消息就从事件里读出 group_openid，打印到日志并写进 GitHub Step Output。

依赖：pip install qq-botpy（工作流里已自动安装）
凭证：QQ_BOT_APPID / QQ_BOT_APPSECRET（从 GitHub Secrets 注入）
"""

import os
import sys

import botpy
from botpy.message import GroupMessage


class OpenIdBot(botpy.Client):
    async def on_ready(self):
        bots = getattr(self, "robot", None)
        name = getattr(bots, "name", "bot") if bots else "bot"
        print("[ready] 机器人「%s」已上线。请在目标群 @机器人 发送任意一条消息。" % name, flush=True)
        print("[ready] 收到消息后本脚本会打印 group_openid 并自动结束。", flush=True)

    async def on_group_at_message_create(self, message: GroupMessage):
        group_openid = getattr(message, "group_openid", "") or ""
        print("============================================================", flush=True)
        print("[GOT] group_openid = %s" % group_openid, flush=True)
        print("[GOT] 把这个值填到 GitHub Secret: QQ_BOT_GROUP_OPENID", flush=True)
        print("============================================================", flush=True)

        # 写到 GitHub Step Output，方便从 Summary 直接复制
        output = os.environ.get("GITHUB_OUTPUT")
        if output:
            try:
                with open(output, "a", encoding="utf-8") as fh:
                    fh.write("group_openid=%s\n" % group_openid)
            except OSError as exc:
                print("[warn] write GITHUB_OUTPUT failed: %s" % exc, flush=True)

        # 顺手在群里回一条确认（失败不影响取 openid）
        try:
            await message._api.post_group_message(
                group_openid=group_openid,
                msg_type=0,
                msg_id=message.id,
                content="收到！group_openid 已获取，请到 GitHub Actions 日志/Summary 查看。",
            )
        except Exception as exc:
            print("[warn] reply failed (不影响取 openid): %s" % exc, flush=True)

        # 拿到就退出，避免工作流一直挂。os._exit 确保立即结束 WebSocket 客户端。
        sys.stdout.flush()
        os._exit(0)


def main():
    appid = os.environ.get("QQ_BOT_APPID", "").strip()
    secret = os.environ.get("QQ_BOT_APPSECRET", "").strip()
    if not appid or not secret:
        print("[error] 需要 QQ_BOT_APPID 和 QQ_BOT_APPSECRET（请先配好这两个 Secret）", flush=True)
        return 1

    # public_messages=True 监听群消息；群 @事件走 on_group_at_message_create
    intents = botpy.Intents(public_messages=True)
    client = OpenIdBot(intents=intents)
    client.run(appid=appid, secret=secret)
    return 0


if __name__ == "__main__":
    sys.exit(main())
