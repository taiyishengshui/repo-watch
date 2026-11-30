# repo-watch

自动监控指定 GitHub 仓库的**正式版 Release**：发现新版本时通过 Server 酱推送微信通知，同时在 GitHub Pages 上展示一个美观的版本面板。

整个系统跑在 GitHub Actions 云端，不依赖本机开机，也无需常驻服务。

---

## 功能

- **微信通知**：监控仓库发布新正式版时，Server 酱推送一条微信消息（含版本、发布时间、Release 链接、更新说明）
- **去重**：用 `state.json` 记录每个仓库当前版本，只在版本变化时才推送；首次发现只记录、不推送，避免历史版本刷屏
- **展示面板**：GitHub Pages 静态页面，卡片式展示各项目的最新版本、中文名、发布时间（降序，最新在上）与可折叠更新日志；版本号与项目名均可点击跳转到对应 Release
- **自检开关**：手动触发时可勾选 `test_mode`，推送一条测试消息验证推送通道，不改动状态

## 访问地址

- 自定义域名：<https://repo.anything.dpdns.org>
- GitHub Pages 默认域名：<https://taiyishengshui.github.io/repo-watch/>

> 展示数据由定时任务生成到 `docs/data.json`，页面本身不调用 GitHub API，因此不受匿名请求限流（403）影响。

---

## 工作机制

`watch.yml` 定义的定时任务（每小时 17 分，另支持手动触发）依次执行：

1. **Check releases and notify** — `watch.py` 读取 `repos.txt`，逐个调用 GitHub `/releases/latest`（自动忽略 draft 与 prerelease），与 `state.json` 比对：
   - 版本未变 → 跳过
   - 发现新版本 → Server 酱推送微信，并更新状态
   - 首次发现 → 只记录，不推送
2. **Generate dashboard data** — `gen_data.py` 拉取各仓库最新正式版，按发布时间降序写入 `docs/data.json`（自检模式跳过此步）
3. **Persist state and data** — 把 `state.json` 与 `docs/data.json` 的变更提交回仓库，实现跨次运行去重和数据持续更新

---

## 目录结构

```
repo-watch/
├── .github/workflows/watch.yml   # 定时任务定义
├── watch.py                      # Release 检查 + 微信推送
├── gen_data.py                   # 生成展示页数据 data.json
├── repos.txt                     # 监控仓库清单（每行 owner/repo）
├── state.json                    # 版本状态，用于去重
├── docs/
│   ├── index.html                # GitHub Pages 展示页
│   └── data.json                 # 展示数据（自动生成）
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

### 3. 自定义域名（可选）

- 在 Cloudflare 为 `repo.anything.dpdns.org` 添加 CNAME 记录，指向 `taiyishengshui.github.io`（**不含** `/repo-watch`），代理状态用 **仅 DNS（灰云）**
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

下次定时运行自动生效。

### 修改中文名称

编辑 `gen_data.py` 顶部的 `CN_NAMES` 字典（仓库全名 → 中文名）。新仓库若未在此登记，展示页中文名留空。

### 验证推送通道

**Actions → Watch GitHub Releases → Run workflow**，勾选 `test_mode` 再运行。微信收到「repo-watch 自检」即表示 SendKey 与推送链路正常；本次不会改动 `state.json`。

### 手动检查

同一入口不勾选 `test_mode` 直接运行，可立即执行一次完整的检查 + 推送 + 数据刷新流程。

---

## 常见问题

- **首次运行没有收到推送？** 这是设计行为：首次只记录版本到 `state.json`，之后再发现新版本才推送。
- **展示页数据不是最新？** 数据每小时自动刷新；也可手动运行一次 workflow（不加 `test_mode`）立即更新。
- **页面版本号点击打不开？** 在项目名同一行右侧，点击带 ↗ 标识的版本号徽章可跳转到对应 Release 页面。
- **Server 酱推送频率限制？** 免费版每天有条数上限，本系统只在发现新版本时推送，正常不会超限。
