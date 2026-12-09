"""共通の設定と小さな道具。"""
import json
import os
import re
import unicodedata
import time
import urllib.request
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = os.path.join(ROOT, "state")
DOCS_DIR = os.path.join(ROOT, "docs")
USER_AGENT = "Mozilla/5.0 (compatible; ikonoijoy-fan-schedule/1.0)"

# 3グループの設定（並び順＝表示順）
GROUPS = [
    {"key": "equal-love", "name": "=LOVE", "nick": "イコラブ", "kana": "イコールラブ",
     "base": "https://equal-love.jp", "news_path": "/news/",
     "youtube": "UCv7VutirxDn3RWIJXI68n_A", "x": "equal_love_12",
     "shop": "https://store.plusmember.jp/equallove/",
     "tags": "#イコラブ #イコールラブ", "aliases": ["＝LOVE", "=LOVE", "イコラブ"],
     "start": "2017-09"},
    {"key": "not-equal-me", "name": "≠ME", "nick": "ノイミー", "kana": "ノットイコールミー",
     "base": "https://not-equal-me.jp", "news_path": "/news/1",
     "youtube": "UCBmvHfXdGCvi_b6lFeU-E1Q", "x": "not_equal_me",
     "shop": "https://store.plusmember.jp/notequalme/",
     "tags": "#ノイミー #ノットイコールミー", "aliases": ["≠ME", "≠ ME", "ノイミー"],
     "start": "2019-04"},
    {"key": "nearly-equal-joy", "name": "≒JOY", "nick": "ニアジョイ", "kana": "ニアリーイコールジョイ",
     "base": "https://nearly-equal-joy.jp", "news_path": "/news/1",
     "youtube": "UC_qmQbqvW6UES3NT780l2Pg", "x": "Nearlyequal_joy",
     "shop": "https://store.plusmember.jp/nearlyequaljoy/",
     "tags": "#ニアジョイ #ニアリーイコールジョイ", "aliases": ["≒JOY", "≒ JOY", "ニアジョイ"],
     "start": "2022-03"},
]
GROUP = {g["key"]: g for g in GROUPS}
GROUP_KEYS = [g["key"] for g in GROUPS]
ALL_TAGS = "#イコノイジョイ"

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


def roster(profiles):
    """{メンバー名: グループkey}。プロフィールから作る。"""
    return {p["name"]: p["group"] for p in profiles}


def tag_item(text, source_group, members_roster):
    """タイトルなどから、出てくるメンバーと関係するグループを判定する。"""
    t = text.replace(" ", "").replace("　", "")
    members = [m for m in members_roster if m in t]
    groups = {source_group}
    for g in GROUPS:
        if any(a.replace(" ", "") in t for a in g["aliases"]):
            groups.add(g["key"])
    for m in members:
        groups.add(members_roster[m])
    return members, [k for k in GROUP_KEYS if k in groups]


def date_label(d):
    return f"{d.month}/{d.day}({WEEKDAYS[d.weekday()]})"


def norm_title(t):
    """グループをまたいだ同じ予定を見分けるための正規化（※以降の出演者名は見ない）。"""
    t = unicodedata.normalize("NFKC", t)
    t = re.sub(r"※.*$", "", t)
    return re.sub(r"[\s「」『』【】\[\]()・、。!?~〜～]", "", t)
