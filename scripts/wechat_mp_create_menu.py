#!/usr/bin/env python3
"""Review or publish the FDE service account menu from the dis-cloud container.

Default: compare only. Use --publish to publish a known transition, or
--restore-previous to revert this exact layout. Never overwrite an unknown menu.
"""
from __future__ import annotations

import json
import os
import sys
from urllib.parse import quote

import requests

BASE = (os.getenv("FDE_PUBLIC_BASE_URL") or "https://fde.818cloud.com").rstrip("/")


def view(name, path):
    return {"type": "view", "name": name, "url": BASE + path}


def entry(name, path):
    return view(name, "/api/v1/auth/wechat/mp-entry?next=" + quote(path, safe=""))


def menu(previous=False, *, old_finance=False):
    courses = {"name": "学习中心", "sub_button": [
        entry("我的课程", "/app/courses"), entry("选购课程", "/app/shop")
    ]}
    other = [view("官网", "/"), entry("机构平台", "/partner/activate")]
    if previous:
        return {"button": [courses, *other]}
    finance_base = BASE if old_finance else "https://www.818cloud.com"
    finance = {"name": "企业财务", "sub_button": [
        {"type": "view", "name": name, "url": finance_base + "/fees/open/" + page}
        for name, page in [
            ("余额查询", "balance"), ("在线充值", "pay"), ("消费账单", "bills"),
            ("发票管理", "invoices"), ("财务提醒", "alerts"),
        ]
    ]}
    return {"button": [courses, finance, {"name": "更多", "sub_button": other}]}


def normalize(buttons):
    result = []
    for item in buttons:
        children = item.get("sub_button") or []
        if isinstance(children, dict):
            children = children["list"]
        if children:
            if item.get("type") or item.get("url") or item.get("key"):
                raise ValueError("unexpected menu group")
            result.append({"name": item["name"], "sub_button": normalize(children)})
        elif item.get("type") == "view":
            result.append({k: item[k] for k in ("name", "type", "url")})
        else:
            raise ValueError("unknown button")
    return result


def main():
    mode = sys.argv[1:]
    if mode not in ([], ["--publish"], ["--restore-previous"], ["--restore-fde-host"]):
        raise ValueError("invalid operation")
    app = os.environ.get("WECHAT_PAY_APP_ID") or os.environ["WECHAT_MP_APP_ID"]
    secret = os.environ["WECHAT_APP_SECRET"]
    if not app or not secret or not BASE.startswith("https://"):
        raise ValueError("invalid MP configuration")
    root = "https://api.weixin.qq.com/cgi-bin/"
    def call(path, *, token=None, payload=None):
        r = requests.request("POST" if payload is not None else "GET", root + path,
                             params={"access_token": token} if token else None,
                             data=json.dumps(payload, ensure_ascii=False).encode() if payload else None,
                             headers={"Content-Type": "application/json; charset=utf-8"},
                             timeout=12, allow_redirects=False)
        if r.status_code != 200:
            raise ValueError("HTTP failure")
        data = r.json()
        if data.get("errcode", 0) != 0:
            print("WeChat API error", path, data.get("errcode"))
            raise ValueError("provider refused request")
        return data

    token = call("stable_token", payload={"appid": app, "secret": secret,
                 "grant_type": "client_credential", "force_refresh": False})["access_token"]
    def current():
        api = call("menu/get", token=token)
        live = call("get_current_selfmenu_info", token=token)
        buttons = normalize(api["menu"]["button"])
        if (api.get("conditionalmenu") or live.get("is_menu_open") != 1 or
                buttons != normalize(live["selfmenu_info"]["button"])):
            raise ValueError("menu mismatch")
        return {"button": buttons}

    target = menu(previous=mode == ["--restore-previous"], old_finance=mode == ["--restore-fde-host"])
    before = current()
    if before not in (menu(), menu(previous=True), menu(old_finance=True)):
        raise ValueError("review the current layout first")
    if mode and before != target:
        call("menu/create", token=token, payload=target)
    after = current() if mode else before
    for group in after["button"]:
        print(group["name"], [item["name"] for item in group.get("sub_button", [])])
    print("target active", after == target)
    if after == menu():
        print("financial destination", "https://www.818cloud.com/fees/")
    return int(bool(mode) and after != target)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("Menu operation failed", type(exc).__name__, file=sys.stderr)
        sys.exit(1)
