# repo-watch

自动监控指定 GitHub 仓库的 **Release**（正式版 + 预发布版 beta 都跟踪）：发现新版本时通过 Server 酱推送微信通知，同时在 GitHub Pages 上展示一个美观的版本面板。

版本检查跑在 GitHub Actions 云端，不依赖本机开机；定时触发由 Cloudflare Workers Cron 从外部调用，规避 GitHub 免费仓库 `schedule` 调度被丢弃的问题。

---

## 功能

- **微信通知**：监控仓库发布新版本时推送一条微信消息（含触发来源、版本类型、版本号、发布时间、Release 链接、更新说明）；正式版与预发布版（Pre-release / beta）均跟踪并标注类型
- **去重**：用 `state.json` 记录每个仓库当前版本，只在版本变化时才推送；首次发现只记录、不推送，避免历史版本刷屏
- **稳定定时**：Cloudflare Workers Cron 每 5 分钟触发一次检查；脚本内「本小时去重」保证同一 UTC 小时真正检查一次，不会重复推送或产生无效提交
- **来源可辨**：日志与推送标题标注「自动 / 手动」；`state.json` 分别记录 `_last_auto_at` / `_last_manual_at`，互不覆盖
- **展示面板**：GitHub Pages 静态页面，卡片式展示各项目的最新版本、中文名、发布时间（降序，最新在上）与可折叠更新日志；版本号与项目名均可点击跳转到对应 Release；beta 版本带 `Pre-release` 徽章
- **自检开关**：手动触发时可勾选 `test_mode`，推送一条测试消息验证推送通道，不改动状态

---

## 工作机制

1. **外部定时触发** — Cloudflare Worker 每 5 分钟调用 GitHub `workflow_dispatch` API（传 `source=auto`），稳定触发 workflow；详见 [`trigger/README.md`](trigger/README.md)
2. **Check releases and notify** — `watch.py` 读取 `repos.txt`，逐个调用 GitHub `/releases?per_page=30` 列表接口，取第一条非 draft 项（含 prerelease、排除 draft），与 `state.json` 比对：
   - 自动触发且本小时已检查 → 跳过（no-op，不推送、不生成数据、无提交）
   - 版本未变 → 跳过
   - 发现新版本 → Server 酱推送微信，并更新状态
   - 首次发现 → 只记录，不推送
   - 部分仓库请求失败 → 保存已成功项，不写本小时标记，下个 5 分钟可重试
3. **Generate dashboard data** — `gen_data.py` 拉取各仓库最新版本，写入 `prerelease` 字段，按发布时间降序写入 `docs/data.json`（自检 / 跳过时省略此步）
4. **Persist state and data** — 把 `state.json` 与 `docs/data.json` 的变更提交回仓库，实现跨次运行去重和数据持续更新

> GitHub 自带的 `schedule`（`*/5 * * * *`）保留作兜底，但因免费层调度常被丢弃，实际以 Cloudflare Workers Cron 为准。

---

## 目录结构

```
repo-watch/
├── .github/workflows/watch.yml   # 定时任务定义
├── watch.py                      # Release 检查 + 微信推送 + 去重
├── gen_data.py                   # 生成展示页数据 data.json
├── repos.txt                     # 监控仓库清单（每行 owner/repo）
├── state.json                    # 版本状态 + 自动/手动时间戳，用于去重
├── docs/
│   ├── index.html                # GitHub Pages 展示页
│   └── data.json                 # 展示数据（自动生成）
├── trigger/
│   ├── worker.js                 # Cloudflare Workers Cron 触发器
│   └── README.md                 # 触发器部署说明
└── README.md
```

---

## 初始配置（一次性）

### 1. 配置推送凭证

仓库 **Settings → Secrets and variables → Actions → New repository secret**：

| Name | Value |
|------|-------|
| `SERVERCHAN_KEY` | Server 酱 SendKey（sct.ftqq.com 扫码登录获取，形如 `SCTxxxxx`） |

> SendKey 等同推送凭证，只存 Secrets，不写入代码或日志。

### 2. 启用 GitHub Pages

仓库 **Settings → Pages → Build and deployment**：
- Source 选 **Deploy from a branch**
- Branch 选 `main`，目录选 `/docs`，Save

### 3. 配置 Cloudflare Workers Cron（定时触发）

GitHub 免费仓库的 `schedule` 不可靠，按 [`trigger/README.md`](trigger/README.md) 完成：

1. 生成细粒度 PAT（仅勾选本仓库、Actions 读写权限）
2. 创建 Worker，粘贴 `trigger/worker.js`，配置 Secret（`GH_TOKEN` / `GH_OWNER` / `GH_REPO` / `GH_WORKFLOW`）
3. 添加 Cron Trigger：`*/5 * * * *`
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

### 修改中文名称

编辑 `gen_data.py` 顶部的 `CN_NAMES` 字典（仓库全名 → 中文名）。新仓库若未在此登记，展示页中文名留空。

### 验证推送通道

**Actions → Watch GitHub Releases → Run workflow**，勾选 `test_mode` 再运行。微信收到「repo-watch 自检」即表示 SendKey 与推送链路正常；本次不会改动 `state.json`。

### 手动检查

同一入口不勾选 `test_mode` 直接运行，可立即执行一次完整的检查 + 推送 + 数据刷新流程。手动触发不受本小时去重影响，每次都真正执行，且只写 `_last_manual_at`。

---

## 常见问题

- **首次运行没有收到推送？** 这是设计行为：首次只记录版本到 `state.json`，之后再发现新版本才推送。
- **整点没自动跑 / 几次才跑一次？** GitHub 免费层 `schedule` 是尽力而为调度，常被丢弃；请以 Cloudflare Workers Cron 为准，并在 Actions 日志首行确认 `[trigger] source=自动`。
- **每 5 分钟触发会不会重复推送？** 不会。脚本按 UTC 小时去重，同一小时自动检查只真正跑一次；手动触发不受去重影响。
- **展示页数据不是最新？** 数据由 workflow 自动刷新；也可手动运行一次 workflow（不加 `test_mode`）立即更新。
- **页面版本号点击打不开？** 在项目名同一行右侧，点击带 ↗ 标识的版本号徽章可跳转到对应 Release 页面。
- **为什么有些卡片带 `Pre-release` 徽章？** 该版本是预发布版（beta），系统同时跟踪正式版与预发布版，徽章用于区分。
- **Server 酱推送频率限制？** 免费版每天有条数上限，本系统只在发现新版本时推送，正常不会超限。
