#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""主站 www.nhpwr.cn 的 API 外链持续发布器（GitHub Actions 内运行）。

平台（公开内容发布 API，无需账号密码）：
  - telegra.ph   Telegraph API（createAccount + createPage），token 按平台保存
  - graph.org    与 Telegraph 同构的独立 API，token 单独保存
  - glanote.com  POST /api/articles（每 IP 每小时约 10 篇）
  - rentry.co    csrftoken + /api/new（markdown 粘贴页）

内容来源：_backlinks/api_kw_main.json（主站 ai-index 的 9756 条文章/产品条目：kw/title/url/summary + 产品列表）。
每个条目在每个平台最多发布一次；每篇含产品页、原文页、产品中心、官网首页多条回链。
状态：_backlinks/logs/api_publish_state.json（accounts / published / platform_status）。
用法：
  python3 _backlinks/api_publish.py --target 10000 --budget-min 320 --workers 6
"""
import argparse
import concurrent.futures as cf
import datetime
import json
import os
import random
import re
import threading
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
STATE = os.path.join(HERE, "logs", "api_publish_state.json")
DATA = os.path.join(HERE, "api_kw_main.json")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"}
LOCK = threading.RLock()


class FloodWait(RuntimeError):
    def __init__(self, wait):
        super().__init__("FLOOD_WAIT_%s" % wait)
        self.wait = int(wait)


def now():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds")


def log(*a):
    print("[api]", *a, flush=True)


def git_commit_state(msg):
    if os.environ.get("GIT_COMMIT_STATE") != "1":
        return
    import subprocess
    try:
        subprocess.run(["git", "add", STATE], cwd=REPO, check=False)
        if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=REPO).returncode != 0:
            subprocess.run(["git", "commit", "-m", msg], cwd=REPO, check=False)
            for _ in range(4):
                subprocess.run(["git", "pull", "--rebase", "-q", "origin", "main"], cwd=REPO, check=False)
                if subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=REPO).returncode == 0:
                    break
                time.sleep(3)
    except Exception as e:
        log("git commit skip:", str(e)[:120])


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"accounts": {}, "published": [], "platform_status": {}}


def save_state(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with LOCK:
        tmp = STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE)


def load_site():
    return json.load(open(DATA, encoding="utf-8"))


# ---------------------------------------------------------------- content
INTRO = [
    "%s——这类工业电源应用场景中，电源的电压电流范围、输出模式与保护配置直接决定工艺稳定性与产品良率。",
    "%s属于工业电源成套选型中的常见需求，需要按负载特性、连续工作时间与现场环境综合确定方案。",
    "围绕%s，用户通常关心额定参数、输出波形质量、控制接口与长期运行的可靠性。",
]
TIPS = [
    "工程要点：一是按工艺曲线核对额定电压、电流与功率余量，建议预留 15%～20%；二是关注输出纹波、稳压稳流精度与动态响应；三是按现场环境选择风冷/水冷与防护等级，并配置过压、过流、过热及短路保护。",
    "选型建议：先确定负载类型（阻性/感性/容性）与工艺曲线，再匹配电源拓扑与输出模式（恒压/恒流/恒功率）；连续运行时按现场温度降额使用，并预留通讯接口（RS485/Modbus/模拟量）便于接入上位机与远程监控。",
    "使用维护：定期清理风道与滤网，检查端子紧固与绝缘状态；长期低载运行也应保持散热风机正常工作；出现报警时按故障代码先排查进线电压、冷却回路与负载侧短路。",
]


def build_doc(site, item, rnd):
    kw = item["kw"]
    title = item["title"]
    if len(title) > 60:
        title = kw[:60]
    prods = site.get("products") or []
    prod = rnd.choice(prods) if prods else None
    pname = prod["name"] if prod else "工业电源"
    purl = prod["url"] if prod else site["base"] + "/products.html"
    home = site["base"] + "/"
    art_url = item.get("url") or home
    art_title = title[:40]
    summary = (item.get("summary") or "").strip()
    p1 = (summary + " " + rnd.choice(INTRO) % kw).strip()
    p2 = [
        "相关设备可参考 ",
        ("a", pname, purl),
        " 的产品参数页，结合 %s 的实际工况核对输入电压、输出范围、额定功率与效率曲线。" % kw[:24],
    ]
    p3 = [rnd.choice(TIPS)]
    p4 = ["延伸阅读：", ("a", art_title, art_url), "；更多产品与方案见 ", ("a", site["name"], home), "。"]
    return {"title": title, "blocks": [[p1], p2, p3, p4], "kw": kw, "article": art_url}


def to_markdown(doc):
    out = ["# " + doc["title"], ""]
    for b in doc["blocks"]:
        buf = []
        for s in b:
            buf.append("[%s](%s)" % (s[1], s[2]) if isinstance(s, tuple) else s)
        out.append("".join(buf))
        out.append("")
    return "\n".join(out).strip() + "\n"


def to_telegraph(doc):
    nodes = []
    for b in doc["blocks"]:
        ch = []
        for s in b:
            if isinstance(s, tuple):
                ch.append({"tag": "a", "attrs": {"href": s[2]}, "children": [s[1]]})
            else:
                ch.append(s)
        nodes.append({"tag": "p", "children": ch})
    return nodes


# ---------------------------------------------------------------- platforms
def get_account(state, platform, site):
    acc = state.setdefault("accounts", {}).get(platform)
    if acc and acc.get("token"):
        return acc["token"]
    api = "https://api.telegra.ph" if platform == "telegraph" else "https://api.graph.org"
    r = requests.get(api + "/createAccount", params={
        "short_name": "nhpwrmain",
        "author_name": site["name"][:64]}, headers=UA, timeout=25)
    j = r.json()
    if not j.get("ok"):
        raise RuntimeError("createAccount failed: %s" % str(j)[:200])
    tok = j["result"]["access_token"]
    with LOCK:
        state.setdefault("accounts", {})[platform] = {"token": tok, "at": now()}
    save_state(state)
    return tok


def publish_telegraph(state, site, doc, platform):
    api = "https://api.telegra.ph" if platform == "telegraph" else "https://api.graph.org"
    tok = get_account(state, platform, site)
    r = requests.post(api + "/createPage", data={
        "access_token": tok,
        "title": doc["title"][:128],
        "author_name": site["name"][:64],
        "content": json.dumps(to_telegraph(doc), ensure_ascii=False),
        "return_content": "true",
    }, headers=UA, timeout=30)
    try:
        j = r.json()
    except Exception:
        raise RuntimeError("createPage HTTP %s: %s" % (r.status_code, r.text[:120]))
    if j.get("ok"):
        return j["result"]["url"]
    s = str(j)
    if "FLOOD_WAIT" in s:
        m = re.search(r"FLOOD_WAIT_(\d+)", s)
        raise FloodWait(int(m.group(1)) if m else 60)
    raise RuntimeError("createPage failed: %s" % s[:200])


def publish_glanote(state, site, doc, platform):
    r = requests.post("https://glanote.com/api/articles", json={"title": doc["title"], "content": to_markdown(doc)},
                      headers={**UA, "Content-Type": "application/json"}, timeout=40)
    if r.status_code == 429:
        raise RuntimeError("RATE_LIMIT glanote HTTP 429")
    if r.status_code not in (200, 201):
        raise RuntimeError("glanote HTTP %s: %s" % (r.status_code, r.text[:160]))
    j = r.json()

    def find_url(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "url" and isinstance(v, str) and v.startswith("http"):
                    return v
                u = find_url(v)
                if u:
                    return u
        elif isinstance(o, list):
            for v in o:
                u = find_url(v)
                if u:
                    return u
        return None
    u = find_url(j)
    if not u:
        raise RuntimeError("glanote no url: %s" % str(j)[:160])
    return u


def publish_rentry(state, site, doc, platform):
    s = requests.Session()
    s.headers.update(UA)
    host = "https://rentry.co"
    r0 = s.get(host + "/", timeout=25)
    csrf = s.cookies.get("csrftoken") or ""
    if not csrf:
        m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', r0.text or "")
        csrf = m.group(1) if m else ""
    if not csrf:
        raise RuntimeError("rentry csrf not found (HTTP %s)" % r0.status_code)
    slug = "nhpwr-main-%s" % random.randint(10 ** 6, 10 ** 7 - 1)
    code = "nhpwrmain%d" % random.randint(100000, 999999)
    md = to_markdown(doc)
    hdr = {"Referer": host + "/", "Origin": host, "X-CSRFToken": csrf}
    r = s.post(host + "/api/new", json={"csrfmiddlewaretoken": csrf, "url": slug, "edit_code": code, "text": md}, headers=hdr, timeout=30)
    try:
        j = r.json()
    except Exception:
        j = None
    if j and (str(j.get("status")) in ("200", "201") or j.get("url")):
        return j.get("url") or ("%s/%s" % (host, slug))
    r2 = s.post(host + "/api/new", data={"csrfmiddlewaretoken": csrf, "url": slug, "edit_code": code, "text": md}, headers=hdr, timeout=30)
    try:
        j2 = r2.json()
    except Exception:
        j2 = None
    if j2 and (str(j2.get("status")) in ("200", "201") or j2.get("url")):
        return j2.get("url") or ("%s/%s" % (host, slug))
    raise RuntimeError("rentry failed json=%s form=%s" % (str(j)[:100], (r2.text or "")[:100]))


def publish_dpaste(state, site, doc, platform):
    md = to_markdown(doc)
    r = requests.post("https://dpaste.com/api/v2/", data={"content": md, "expiry_days": "365", "syntax": "text"},
                      headers=UA, timeout=30)
    if r.status_code != 201:
        raise RuntimeError("dpaste HTTP %s: %s" % (r.status_code, r.text[:160]))
    u = (r.headers.get("location") or r.text or "").strip()
    m = re.search(r"https://dpaste\.com/\S+", u)
    if not m:
        raise RuntimeError("dpaste no url: %s" % u[:120])
    return m.group(0)


def publish_envs(state, site, doc, platform):
    md = to_markdown(doc)
    r = requests.post("https://envs.sh", files={"file": ("nhpwr.txt", md.encode("utf-8"), "text/plain")},
                      headers=UA, timeout=30)
    u = (r.text or "").strip()
    if r.status_code not in (200, 201) or not u.startswith("http"):
        raise RuntimeError("envs HTTP %s: %s" % (r.status_code, u[:120]))
    return u


def publish_pasters(state, site, doc, platform):
    md = to_markdown(doc)
    r = requests.post("https://paste.rs/", data=md.encode("utf-8"),
                      headers={**UA, "Content-Type": "text/plain"}, timeout=30)
    u = (r.text or "").strip()
    if r.status_code not in (200, 201) or not u.startswith("http"):
        raise RuntimeError("paste.rs HTTP %s: %s" % (r.status_code, u[:120]))
    return u


def publish_cnet(state, site, doc, platform):
    md = to_markdown(doc)
    r = requests.post("https://paste.c-net.org/", data=md.encode("utf-8"),
                      headers={**UA, "Content-Type": "text/plain"}, timeout=30)
    u = (r.text or "").strip()
    if r.status_code not in (200, 201) or not u.startswith("http"):
        raise RuntimeError("c-net HTTP %s: %s" % (r.status_code, u[:120]))
    return u


def publish_hastebin(state, site, doc, platform):
    md = to_markdown(doc)
    r = requests.post("https://hastebin.dev/documents", data=md.encode("utf-8"),
                      headers={**UA, "Content-Type": "text/plain"}, timeout=30)
    if r.status_code not in (200, 201):
        raise RuntimeError("hastebin HTTP %s: %s" % (r.status_code, r.text[:120]))
    try:
        key = r.json().get("key")
    except Exception:
        key = None
    if not key:
        raise RuntimeError("hastebin no key: %s" % r.text[:120])
    return "https://hastebin.dev/raw/" + key


PLATFORMS = {
    "telegraph": publish_telegraph, "graphorg": publish_telegraph,
    "glanote": publish_glanote, "rentry": publish_rentry,
    "dpaste": publish_dpaste, "envs": publish_envs, "pasters": publish_pasters,
    "hastebin": publish_hastebin,
    # paste.c-net.org 在 GitHub Actions 机房 IP 被 403 Blacklisted，改由云主机侧 cnet_publisher.py 发布
}
# 每轮各平台批量（telegraph/graphorg 为主体；glanote/rentry 受频率限制小批慢跑）
ROUND = {"telegraph": 16, "graphorg": 16, "glanote": 5, "rentry": 5, "dpaste": 8, "envs": 8, "pasters": 8, "hastebin": 8, "cnet": 8}
COOLDOWN = {"glanote": 3700, "rentry": 600, "telegraph": 60, "graphorg": 60, "dpaste": 300, "envs": 300, "pasters": 300, "hastebin": 300, "cnet": 300}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=10000, help="每个平台的发布页数目标（per-platform）")
    ap.add_argument("--budget-min", type=int, default=320, help="本次运行时间预算（分钟）")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--max-batches", type=int, default=0, help="调试用：最多跑多少轮（0=按预算/目标）")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    site = load_site()
    pool = site["kw_pool"]
    state = load_state()
    published = state.setdefault("published", [])
    pending = state.setdefault("pending", {})
    rnd = random.Random(int(time.time() // 300))
    deadline = time.time() + args.budget_min * 60

    def plat_count(p):
        return sum(1 for x in published if x.get("platform") == p)

    log("start site=main pool=%d published=%d per_platform_target=%d budget=%dm" % (len(pool), len(published), args.target, args.budget_min))

    if args.dry_run:
        doc = build_doc(site, pool[0], rnd)
        print(to_markdown(doc))
        return 0

    cursor = {p: 0 for p in PLATFORMS}
    next_ok = {p: 0.0 for p in PLATFORMS}
    done_keys = {(x.get("platform"), x.get("kw")) for x in published}
    batches = 0

    while time.time() < deadline and any(plat_count(p) < args.target for p in PLATFORMS):
        if args.max_batches and batches >= args.max_batches:
            break
        batches += 1
        progress = False
        jobs = {}
        for p in PLATFORMS:
            if time.time() < next_ok[p] or plat_count(p) >= args.target:
                continue
            want = min(ROUND[p], args.target - plat_count(p))
            todo = []
            # 先发上轮因 FLOOD_WAIT/限流退回 pending 的条目
            pend = pending.get(p) or []
            for kw in list(pend):
                if len(todo) >= want:
                    break
                item = next((x for x in pool if x["kw"] == kw), None)
                if item and (p, kw) not in done_keys:
                    todo.append(item)
            pend_left = [kw for kw in pend if kw not in {x["kw"] for x in todo}]
            pending[p] = pend_left
            idx = cursor[p]
            while idx < len(pool) and len(todo) < want:
                item = pool[idx]
                idx += 1
                if (p, item["kw"]) in done_keys:
                    continue
                todo.append(item)
            cursor[p] = idx
            if todo:
                jobs[p] = todo

        if not jobs:
            if all(cursor[p] >= len(pool) and not pending.get(p) for p in PLATFORMS):
                log("pool exhausted for all platforms")
                break
            waits = [next_ok[p] - time.time() for p in PLATFORMS if plat_count(p) < args.target]
            time.sleep(max(2, min(20, min(waits) if waits else 5)))
            continue

        def do_one(p, item):
            nonlocal progress
            n_commit = 0
            try:
                doc = build_doc(site, item, rnd)
                url = PLATFORMS[p](state, site, doc, p)
                with LOCK:
                    published.append({"platform": p, "url": url, "kw": item["kw"], "title": doc["title"], "at": now(), "site": "main"})
                    done_keys.add((p, item["kw"]))
                    if item["kw"] in (pending.get(p) or []):
                        pending[p].remove(item["kw"])
                    state.setdefault("platform_status", {})[p] = {"ok": True, "at": now()}
                    progress = True
                    n = len(published)
                    if n % 50 == 0:
                        n_commit = n
                if n_commit:
                    save_state(state)
                    git_commit_state("seo(api-backlinks): main %d pages" % n_commit)
                log("OK  %s #%d %s -> %s" % (p, n, doc["title"][:22], url))
            except FloodWait as e:
                with LOCK:
                    next_ok[p] = time.time() + e.wait + 10
                    if item["kw"] not in (pending.get(p) or []):
                        pending.setdefault(p, []).append(item["kw"])
                    state.setdefault("platform_status", {})[p] = {"ok": False, "at": now(), "err": "FLOOD_WAIT_%s" % e.wait}
                log("FLOOD %s: wait %ss, pause platform" % (p, e.wait))
            except Exception as e:
                msg = str(e)[:200]
                log("ERR %s: %s" % (p, msg))
                with LOCK:
                    state.setdefault("platform_status", {})[p] = {"ok": False, "at": now(), "err": msg}
                    if "RATE_LIMIT" in msg or "429" in msg:
                        next_ok[p] = time.time() + COOLDOWN[p]
                    elif item["kw"] not in (pending.get(p) or []):
                        pending.setdefault(p, []).append(item["kw"])
            finally:
                save_state(state)

        for p, todo in jobs.items():
            workers = args.workers if p in ("telegraph", "graphorg") else 1
            with cf.ThreadPoolExecutor(max_workers=workers) as ex:
                list(ex.map(lambda it: do_one(p, it), todo))
            log("platform=%s round done, platform_count=%d total_published=%d next_ok_in=%ds" % (
                p, plat_count(p), len(published), max(0, int(next_ok[p] - time.time()))))
            if time.time() >= deadline:
                break

        if not progress:
            time.sleep(3)

    save_state(state)
    by_p = {}
    for x in published:
        by_p[x.get("platform")] = by_p.get(x.get("platform"), 0) + 1
    log("finished total=%d by_platform=%s batches=%d reached=%s" % (
        len(published), by_p, batches, {p: plat_count(p) >= args.target for p in PLATFORMS}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
