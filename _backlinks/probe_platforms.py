#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 GitHub Actions 出口上探测候选发布平台（vm 出口 503 的域名在这里测）。仅打印结果，不写状态。"""
import json
import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}
TXT = "济南能华机电设备有限公司 能华电源 工业电源选型\n官网：https://www.nhpwr.cn/\n产品：https://www.nhpwr.cn/show-100.html\n文章：https://www.nhpwr.cn/news-19150.html\n"


def show(name, r):
    print("[probe] %s HTTP %s -> %s" % (name, r.status_code, (r.text or "")[:140].replace("\n", " ")), flush=True)


def main():
    tests = {
        "0x0.st": lambda: requests.post("https://0x0.st", files={"file": ("nhpwr.txt", TXT.encode())}, headers=UA, timeout=25),
        "paste.gg": lambda: requests.post("https://api.paste.gg/v1/pastes", json={"description": "nhpwr", "files": [{"name": "n.txt", "content": {"format": "text", "value": TXT}}]}, headers={**UA, "Content-Type": "application/json"}, timeout=25),
        "pastes.io": lambda: requests.post("https://pastes.io/", data={"content": TXT, "title": "nhpwr"}, headers=UA, timeout=25),
        "pastebin.com": lambda: requests.post("https://pastebin.com/api/api_post.php", data={"api_dev_key": "x", "api_option": "paste", "api_paste_code": TXT}, headers=UA, timeout=25),
        "ix.io": lambda: requests.post("https://ix.io/", data={"f:1": TXT}, headers=UA, timeout=25),
        "dpaste.org": lambda: requests.post("https://dpaste.org/api/", data={"content": TXT, "format": "url"}, headers=UA, timeout=25),
        "termbin": lambda: requests.get("https://termbin.com", headers=UA, timeout=15),
        "haste.xyz": lambda: requests.post("https://haste.xyz/documents", data=TXT.encode(), headers={**UA, "Content-Type": "text/plain"}, timeout=15),
        "paste.centos.org": lambda: requests.post("https://paste.centos.org/", data={"content": TXT, "snippet": "nhpwr"}, headers=UA, timeout=25),
        "paste.debian.net": lambda: requests.post("https://paste.debian.net/", data={"content": TXT, "expire": "31536000", "syntax": "text"}, headers=UA, timeout=25),
        "pastebin.pl": lambda: requests.post("https://pastebin.pl/api/", data={"content": TXT}, headers=UA, timeout=15),
        "rentry.co": lambda: requests.get("https://rentry.co/", headers=UA, timeout=15),
        "telegra.ph": lambda: requests.get("https://telegra.ph/", headers=UA, timeout=15),
        "graph.org": lambda: requests.get("https://graph.org/", headers=UA, timeout=15),
    }
    for name, fn in tests.items():
        try:
            show(name, fn())
        except Exception as e:
            print("[probe] %s ERR %s" % (name, str(e)[:120]), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
