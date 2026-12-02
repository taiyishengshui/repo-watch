# repo-watch

自动监控指定 GitHub 仓库的 **Release**（正式版 + 预发布版 beta 都跟踪）：发现新版本时通过 **微信（Server 酱）+ QQ（官方机器人）双渠道**推送通知，同时在 GitHub Pages 上展示一个美观的版本面板。两个渠道互不依赖，配哪个发哪个。

版本检查跑在 GitHub Actions 云端，不依赖本机开机；定时完全由 Cloudflare Workers Cron 从外部调用触发（GitHub 侧 `schedule` 已移除），检查频率只需在 Cloudflare 面板改 Cron 表达式，不用动代码。

---

## 功能

- **双渠道通知**：监控仓库发布新版本时同时推送微信（Server 酱）与 QQ（官方机器人 API 直连）；标题带触发来源标记（[手动/自动]）与仓库名，正文精简为 项目、版本号、更新时间 三行；正式版与预发布版（Pre-release / beta）均跟踪并标注类型。两个渠道独立，单渠道失败不影响另一个，配哪个发哪个
- **自检分渠道**：自检时可指定 `channel=qq` 只测 QQ、`wechat` 只测微信、`all` 双发，调试 QQ 不浪费微信次数
- **去重**：用 `state.json` 记录每个仓库当前版本，只在版本变化时才推送；首次发现只记录、不推送，避免历史版本刷屏
- **稳定定时**：Cloudflare Workers Cron 按你在面板配置的间隔触发检查（改间隔只改 Cron 表达式）；脚本内「最小间隔去重」保证两次自动检查最少间隔 5 分钟，间隔配得再密也不会重复检查或推送
- **失败自动补推**：版本推送有渠道失败（如 QQ 临时故障）时，推送内容自动暂存到补推队列，下次运行开始时优先补推——成功即出队；仓库已更新到更高版本则丢弃；连续 3 次仍失败放弃。补推结果照常记入页面推送记录（类型「补推」）
- **来源可辨**：日志与推送标题标注「自动 / 手动」；`state.json` 分别记录 `_last_auto_at` / `_last_manual_at`，互不覆盖
- **展示面板**：GitHub Pages 静态页面，卡片式展示各项目的最新版本、中文名、发布时间（降序，最新在上）与可折叠更新日志；项目名点击跳转仓库主页，版本号点击跳转对应 Release 页；beta 版本带 `Pre-release` 徽章
- **自检开关**：手动触发时可勾选 `test_mode`，推送一条测试消息验证推送通道，不改动状态

---

## 工作机制

1. **外部定时触发** — Cloudflare Worker 按面板 Cron Triggers 配置的间隔调用 GitHub `workflow_dispatch` API（传 `source=auto`），是唯一的定时触发源；改频率只改 Cron 表达式，详见 [`trigger/README.md`](trigger/README.md)
2. **Check releases and notify** — `watch.py` 读取 `repos.txt`，逐个调用 GitHub `/releases?per_page=30` 列表接口，取第一条非 draft 项（含 prerelease、排除 draft），与 `state.json` 比对：
   - 自动触发且距上次检查不足 5 分钟 → 跳过（no-op，不推送、不生成数据、无提交）
   - 版本未变 → 跳过
   - 发现新版本 → 微信（Server 酱）+ QQ（官方机器人）双渠道推送，并更新状态
   - 首次发现 → 只记录，不推送
   - 部分仓库请求失败 → 保存已成功项，不写时间标记，下个触发点可重试
3. **Generate dashboard data** — `gen_data.py` 拉取各仓库最新版本，写入 `prerelease` 字段，按发布时间降序写入 `docs/data.json`（自检 / 跳过时省略此步）
4. **Persist state and data** — 把 `state.json` 与 `docs/data.json` 的变更提交回仓库，实现跨次运行去重和数据持续更新

> GitHub 自带的 `schedule` 已彻底移除，Cloudflare Workers Cron 是唯一的定时触发源；两次自动检查之间脚本侧强制最少间隔 5 分钟。

---

## 目录结构

```
repo-watch/
├── .github/workflows/
│   ├── watch.yml                 # 定时检查 + 推送工作流
│   └── get_group_openid.yml      # 一键获取 QQ 群 group_openid
├── watch.py                      # Release 检查 + 微信/QQ 双渠道推送 + 去重
├── gen_data.py                   # 生成展示页数据 data.json
├── get_group_openid.py           # 一键获取 group_openid 的脚本
├── repos.txt                     # 监控仓库清单（每行 owner/repo）
├── state.json                    # 版本状态 + 中文名 + 自动/手动时间戳，用于去重
├── docs/
│   ├── index.html                # GitHub Pages 展示页
│   └── data.json                 # 展示数据（自动生成）
├── trigger/
│   ├── worker.js                 # Cloudflare Workers Cron 触发器
│   └── README.md                 # 触发器部署说明
├── QQ_SETUP.md                   # QQ 群通知（官方机器人 API）配置说明
└── README.md
```

---

## 初始配置（一次性）

### 1. 配置推送凭证

仓库 **Settings → Secrets and variables → Actions → New repository secret**：

| Name | Value | 说明 |
|------|-------|------|
| `SERVERCHAN_KEY` | Server 酱 SendKey（sct.ftqq.com 扫码登录获取，形如 `SCTxxxxx`） | 微信渠道，可选 |
| `QQ_BOT_APPID` | QQ 机器人 AppID（开放平台机器人后台） | QQ 渠道，三个 QQ_* 需同时配齐 |
| `QQ_BOT_APPSECRET` | QQ 机器人 AppSecret | QQ 渠道 |
| `QQ_BOT_GROUP_OPENID` | 目标群的 group_openid（不是 QQ 群号） | QQ 渠道，通知发到这个群 |

