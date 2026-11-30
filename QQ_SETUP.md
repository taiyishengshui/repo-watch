# QQ 群通知配置（PushPlus）

本仓库的 Release 通知现在支持 **微信（Server 酱）+ QQ（PushPlus）双渠道**。微信渠道沿用原配置；本文档说明如何开通 QQ 渠道。

QQ 渠道走 [PushPlus 推送加](https://www.pushplus.plus/) 的 QQ 机器人能力，走官方接口、无需自己跑机器人常驻，个人用户免费（实名用户 200 条/天，本项目每天最多 1 条，完全够用）。

> 免费版限制：QQ 消息**只显示标题摘要、不显示正文**。标题里已包含「触发来源 + 仓库名 + 版本号 + 正式/预发布版」，关键信息一眼可见；完整更新日志仍可在展示面板查看。

---

## 第 1 步：注册 PushPlus 拿 token

1. 打开 https://www.pushplus.plus/ ，用微信扫码登录
2. 登录后首页即可看到你的 **token**（一串字符），复制备用
3. 建议完成**实名认证**（免费用户额度 200 条/天；未实名额度更低）

## 第 2 步：绑定 QQ 机器人

1. 进入 **个人中心 → 渠道配置 → QQ机器人**
2. 用 QQ 扫描页面上的二维码，**把机器人加为好友**即完成绑定
   - 如果扫码后没自动绑定（比如已是好友），复制页面上的**绑定码**，私聊发给机器人
3. 绑定成功后，不填 option 时消息会默认发到**你自己**（单聊）

## 第 3 步：让机器人进群，拿到群配置编码（option）

要把通知发到**QQ 群**：

1. 先把刚绑定的机器人**拉进目标 QQ 群**
2. 在群设置里**允许机器人主动消息**（否则发不出去）
3. 回到 PushPlus **个人中心 → 渠道配置 → QQ机器人**，**新增一条「发到QQ群」配置**，选中你的群
4. 保存后，这条配置会生成一个**配置编码**（形如一串字符），复制备用 —— 这就是 `option`

> 同一个 QQ 群只能建一条配置。拿到编码后，通知就会发到这个群。

## 第 4 步：配置 GitHub Secrets

仓库 **Settings → Secrets and variables → Actions → New repository secret**，添加：

| Name | Value | 说明 |
|------|-------|------|
| `PUSHPLUS_TOKEN` | 第 1 步的 token | 必填，PushPlus 推送凭证 |
| `PUSHPLUS_OPTION` | 第 3 步的群配置编码 | 填了发到 QQ 群；**留空则发给自己**（单聊） |

> 如果只想发到自己的 QQ（不进群），`PUSHPLUS_OPTION` 可以不建，或建一个空值。

微信渠道的 `SERVERCHAN_KEY` 保持不变；两个渠道都配了就双发，只配一个就只发那个。

## 第 5 步：验证

**Actions → Watch GitHub Releases → Run workflow**，勾选 `test_mode` 再运行：

- 如果微信和 QQ 都收到了「repo-watch 自检」→ 双渠道都通
- 如果只收到一个 → 检查另一个渠道的 Secret 是否配置正确
- 运行日志里应看到 `[qq] {"code":200,...}` 表示 QQ 推送成功

---

## 故障排查

| 现象 | 原因 | 处理 |
|---|---|---|
| 日志 `[error] qq push failed` | token 无效 / 未实名 / option 编码错误 | 核对 `PUSHPLUS_TOKEN`、`PUSHPLUS_OPTION` |
| PushPlus 返回 `code=600` 等非零 | 参数或配置问题 | 看 PushPlus 文档的 code 含义，常见是 option 失效 |
| QQ 没收到但日志 code=200 | 机器人不是群成员 / 群未允许主动消息 | 确认机器人已进群且群允许主动消息 |
| 只收到标题没收到正文 | 免费版正常限制 | 实名用户只显示标题摘要；点展示面板看完整日志 |
| 自检没发 QQ | `PUSHPLUS_TOKEN` Secret 没建 | 确认 Secret 名称拼写正确 |

## 相关文档

- 主文档：[README.md](README.md)
- Cloudflare 定时触发器：[trigger/README.md](trigger/README.md)
