#!/usr/bin/env python3
"""Poll GitHub repos for new published releases and push notifications via WeChat/QQ Bot."""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

STATE_FILE = "state.json"
REPOS_FILE = "repos.txt"
SERVERCHAN_ENDPOINT = "https://sctapi.ftqq.com/{key}.send"
QQ_TOKEN_ENDPOINT = "https://bots.qq.com/app/getAppAccessToken"
QQ_API_BASE = "https://api.bot.qq.com"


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


def seconds_since(ts):
    """距 ISO 时间字符串 ts 的秒数；空串或解析失败返回 None。"""
    if not ts:
        return None
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(ts)).total_seconds()
    except ValueError:
        return None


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


def get_qq_access_token():
    """用 AppID + AppSecret 向 QQ 官方换取 access_token。

    POST https://bots.qq.com/app/getAppAccessToken
    body: {"appId": ..., "clientSecret": ...}
    return: {"access_token": ..., "expires_in": ...}
    """
    app_id = os.environ.get("QQ_BOT_APPID", "")
    app_secret = os.environ.get("QQ_BOT_APPSECRET", "")
    payload = json.dumps({"appId": app_id, "clientSecret": app_secret}).encode("utf-8")
    request = urllib.request.Request(
        QQ_TOKEN_ENDPOINT,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "repo-watch/1.0",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read().decode("utf-8", "replace"))
    token = result.get("access_token")
    if not token:
        raise RuntimeError("QQ getAppAccessToken failed: " + json.dumps(result, ensure_ascii=False))
    return token


