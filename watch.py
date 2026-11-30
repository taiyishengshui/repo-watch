#!/usr/bin/env python3
"""Poll GitHub repos for new published releases and push notifications via Serverchan."""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

STATE_FILE = "state.json"
REPOS_FILE = "repos.txt"
SERVERCHAN_ENDPOINT = "https://sctapi.ftqq.com/{key}.send"


def load_repos():
    repos = []
    with open(REPOS_FILE, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if line and not line.startswith("#"):
                repos.append(line)
    return repos


def load_state():
    if not os.path.exists(STATE_FILE):
        return {}
    with open(STATE_FILE, encoding="utf-8") as fh:
        return json.load(fh)


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def current_hour():
    """UTC hour bucket, e.g. 2026-11-30T05 (hour boundary aligned with cron)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")


def trigger_label():
    """Human-readable trigger source injected from TRIGGER env.

    TRIGGER may be github.event_name (schedule/workflow_dispatch) or the
    workflow_dispatch 'source' input (auto from Cloudflare Cron).
    """
    event = os.environ.get("TRIGGER", "")
    return {
        "schedule": "自动",
        "auto": "自动",
        "workflow_dispatch": "手动",
    }.get(event, event or "未知")


def write_gh_output(name, value):
    """Emit a step output when running inside GitHub Actions."""
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("%s=%s\n" % (name, value))


def github_get(url):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "repo-watch/1.0",
    }
    token = os.environ.get("GITHUB_TOKEN", "")
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def get_latest_release(repo):
    """取最新已发布 release：正式版与 pre-release 均纳入，仅排除 draft。

    /releases/latest 会自动跳过 prerelease，故改用 /releases 列表，
    按 GitHub 默认排序（created_at 降序）取第一条非 draft 项。
    """
    url = "https://api.github.com/repos/%s/releases?per_page=30" % repo
    try:
        releases = github_get(url)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            print("[skip] %s: no releases" % repo)
            return None
        raise
    for release in releases:
        if not release.get("draft"):
            return release
    print("[skip] %s: no published release" % repo)
    return None


def push_wechat(title, desp):
    key = os.environ.get("SERVERCHAN_KEY", "")
    endpoint = SERVERCHAN_ENDPOINT.format(key=key)
    payload = urllib.parse.urlencode({"title": title, "desp": desp}).encode("utf-8")
    request = urllib.request.Request(
        endpoint, data=payload, headers={"User-Agent": "repo-watch/1.0"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read().decode("utf-8", "replace")
    print("[push] " + body)
    try:
        result = json.loads(body)
        if isinstance(result, dict) and result.get("code") not in (None, 0):
            raise RuntimeError("Serverchan returned error: " + body)
    except ValueError:
        pass


def format_release(repo, release, source):
    tag = release["tag_name"]
    name = release.get("name") or ""
    kind = "预发布版（Pre-release）" if release.get("prerelease") else "正式版"
    title = "[%s] %s 新版本 %s（%s）" % (source, repo, tag, kind)
    version = tag if not name or name == tag else "%s（%s）" % (tag, name)
    lines = [
        "**触发来源**：%s" % source,
        "**仓库**：%s" % repo,
        "**版本类型**：%s" % kind,
        "**版本**：%s" % version,
        "**发布时间**：%s" % release.get("published_at", ""),
        "**Release 链接**：[%s](%s)" % (tag, release["html_url"]),
        "",
        "**更新说明**：",
        (release.get("body") or "")[:2000] or "（无说明）",
    ]
    return title, "\n\n".join(lines)


def main():
    if not os.environ.get("SERVERCHAN_KEY"):
        print("[error] SERVERCHAN_KEY is not set")
        return 1

    source = trigger_label()
    print("[trigger] source=%s" % source)

    if os.environ.get("TEST_MODE", "").strip().lower() == "true":
        print("[test] self-check mode enabled")
        title = "[%s] repo-watch 自检" % source
        desp = (
            "**触发来源**：%s\n\n" % source +
            "**状态**：推送通道正常\n\n"
            "这是一条自检消息。收到本消息即表示 SendKey 配置正确、"
            "Server 酱推送链路可用。\n\n"
            "本次已跳过版本检查，未修改 state.json。"
        )
        push_wechat(title, desp)
        print("[test] self-check notification sent, state unchanged")
        return 0

    # 本小时去重只作用于自动触发：cron 每 5 分钟触发，同一 UTC 小时内自动检查只跑一次。
    # 手动触发不受去重影响，每次都真正检查。两个来源的时间戳分开记录，互不覆盖。
    is_auto = os.environ.get("TRIGGER", "") in ("schedule", "auto")
    hour = current_hour()
    state = load_state()
    if is_auto:
        last_auto = state.get("_last_auto_at", "")
        if last_auto[:13] == hour:
            print("[skip] auto already checked this hour (%s), last=%s" % (hour, last_auto))
            write_gh_output("skipped", "true")
            return 0

    repos = load_repos()
    if not repos:
        print("[error] no repos configured in %s" % REPOS_FILE)
        return 1

    changed = False
    failures = []

    for repo in repos:
        try:
            release = get_latest_release(repo)
            if release is None:
                continue
            tag = release["tag_name"]
            repo_state = state.get(repo, {})
            previous = repo_state.get("tag")
            snapshot = {
                "tag": tag,
                "name": release.get("name") or "",
                "url": release["html_url"],
                "published_at": release.get("published_at", ""),
            }
            # 保留用户在 state.json 维护的中文名，避免版本更新时抹掉
            if repo_state.get("cn_name"):
                snapshot["cn_name"] = repo_state["cn_name"]
            if previous is None:
                print("[init] %s: first seen %s, record only" % (repo, tag))
                state[repo] = snapshot
                changed = True
                continue
            if previous == tag:
                print("[ok] %s: no new release (%s)" % (repo, tag))
                continue
            title, desp = format_release(repo, release, source)
            push_wechat(title, desp)
            print("[notify] %s: %s -> %s" % (repo, previous, tag))
            state[repo] = snapshot
            changed = True
        except Exception as exc:
            print("[error] %s: %s" % (repo, exc))
            failures.append(repo)

    if failures:
        # 部分失败：仍保存已成功的版本，但不写本小时标记，下个 5 分钟触发可重试
        if changed:
            save_state(state)
            print("[state] saved (partial)")
        print("[error] failed repos: " + ", ".join(failures))
        return 1

    # 检查成功：按来源落独立时间戳 + 保存版本状态
    now_iso = datetime.now(timezone.utc).isoformat()
    state["_last_auto_at" if is_auto else "_last_manual_at"] = now_iso
    save_state(state)
    print("[state] saved, %s=%s" % ("_last_auto_at" if is_auto else "_last_manual_at", now_iso))
    write_gh_output("skipped", "false")
    return 0


if __name__ == "__main__":
    sys.exit(main())