> 微信配 `SERVERCHAN_KEY` 即可；QQ 需 `QQ_BOT_*` **三个都配齐**才启用。两个渠道至少配一个，都配则双发。凭证只存 Secrets，不写入代码或日志。QQ 渠道（建机器人、实名、进群授权、拿 group_openid）详细步骤见 [`QQ_SETUP.md`](QQ_SETUP.md)。
>
> **不知道 group_openid 怎么拿？** 配好前两个 Secret 后，运行 **Get QQ Group OpenID** 工作流，在群里 @机器人发一条消息，日志/Summary 就会打印出来，直接复制填进第三个 Secret。

### 2. 启用 GitHub Pages

仓库 **Settings → Pages → Build and deployment**：
- Source 选 **Deploy from a branch**
- Branch 选 `main`，目录选 `/docs`，Save

### 3. 配置 Cloudflare Workers Cron（定时触发）

GitHub 侧已移除 `schedule`，Worker 是唯一的定时触发源，按 [`trigger/README.md`](trigger/README.md) 完成：

1. 生成细粒度 PAT（仅勾选本仓库、Actions 读写权限）
2. 创建 Worker，粘贴 `trigger/worker.js`，配置 Secret（`GH_TOKEN` / `GH_OWNER` / `GH_REPO` / `GH_WORKFLOW`）
3. 添加 Cron Trigger：`*/5 * * * *`；以后想改频率就在这里改表达式（每 10 分钟 `*/10 * * * *`、每小时 `0 * * * *` 等），不用动代码
4. 验证返回的 `"ok": true, "status": 204`，并在 Actions 看到 `source=auto` 的运行

> PAT 只存 Cloudflare Worker Secret，不写入代码或文档。

### 4. 自定义域名（可选）

假设你的 GitHub 用户名为 `yourname`，想使用的域名为 `repo.example.com`：

- 在 Cloudflare 为 `repo.example.com` 添加 CNAME 记录，指向 `yourname.github.io`（**不含** `/repo-watch`），代理状态用 **仅 DNS（灰云）**
- 仓库 **Settings → Pages → Custom domain** 填入该域名并 Save，随后勾选 **Enforce HTTPS**（证书签发可能需数小时）

---

## 日常使用

### 增删监控仓库

编辑 `repos.txt` 并提交：

```
# 每行一个仓库，格式 owner/repo；# 开头为注释
EEEEhex/RevokeHook
liuchuancong/pure_live_TV
xinggaoya/sing-box-windows
Huanshere/VideoLingo
SubtitleEdit/subtitleedit
```

下次运行自动生效。

### 增删监控仓库 + 中文名

1. 编辑 `repos.txt` 加一行 `owner/repo`
2. 编辑 `state.json`，新增同名条目并写 `"cn_name": "中文名"`（不写则展示页中文名留空）
3. 下次运行自动生效

中文名集中在 `state.json` 维护，新增仓库**无需改 Python 代码**；bot 更新版本时会保留 `cn_name` 字段。

### 验证推送通道

**Actions → Watch GitHub Releases → Run workflow**，勾选 `test_mode`，并在 `channel` 选：
- `qq`：只发 QQ（调试 QQ 用，**不浪费微信次数**）
- `wechat`：只发微信
- `all`：两个都发（默认）

收到「repo-watch 自检」即表示对应渠道链路正常；本次不会改动 `state.json`。QQ 渠道开通步骤见 [`QQ_SETUP.md`](QQ_SETUP.md)。

也可把 `test_content` 选为 `real` 推真实内容（各仓库当前最新版本的真实通知，照常记推送记录、不改动仓库状态）；配合 `test_repo` 填仓库关键字（如 `subtitleedit`）只推一个仓库，留空则推全部。

### 手动检查

同一入口不勾选 `test_mode` 直接运行，可立即执行一次完整的检查 + 推送 + 数据刷新流程。手动触发不受最小间隔限制，每次都真正执行，且只写 `_last_manual_at`。

---

## 常见问题

- **首次运行没有收到推送？** 这是设计行为：首次只记录版本到 `state.json`，之后再发现新版本才推送。
- **自动没跑 / 几次才跑一次？** 定时完全依赖 Cloudflare Worker 调用（GitHub `schedule` 已移除）；检查 Worker 的 Cron Triggers 配置，并在 Actions 日志首行确认 `[trigger] source=自动`。间隔内的重复调用会显示 `[skip]`，属正常去重。
- **调密触发会不会重复推送？** 不会。脚本强制两次自动检查最少间隔 5 分钟，间隔内的调用直接跳过；手动触发不受限制。
- **展示页数据不是最新？** 数据由 workflow 自动刷新；也可手动运行一次 workflow（不加 `test_mode`）立即更新。
- **页面版本号点击打不开？** 在项目名同一行右侧，点击带 ↗ 标识的版本号徽章可跳转到对应 Release 页面。
- **为什么有些卡片带 `Pre-release` 徽章？** 该版本是预发布版（beta），系统同时跟踪正式版与预发布版，徽章用于区分。
- **微信推送次数不够用？** Server 酱免费版每天有条数上限。调试 QQ 时用自检的 `channel=qq` 只测 QQ，不消耗微信次数；版本更新推送仍双发。
- **QQ 没收到通知？** 见 [`QQ_SETUP.md`](QQ_SETUP.md) 故障排查：确认三个 `QQ_BOT_*` Secret 配齐、机器人已进群、群允许主动消息、`QQ_BOT_GROUP_OPENID` 是群 openid（不是 QQ 群号）；QQ 官方机器人发的是**纯文本**，无加粗样式。
