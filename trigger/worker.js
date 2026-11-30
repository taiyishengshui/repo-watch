/**
 * Cloudflare Worker: 定时触发 repo-watch 的 GitHub Actions workflow。
 *
 * 作用：GitHub 侧不再配置 schedule，本 Worker 是唯一的定时触发源，
 *       按 Cron Triggers 配置的间隔调用 workflow_dispatch API。
 *       间隔想改（每 5/10/30 分钟、每小时……）只需在 Cloudflare 面板
 *       Settings → Triggers → Cron Triggers 里改表达式，不用动代码；
 *       watch.py 侧有下限保护：两次自动检查最少间隔 5 分钟，配得再密也会被跳过。
 *
 * 部署方式（网页控制台，无需命令行）：
 *   1. Cloudflare Dashboard → Workers & Pages → Create → Create Worker
 *   2. 粘贴本文件内容到编辑器，Deploy
 *   3. Settings → Variables → 添加 Secret：
 *        GH_TOKEN   = 你的 GitHub Personal Access Token（见下方权限说明）
 *        GH_OWNER   = 仓库所有者（如 yourname）
 *        GH_REPO    = 仓库名（repo-watch）
 *        GH_WORKFLOW = 工作流文件名（watch.yml）
 *   4. Triggers → Cron Triggers → Add → 填入 cron 表达式（默认建议每 5 分钟）：
 *        「星号/5 星号 星号 星号 星号」；以后改间隔就在这里改表达式
 *
 * PAT 权限：Settings → Developer settings → Personal access tokens → Fine-grained tokens
 *   仅授权 repo-watch 仓库，权限勾选 Actions: Read and write（用于触发 workflow_dispatch）。
 *
 * 手动测试：部署后浏览器访问 Worker 的 URL，返回 JSON 结果；
 *   若 code=204 表示触发成功（GitHub dispatch API 成功时返回 204 无内容）。
 */

export default {
  // Cron 定时触发入口
  async scheduled(controller, env, ctx) {
    ctx.waitUntil(triggerWorkflow(env));
  },

  // HTTP 手动触发入口（便于验证）
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname === '/favicon.ico') {
      return new Response('', { status: 204 });
    }
    const result = await triggerWorkflow(env);
    return new Response(JSON.stringify(result, null, 2), {
      status: result.ok ? 200 : 502,
      headers: { 'content-type': 'application/json; charset=utf-8' },
    });
  },
};

async function triggerWorkflow(env) {
  const token = env.GH_TOKEN;
  const owner = env.GH_OWNER;
  const repo = env.GH_REPO;
  const workflow = env.GH_WORKFLOW || 'watch.yml';

  if (!token || !owner || !repo) {
    return {
      ok: false,
      error: 'Missing required env: GH_TOKEN / GH_OWNER / GH_REPO',
      at: new Date().toISOString(),
    };
  }

  const endpoint =
    `https://api.github.com/repos/${owner}/${repo}/actions/workflows/${workflow}/dispatches`;

  try {
    const resp = await fetch(endpoint, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'repo-watch-cron/1.0',
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        ref: 'main',
        inputs: { source: 'auto' },
      }),
    });

    const text = await resp.text();
    // GitHub 成功触发返回 204 No Content
    const ok = resp.status === 204;
    const result = {
      ok,
      status: resp.status,
      at: new Date().toISOString(),
      note: ok
        ? 'workflow_dispatch triggered successfully'
        : 'GitHub API did not accept the dispatch (check GH_TOKEN permissions)',
    };
    if (!ok && text) {
      result.detail = text.slice(0, 500);
    }
    console.log(JSON.stringify(result));
    return result;
  } catch (err) {
    const result = {
      ok: false,
      error: String(err && err.message ? err.message : err),
      at: new Date().toISOString(),
    };
    console.error(JSON.stringify(result));
    return result;
  }
}
