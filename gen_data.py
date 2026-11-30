#!/usr/bin/env python3
"""Generate docs/data.json from repos.txt using authenticated GitHub API."""

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone

REPOS_FILE = "repos.txt"
STATE_FILE = "state.json"
OUT_FILE = os.path.join("docs", "data.json")


def load_cn_names():
    """从 state.json 读取仓库全名 -> 中文展示名称的映射。

    中文名由用户在 state.json 的每个仓库条目里以 cn_name 字段维护；
    新增仓库只需在 repos.txt 加行、在 state.json 加 cn_name，无需改代码。
    watch.py 更新版本时会保留已有 cn_name 字段。
    """
    if not os.path.exists(STATE_FILE):
        return {}
    with open(STATE_FILE, encoding="utf-8") as fh:
        state = json.load(fh)
    return {
        repo: info.get("cn_name", "")
        for repo, info in state.items()
        if isinstance(info, dict) and info.get("cn_name")
    }


def load_push_log():
    """从 state.json 读取推送记录（watch.py 写入的 _push_log）。"""
    if not os.path.exists(STATE_FILE):
        return []
    with open(STATE_FILE, encoding="utf-8") as fh:
        state = json.load(fh)
    log = state.get("_push_log", [])
    return log if isinstance(log, list) else []


def load_run_log():
    """从 state.json 读取任务运行日志（watch.py 写入的 _run_log）。"""
    if not os.path.exists(STATE_FILE):
        return []
    with open(STATE_FILE, encoding="utf-8") as fh:
        state = json.load(fh)
    log = state.get("_run_log", [])
    return log if isinstance(log, list) else []


def github_get(url):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "repo-watch/2.0",
    }
    token = os.environ.get("GITHUB_TOKEN", "")
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def load_repos():
    with open(REPOS_FILE, encoding="utf-8") as fh:
        return [
            line.strip()
            for line in fh
            if line.strip() and not line.strip().startswith("#")
        ]


def fetch_release(repo, cn_names=None):
    cn_names = cn_names or {}
    """取最新已发布 release：正式版与 pre-release 均纳入，仅排除 draft。

    /releases/latest 会自动跳过 prerelease，故改用 /releases 列表，
    按 GitHub 默认排序（created_at 降序）取第一条非 draft 项。
    """
    url = "https://api.github.com/repos/%s/releases?per_page=30" % repo
    repo_url = "https://github.com/%s" % repo
    try:
        releases = github_get(url)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"name": repo, "cn_name": cn_names.get(repo, ""), "tag": None,
                    "published_at": None, "prerelease": False,
                    "url": "https://github.com/%s/releases" % repo,
                    "repo_url": repo_url, "body": None}
        raise
    rel = None
    for candidate in releases:
        if not candidate.get("draft"):
            rel = candidate
            break
    if rel is None:
        return {"name": repo, "cn_name": cn_names.get(repo, ""), "tag": None,
                "published_at": None, "prerelease": False,
                "url": "https://github.com/%s/releases" % repo,
                "repo_url": repo_url, "body": None}
    return {
        "name": repo,
        "cn_name": cn_names.get(repo, ""),
        "tag": rel.get("tag_name"),
        "published_at": rel.get("published_at"),
        "prerelease": bool(rel.get("prerelease")),
        "url": rel.get("html_url"),
        "repo_url": repo_url,
        "body": rel.get("body"),
    }


def main():
    cn_names = load_cn_names()
    items = []
    for repo in load_repos():
        try:
            items.append(fetch_release(repo, cn_names))
            print("[ok] %s" % repo)
        except Exception as exc:
            print("[error] %s: %s" % (repo, exc))
    # 按发布时间降序排列，最新更新的排在最上面
    items.sort(key=lambda x: x.get("published_at") or "", reverse=True)
    os.makedirs(os.path.dirname(OUT_FILE), exist_ok=True)
    updated_at = datetime.now(timezone.utc).isoformat()
    push_log = load_push_log()
    run_log = load_run_log()
    with open(OUT_FILE, "w", encoding="utf-8") as fh:
        json.dump({"updated_at": updated_at, "items": items,
                   "push_log": push_log, "run_log": run_log}, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print("[data] wrote %s with %d items, %d push records, %d runs" % (
        OUT_FILE, len(items), len(push_log), len(run_log)))


if __name__ == "__main__":
    main()
