#!/usr/bin/env python3
"""Generate docs/data.json from repos.txt using authenticated GitHub API."""

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone

REPOS_FILE = "repos.txt"
OUT_FILE = os.path.join("docs", "data.json")

# 仓库全名 -> 中文展示名称（集中维护，新增仓库可在此补充）
CN_NAMES = {
    "EEEEhex/RevokeHook": "微信4.0防撤回",
    "liuchuancong/pure_live_TV": "纯粹直播 TV（Pure Live TV）",
    "xinggaoya/sing-box-windows": "sing-box Windows 客户端",
    "Huanshere/VideoLingo": "VideoLingo 一键视频翻译配音",
}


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


def fetch_release(repo):
    url = "https://api.github.com/repos/%s/releases/latest" % repo
    try:
        rel = github_get(url)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"name": repo, "cn_name": CN_NAMES.get(repo, ""), "tag": None,
                    "published_at": None,
                    "url": "https://github.com/%s/releases" % repo, "body": None}
        raise
    return {
        "name": repo,
        "cn_name": CN_NAMES.get(repo, ""),
        "tag": rel.get("tag_name"),
        "published_at": rel.get("published_at"),
        "url": rel.get("html_url"),
        "body": rel.get("body"),
    }


def main():
    items = []
    for repo in load_repos():
        try:
            items.append(fetch_release(repo))
            print("[ok] %s" % repo)
        except Exception as exc:
            print("[error] %s: %s" % (repo, exc))
    # 按发布时间降序排列，最新更新的排在最上面
    items.sort(key=lambda x: x.get("published_at") or "", reverse=True)
    os.makedirs(os.path.dirname(OUT_FILE), exist_ok=True)
    updated_at = datetime.now(timezone.utc).isoformat()
    with open(OUT_FILE, "w", encoding="utf-8") as fh:
        json.dump({"updated_at": updated_at, "items": items}, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print("[data] wrote %s with %d items" % (OUT_FILE, len(items)))


if __name__ == "__main__":
    main()
