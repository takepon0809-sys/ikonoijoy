"""共通の設定と小さな道具。"""
import json
import os
import time
import urllib.request
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = os.path.join(ROOT, "state")
DOCS_DIR = os.path.join(ROOT, "docs")

BASE = "https://equal-love.jp"
YOUTUBE_CHANNEL_ID = "UCv7VutirxDn3RWIJXI68n_A"
USER_AGENT = "Mozilla/5.0 (compatible; equal-love-fan-schedule/1.0)"

# 公式プロフィールページの並び順
MEMBERS = [
    "大谷映美里", "大場花菜", "音嶋莉沙", "齋藤樹愛羅", "佐々木舞香",
    "髙松瞳", "瀧脇笙古", "野口衣織", "諸橋沙夏", "山本杏奈",
]

WEEKDAYS = "月火水木金土日"


def now_jst():
    return datetime.now(JST)


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def polite_sleep():
    # 公式サイトに負荷をかけないよう、連続アクセスの間は少し待つ
    time.sleep(1.5)


def load_json(name, default):
    path = os.path.join(STATE_DIR, name)
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(name, data):
    os.makedirs(STATE_DIR, exist_ok=True)
    path = os.path.join(STATE_DIR, name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def members_in(text):
    """タイトルの「※」以降などに出てくるメンバー名を拾う。名字と名前の間の空白も許す。"""
    t = text.replace(" ", "").replace("　", "")
    found = [m for m in MEMBERS if m in t]
    if not found and ("＝LOVE" in text or "=LOVE" in text):
        return ["グループ"]
    return found


def date_label(d):
    return f"{d.month}/{d.day}({WEEKDAYS[d.weekday()]})"