def push_qq(title, desp):
    """通过 QQ 官方机器人 API 把通知推送到指定群（纯文本）。

    POST https://api.bot.qq.com/v2/groups/{group_openid}/messages
    Header: Authorization: QQBot {access_token}
    body: {"msg_type": 0, "content": ...}
    用纯文本 msg_type=0 而非 markdown，规避「无 markdown 模板权限」风险。
    token 每次运行新取（GitHub Actions 每次都是冷启动，无进程内缓存收益）。
    """
    token = get_qq_access_token()
    group_openid = os.environ.get("QQ_BOT_GROUP_OPENID", "").strip()
    if not group_openid:
        raise RuntimeError("QQ_BOT_GROUP_OPENID is not set")
    endpoint = "%s/v2/groups/%s/messages" % (QQ_API_BASE, group_openid)
    # 纯文本正文：把 markdown 标记去掉，QQ 群消息纯文本展示最稳
    plain = desp.replace("**", "")
    content = title + "\n\n" + plain
    payload = json.dumps({"msg_type": 0, "content": content}).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=payload,
        headers={
            "Authorization": "QQBot " + token,
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "repo-watch/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        # QQ 官方把错误详情（err_code/message/trace_id）放在响应体里，
        # urllib 默认只抛 "HTTP Error 400"，必须读出 body 才能定位原因。
        body = exc.read().decode("utf-8", "replace")
        print("[qq] HTTP %s: %s" % (exc.code, body), flush=True)
        try:
            info = json.loads(body)
            raise RuntimeError("QQ Bot HTTP %s: err_code=%s message=%s" % (
                exc.code,
                info.get("err_code") if info.get("err_code") is not None else info.get("code"),
                info.get("message", ""),
            ))
        except ValueError:
            raise RuntimeError("QQ Bot HTTP %s: %s" % (exc.code, body))
    print("[qq] " + result)
    try:
        data = json.loads(result)
        if isinstance(data, dict):
            err = data.get("err_code")
            if err not in (None, 0):
                raise RuntimeError("QQ Bot returned error: " + result)
    except ValueError:
        pass


def notify_all(title, desp, failures, channel="all", results=None):
    """向已配置渠道推送；单渠道失败不影响其它渠道。

    channel: all=全部 / wechat=只微信 / qq=只 QQ（自检时用于分开测试，省微信次数）。
    返回成功推送的渠道数。（failures 用于让调用方决定是否记时间戳）
    results: 可选 dict，写入每个渠道的状态（success/fail/off），供推送记录使用。
    """
    qq_ready = bool(
        os.environ.get("QQ_BOT_APPID")
        and os.environ.get("QQ_BOT_APPSECRET")
        and os.environ.get("QQ_BOT_GROUP_OPENID")
    )
    sent = 0
    if results is None:
        results = {}
    # 未配置或未选中 = off；尝试后改为 success/fail
    results["wechat"] = "off"
    results["qq"] = "off"
    if channel in ("all", "wechat") and os.environ.get("SERVERCHAN_KEY"):
        try:
            push_wechat(title, desp)
            sent += 1
            results["wechat"] = "success"
        except Exception as exc:
            print("[error] wechat push failed: %s" % exc)
            failures.append("wechat")
            results["wechat"] = "fail"
    if channel in ("all", "qq") and qq_ready:
        try:
            push_qq(title, desp)
            sent += 1
            results["qq"] = "success"
        except Exception as exc:
            print("[error] qq push failed: %s" % exc)
            failures.append("qq")
            results["qq"] = "fail"
    if sent == 0 and not failures:
        print("[error] no push channel configured for channel=%s (need SERVERCHAN_KEY or QQ_BOT_*)" % channel)
        failures.append("no-channel")
    return sent


PUSH_LOG_KEY = "_push_log"
PUSH_LOG_MAX = 72  # 保留最近 3 天（每小时一次自动检查 = 3*24 条）
RUN_LOG_KEY = "_run_log"
RUN_LOG_MAX = 72  # 保留最近 3 天
RETRY_KEY = "_retry_push"   # 推送失败暂存队列，下次运行补推
RETRY_MAX_ATTEMPTS = 3      # 补推最多尝试次数，超过则放弃该条
# 自动触发的最小检查间隔（秒）：外部定时器间隔配得比这更密也会被跳过
MIN_AUTO_INTERVAL_SEC = 300


def record_run(state, source, kind, result, ok=True, repos=None):
    """把一次任务执行记入 state 顶层 _run_log（最新在前，最多 72 条）。

    source: 自动 / 手动；kind: 检查 / 自检；result: 结果摘要；ok: 是否成功。
    repos: 逐仓库检查明细（字符串列表），供页面结果列点击展开显示。
    与 _push_log 的区别：_run_log 每次真正执行都记（哪怕没推送），_push_log 只在推送时记。
    """
    log = state.get(RUN_LOG_KEY)
    if not isinstance(log, list):
        log = []
    entry = {
        "at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "kind": kind,
        "result": result,
        "ok": bool(ok),
    }
    if repos:
        entry["repos"] = repos
    log.insert(0, entry)
    state[RUN_LOG_KEY] = log[:RUN_LOG_MAX]


def record_push(state, results, kind, source, detail=""):
    """把一次推送的各渠道结果记入 state 顶层 _push_log（最新在前，最多 72 条）。

    kind: 自检 / 版本 / 补推；source: 自动 / 手动；detail: 触发对象（仓库名等）。
    """
    log = state.get(PUSH_LOG_KEY)
    if not isinstance(log, list):
        log = []
    entry = {
        "at": datetime.now(timezone.utc).isoformat(),
        "kind": kind,
        "source": source,
        "detail": detail or "",
        "wechat": results.get("wechat", "off"),
        "qq": results.get("qq", "off"),
    }
    log.insert(0, entry)
    state[PUSH_LOG_KEY] = log[:PUSH_LOG_MAX]


def queue_failed_push(state, repo, from_tag, to_tag, title, desp, failed_channels):
    """版本推送有渠道失败时，把推送内容暂存进补推队列，下次运行自动补推。"""
    retries = state.get(RETRY_KEY)
    if not isinstance(retries, list):
        retries = []
    retries.append({
        "repo": repo,
        "from_tag": from_tag,
        "to_tag": to_tag,
        "title": title,
        "desp": desp,
        "channels": list(failed_channels),
        "attempts": 0,
    })
    state[RETRY_KEY] = retries


def process_retry_queue(state, failures, source):
    """运行开始时补推上次失败的渠道推送。

    规则：单条目内逐渠道重试；全部送达则出队；仍有失败则累计 attempts，
    达到 RETRY_MAX_ATTEMPTS 放弃；仓库已推进到比 to_tag 更新的版本时该条
    直接丢弃（旧版本补推已无意义）。补推结果照常记入推送记录（类型「补推」），
    仍失败的渠道计入 failures 以保留本次运行的失败信号（退出码 1）。
    """
    queue = state.get(RETRY_KEY)
    if not isinstance(queue, list) or not queue:
        return
    remaining = []
    for entry in queue:
        repo = entry.get("repo", "")
        from_tag = entry.get("from_tag", "")
        to_tag = entry.get("to_tag", "")
        # 版本已过期：仓库状态已推进到其他版本（含更新的版本），补推无意义
        if state.get(repo, {}).get("tag") != to_tag:
            print("[retry] drop stale %s %s -> %s" % (repo, from_tag, to_tag))
            continue
        results = {"wechat": "off", "qq": "off"}
        pending = [ch for ch in (entry.get("channels") or []) if ch in ("wechat", "qq")]
        for ch in pending:
            try:
                if ch == "wechat":
                    push_wechat(entry["title"], entry["desp"])
                else:
                    push_qq(entry["title"], entry["desp"])
                results[ch] = "success"
            except Exception as exc:
                print("[error] retry %s %s: %s" % (ch, repo, exc))
                results[ch] = "fail"
        still_failed = [ch for ch in pending if results.get(ch) == "fail"]
        entry["attempts"] = int(entry.get("attempts", 0)) + 1
        entry["channels"] = still_failed
        record_push(state, results, "补推", source, "%s %s→%s" % (repo, from_tag, to_tag))
        if not still_failed:
            print("[retry] %s %s -> %s: delivered" % (repo, from_tag, to_tag))
            continue  # 全部送达，出队
        if entry["attempts"] >= RETRY_MAX_ATTEMPTS:
            print("[retry] give up %s %s -> %s after %d attempts"
                  % (repo, from_tag, to_tag, entry["attempts"]))
            continue  # 达到上限，放弃
        remaining.append(entry)
    if remaining:
        state[RETRY_KEY] = remaining
        for entry in remaining:
            failures.extend(entry["channels"])
    else:
        state.pop(RETRY_KEY, None)


CST = timezone(timedelta(hours=8))


def fmt_time(value):
    """GitHub ISO 时间转北京时间「2026-12-02 16:45」，解析失败回退原文。"""
    try:
        dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return dt.astimezone(CST).strftime("%Y-%m-%d %H:%M")
    except (ValueError, TypeError):
        return value


def format_release(repo, release, source):
    tag = release["tag_name"]
    kind = "预发布版" if release.get("prerelease") else "正式版"
    short = repo.split("/")[-1]
    # 四行标签体：【项目】作消息标题行，正文【版本】/【时间】/【模式】三行
    title = "【项目】%s" % short
    desp = "\n\n".join([
        "【版本】%s（%s）" % (tag, kind),
        "【时间】%s" % fmt_time(release.get("published_at", "")),
        "【模式】%s" % source,
        "【地址】%s" % release.get("html_url", ""),
    ])
    return title, desp


def main():
    qq_ready = bool(
        os.environ.get("QQ_BOT_APPID")
        and os.environ.get("QQ_BOT_APPSECRET")
        and os.environ.get("QQ_BOT_GROUP_OPENID")
    )
    if not os.environ.get("SERVERCHAN_KEY") and not qq_ready:
        print("[error] no push channel configured: set SERVERCHAN_KEY and/or QQ_BOT_APPID/QQ_BOT_APPSECRET/QQ_BOT_GROUP_OPENID")
        return 1

    source = trigger_label()
    print("[trigger] source=%s" % source)

    if os.environ.get("TEST_MODE", "").strip().lower() == "true":
        channel = os.environ.get("TEST_CHANNEL", "all").strip().lower()
        if channel not in ("all", "wechat", "qq"):
            channel = "all"
        real_mode = os.environ.get("TEST_CONTENT", "test").strip().lower() == "real"
        print("[test] self-check mode enabled, channel=%s, content=%s"
              % (channel, "real" if real_mode else "test"))
        st = load_state()

        if real_mode:
            # 真实内容自检：遍历监控仓库，推送各仓库当前最新版本的真实通知。
            # 与正式检查的区别：不比对版本、不改动仓库状态与时间戳，只验证渠道 + 记推送记录
            repos = load_repos()
            if not repos:
                print("[error] no repos configured in %s" % REPOS_FILE)
                return 1
            # 指定仓库时只推匹配的（子串匹配，不区分大小写），避免一次推全部
            want = os.environ.get("TEST_REPO", "").strip()
            if want:
                repos = [r for r in repos if want.lower() in r.lower()]
                if not repos:
                    print("[error] TEST_REPO=%r matched no configured repo" % want)
                    return 1
                print("[test] real push limited to %d repo(s): %s"
                      % (len(repos), ", ".join(repos)))
            failures = []
            sent = 0
            for repo in repos:
                try:
                    release = get_latest_release(repo)
                    if release is None:
                        print("[skip] %s: no releases, nothing to push" % repo)
                        continue
                    title, desp = format_release(repo, release, "测试")
                    results = {}
                    notify_all(title, desp, failures, channel=channel, results=results)
                    record_push(st, results, "真实推送", source,
                                "%s 当前版本 %s" % (repo, release["tag_name"]))
                    print("[test-real] %s: %s (wechat=%s qq=%s)"
                          % (repo, release["tag_name"], results.get("wechat"), results.get("qq")))
                    sent += 1
                except Exception as exc:
                    print("[error] %s: %s" % (repo, exc))
                    failures.append(repo)
            save_state(st)
            print("[test] real-content self-check done: %d repos pushed, failures=%s"
                  % (sent, ", ".join(failures) if failures else "none"))
            return 1 if failures else 0

        title = "【项目】repo-watch"
        desp = "\n\n".join([
            "【时间】%s" % datetime.now(CST).strftime("%Y-%m-%d %H:%M"),
            "【模式】测试",
            "【状态】推送通道正常",
        ])
        results = {}
        notify_all(title, desp, [], channel=channel, results=results)
        # 自检只记推送记录（渠道成功/失败），不记更新日志——更新日志专用于检查仓库的日志；
        # 也不改动任何仓库版本状态/时间戳
        record_push(st, results, "自检", source, "channel=%s" % channel)
        save_state(st)
        print("[test] self-check done, push result recorded (wechat=%s qq=%s)" %
              (results.get("wechat"), results.get("qq")))
        return 0

    # 最小间隔去重只作用于自动触发：外部定时器（Cloudflare Worker Cron）按用户在面板
    # 配置的间隔调用 workflow_dispatch，脚本侧强制两次真正检查之间最少间隔
    # MIN_AUTO_INTERVAL_SEC 秒——间隔配得再密也会被跳过。手动触发不受限制，每次都真正
    # 检查。两个来源的时间戳分开记录，互不覆盖。
    is_auto = os.environ.get("TRIGGER", "") in ("schedule", "auto")
    state = load_state()
    if is_auto:
        last_auto = state.get("_last_auto_at", "")
        elapsed = seconds_since(last_auto)
        if elapsed is not None and elapsed < MIN_AUTO_INTERVAL_SEC:
            print("[skip] auto checked %.0fs ago (< %ds min interval), last=%s"
                  % (elapsed, MIN_AUTO_INTERVAL_SEC, last_auto))
            write_gh_output("skipped", "true")
            return 0

    repos = load_repos()
    if not repos:
        print("[error] no repos configured in %s" % REPOS_FILE)
        return 1

    changed = False
    failures = []
    new_count = 0
    repo_results = []  # 逐仓库检查明细，供页面结果列展开显示

    # 先补推上次运行失败的渠道推送（成功出队 / 过期丢弃 / 3 次后放弃）
    process_retry_queue(state, failures, source)

    for repo in repos:
        try:
            release = get_latest_release(repo)
            if release is None:
                repo_results.append("%s 无发布记录" % repo)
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
                repo_results.append("%s 首次发现 %s" % (repo, tag))
                state[repo] = snapshot
                changed = True
                continue
            if previous == tag:
                print("[ok] %s: no new release (%s)" % (repo, tag))
                repo_results.append("%s 无新版本（%s）" % (repo, tag))
                continue
            title, desp = format_release(repo, release, source)
            results = {}
            notify_all(title, desp, failures, results=results)
            record_push(state, results, "版本", source, "%s %s→%s" % (repo, previous, tag))
            # 有渠道失败时暂存推送内容，下次运行自动补推
            failed_channels = [ch for ch in ("wechat", "qq") if results.get(ch) == "fail"]
            if failed_channels:
                queue_failed_push(state, repo, previous, tag, title, desp, failed_channels)
                print("[retry] queued %s %s -> %s for channels: %s"
                      % (repo, previous, tag, "/".join(failed_channels)))
            print("[notify] %s: %s -> %s" % (repo, previous, tag))
            repo_results.append("%s %s → %s" % (repo, previous, tag))
            state[repo] = snapshot
            changed = True
            new_count += 1
        except Exception as exc:
            print("[error] %s: %s" % (repo, exc))
            failures.append(repo)
            repo_results.append("%s 检查失败：%s" % (repo, exc))

    if failures:
        # 部分失败：保存已成功版本 + 运行日志，但不写时间标记，下个触发点可重试
        # failures 里混有仓库名（检查失败）与渠道名（推送失败）：运行日志只写检查结果，
        # 推送渠道成败由推送记录（渠道状态列）承担，两类日志互不混写
        repo_fails = [f for f in failures if f in repos]
        parts = ["检查 %d 个仓库" % len(repos), "%d 个新版本" % new_count]
        if repo_fails:
            parts.append("%d 个仓库检查失败" % len(repo_fails))
        record_run(state, source, "检查", "，".join(parts),
                   ok=not repo_fails, repos=repo_results)
        save_state(state)
        print("[state] saved (partial, run logged)")
        print("[error] failed repos/channels: " + ", ".join(failures))
        return 1

    # 检查成功：记录本次运行 + 按来源落独立时间戳 + 保存版本状态
    # 新版本数恒显示数字（0 也显示），保证各行结果对齐
    record_run(state, source, "检查",
               "检查 %d 个仓库，%d 个新版本" % (len(repos), new_count),
               ok=True, repos=repo_results)
    now_iso = datetime.now(timezone.utc).isoformat()
    state["_last_auto_at" if is_auto else "_last_manual_at"] = now_iso
    save_state(state)
    print("[state] saved, %s=%s" % ("_last_auto_at" if is_auto else "_last_manual_at", now_iso))
    write_gh_output("skipped", "false")
    return 0


if __name__ == "__main__":
    sys.exit(main())
