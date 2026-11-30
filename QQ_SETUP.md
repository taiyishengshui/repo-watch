# QQ 群通知配置（QQ 官方机器人）

本仓库的 Release 通知支持 **微信（Server 酱）+ QQ（官方机器人）双渠道**。微信渠道沿用原配置；本文档说明 QQ 渠道——它走 **QQ 开放平台官方机器人 API**，从 GitHub Actions 云端直接调用，无需自己常驻机器人进程。

> 前提：你已在 QQ 开放平台创建机器人、完成实名认证、把机器人拉进目标群并开通「允许机器人主动消息」。这些你已完成，下面只需把 3 个凭证配到 GitHub Secrets。

## 需要的信息（都在 QQ 开放平台机器人后台）

| 名称 | 在哪找 | 用途 |
|------|--------|------|
| `AppID` | 机器人管理后台 → 开发管理 | 机器人唯一标识 |
| `AppSecret` | 机器人管理后台 → 开发管理 | 应用密钥（忘了需重新生成） |
| `group_openid` | 见下方「如何拿 group_openid」 | 目标群的唯一标识（**不是 QQ 群号**） |

### 如何拿 group_openid（一键获取，推荐）

`group_openid` 是机器人视角下群的唯一 ID，**和 QQ 群号不同，开放平台后台通常不直接显示**。本项目自带一个一键工具，不用装任何东西、不用公网 IP：

1. 先把 `QQ_BOT_APPID` 和 `QQ_BOT_APPSECRET` 两个 Secret 配好（见下方配置步骤；这两个你本来就有）
2. **Actions → Get QQ Group OpenID → Run workflow** → 点绿色运行按钮
3. 等约 10 秒，机器人上线后，**在目标群里 @机器人 随便发一条消息**（如 `@机器人 测试`）
4. 回到这次运行日志，会看到：
   ```
   [GOT] group_openid = xxxxxxxxxxxxxxxxxxxx
   ```
   运行的 Summary 页面也会列出这个值，可直接复制
5. 把值填进 Secret `QQ_BOT_GROUP_OPENID`

> 原理：用官方 `botpy` 库建立 WebSocket 主动连接（无需公网 IP），收到群 @消息后从事件里读出 `group_openid`，打印并自动结束，工作流不会一直挂。机器人需在群里、且已开通群聊能力。

拿到后长期有效，配一次即可。其它获取途径（供参考）：机器人加群时的 `GROUP_ADD_ROBOT` 事件里的 `d.group_openid`，或自建事件接收服务从群消息事件里取。

## 配置 GitHub Secrets

仓库 **Settings → Secrets and variables → Actions → New repository secret**，添加 3 条：

| Name | Value | 说明 |
|------|-------|------|
| `QQ_BOT_APPID` | 机器人的 AppID | 必填 |
| `QQ_BOT_APPSECRET` | 机器人的 AppSecret | 必填 |
| `QQ_BOT_GROUP_OPENID` | 目标群的 group_openid | 必填，通知发到这个群 |

> 三个都配齐，QQ 渠道才启用；缺任意一个则跳过 QQ、不影响微信。凭证只存 Secrets，不写入代码或日志。微信的 `SERVERCHAN_KEY` 保持不变，两个渠道都配就双发。

## 验证（可只测 QQ，不浪费微信次数）

微信（Server 酱）免费版推送次数有限，调试 QQ 时不必每次都双发。自检支持**按渠道分别测试**：

**Actions → Watch GitHub Releases → Run workflow**，勾选 `test_mode`，并在 `channel` 下拉里选：

| channel | 效果 | 用途 |
|---------|------|------|
| `qq` | **只发 QQ 群**，微信一条不发 | 调试 QQ → 推荐，省微信次数 |
| `wechat` | 只发微信 | 调试微信 |
| `all` | 两个都发 | 最终确认双渠道（默认） |

调 QQ 时选 `channel=qq`，日志首行会显示 `[test] self-check mode enabled, channel=qq`，全程不碰微信。

结果判定：
- QQ 群收到「repo-watch 自检」→ QQ 渠道通
- 日志 `[qq] {"id":...,"timestamp":...}` 且有 `id` 字段 → QQ 发送成功
- `[error] qq push failed: ...err_code...` → 按下面排查

## 故障排查

| 现象 / err_code | 原因 | 处理 |
|---|---|---|
| 日志无 `[qq]` 行 | 三个 Secret 没配齐 | 确认 `QQ_BOT_APPID`/`APPSECRET`/`GROUP_OPENID` 都已建且名字正确 |
| `getAppAccessToken failed` | AppID/AppSecret 错误 | 核对后台开发管理里的凭证，AppSecret 忘了要重新生成 |
| `40034101` / `40054003` 机器人非群成员 | 机器人没在群里 | 把机器人拉进目标群 |
| `40034105` 无权限 | 群未允许主动消息 | 群主在群设置里开启「允许机器人主动推送消息」 |
| `40034100` 超频控 | 主动消息太多 | 本项目每天最多几条，正常不会；检查是否别处也在用同一机器人刷屏 |
| `304036` 无 markdown 模板权限 | — | 本实现用纯文本 msg_type=0，不会触发此错；若出现请检查是否被改动 |
| 消息收到但格式是纯文本 | 正常 | 为保证稳定用纯文本，无加粗/链接样式；完整更新日志在展示面板看 |

## 相关文档

- 主文档：[README.md](README.md)
- Cloudflare 定时触发器：[trigger/README.md](trigger/README.md)
- QQ 机器人官方文档：https://bot.q.qq.com/wiki/develop/api-v2/
