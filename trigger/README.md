# repo-watch 定时触发器（Cloudflare Workers）

## 为什么需要它

GitHub 侧**已彻底移除 `schedule` 触发**（免费层调度不可靠，实测 0 次生效），本 Worker 是**唯一的定时触发源**：按 Cron Triggers 配置的间隔调用 GitHub 的 `workflow_dispatch` API。这条路走的是「手动触发」通道，稳定可靠。

Cloudflare Workers 免费额度：每天 10 万次请求；每 5 分钟一次 = 每天 288 次，远低于限额，**完全免费**。

## 改检查频率（只改 Worker，不动代码）

想调整检查频率，进 Cloudflare Dashboard → 你的 Worker → **Settings** → **Triggers** → **Cron Triggers**，改表达式即可：

| 想要的频率 | cron 表达式 |
|---|---|
| 每 5 分钟（最密，推荐） | `*/5 * * * *` |
| 每 10 分钟 | `*/10 * * * *` |
| 每 30 分钟 | `*/30 * * * *` |
| 每小时整点 | `0 * * * *` |

> 下限保护：`watch.py` 强制两次自动检查最少间隔 **5 分钟**，Worker 间隔配得比这更密，多出来的调用会被脚本直接跳过（日志显示 `[skip]`），不会重复检查或推送。

## 部署步骤（全程网页操作，无需命令行）

### 第 1 步：创建 GitHub Personal Access Token（PAT）

1. 打开 GitHub → 头像 → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**
2. 填写：
   - Token name：`repo-watch-cron`
   - Expiration：按需（建议 1 年或自定义）
   - Repository access：选 **Only select repositories** → 勾选 `repo-watch`
   - Permissions → **Actions**：设为 **Read and write**（这是触发 `workflow_dispatch` 所需的最小权限）
3. 生成后复制 token（形如 `github_pat_xxx`），**只贴到下面的 Cloudflare Secret，不要写进任何代码或文档**

### 第 2 步：创建 Cloudflare Worker

1. 登录 [Cloudflare Dashboard](https://dash.cloudflare.com)
2. 左侧 **Workers & Pages** → **Create** → **Create Worker**
3. 起个名字（如 `repo-watch-cron`）→ **Deploy**
4. 进入该 Worker → **Edit code** → 全选删除默认内容，把本目录 `worker.js` 的全部内容粘贴进去 → **Deploy**

### 第 3 步：配置环境变量（Secret）

Worker → **Settings** → **Variables and Secrets** → **Add**，逐个添加：

| 变量名 | 值 | 说明 |
|---|---|---|
| `GH_TOKEN` | `github_pat_xxx...` | 第 1 步生成的 PAT（勾选 Secret，加密存储） |
| `GH_OWNER` | 你的 GitHub 用户名 | 仓库所有者 |
| `GH_REPO` | `repo-watch` | 仓库名 |
| `GH_WORKFLOW` | `watch.yml` | 工作流文件名 |

> `GH_TOKEN` 务必添加为 **Secret**（加密），不要作为普通文本变量。

### 第 4 步：添加 Cron 定时

Worker → **Settings** → **Triggers** → **Cron Triggers** → **Add**：

```
*/5 * * * *
```

即每 5 分钟触发一次（UTC 时间）。以后想改频率就在这里改表达式（见上方「改检查频率」一节），代码不用动。

### 第 5 步：验证

1. 部署后，浏览器访问 Worker 的 URL（如 `https://repo-watch-cron.<your-subdomain>.workers.dev`）
2. 返回 JSON 中 `"ok": true, "status": 204` 即表示成功触发
3. 到 GitHub 仓库 **Actions** 页面，应看到一条 `workflow_dispatch` 事件的新运行
4. 打开该运行的日志，`Check releases and notify` 步骤首行应显示 `[trigger] source=自动`

## 去重机制（无需担心重复推送）

Worker 按你配置的间隔触发，但 `watch.py` 内有「最小间隔去重」：两次自动检查之间**最少间隔 5 分钟**，间隔内的重复调用直接跳过。所以：

- 间隔配得再密（比如每分钟），实际也最多 5 分钟检查一次
- 不会重复推送、不会产生无效提交
- 手动在 Actions 页面点「Run workflow」不受限制，每次都真正执行

## 故障排查

| 现象 | 原因 | 处理 |
|---|---|---|
| Worker 返回 `status: 401/403` | PAT 权限不足或过期 | 确认 PAT 的 Actions 权限为 Read and write，且未过期 |
| Worker 返回 `status: 404` | 仓库名/所有者/工作流文件名错误 | 核对 `GH_OWNER` / `GH_REPO` / `GH_WORKFLOW` |
| Actions 没有新运行 | Cron 未生效或 Secret 缺失 | 检查 Cron Triggers 配置；手动访问 Worker URL 看返回 |
| 日志显示 `[trigger] source=手动` | 触发时未传 `source=auto` | 确认 workflow 已推送（含 `inputs.source` 改动） |
