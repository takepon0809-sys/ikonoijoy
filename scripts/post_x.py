"""state/queue.json に溜まった新着を X に投稿する。毎朝1回「今日の予定」も投稿する。

X の API キーが環境変数に無いときは、投稿せずに文面を表示するだけ（お試しモード）。
必要な環境変数（GitHub の Secrets に登録する）:
  X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_SECRET
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

from build import merge_dupes
from common import ALL_TAGS, GROUP, GROUP_KEYS, date_label, load_json, now_jst, save_json

POST_URL = "https://api.x.com/2/tweets"
MAX_POSTS_PER_RUN = 3        # 一度に大量投稿してスパム扱いされないように
DIGEST_HOUR = 7              # 毎朝7時台の実行で「今日の予定」を投稿


# ---------- 文字数（X は日本語1文字=2、URL=23 で数える） ----------
def weighted_len(text):
    n = 0
    for part in re.split(r"(https?://\S+)", text):
        if part.startswith("http"):
            n += 23
        else:
            n += sum(1 if ord(c) <= 0x10FF or 0x2000 <= ord(c) <= 0x200D
                     or 0x2010 <= ord(c) <= 0x201F or 0x2032 <= ord(c) <= 0x2037 else 2
                     for c in part)
    return n


def fit(head, body, tail, limit=280):
    """本文を切り詰めて制限内に収める。"""
    text = f"{head}{body}{tail}"
    while weighted_len(text) > limit and body:
        body = body[:-1]
        text = f"{head}{body}…{tail}"
    return text


# ---------- 文面 ----------
# X はリンク付きの投稿が通常の投稿より大幅に高い（2026年時点で約13倍）。
# config.json の post_links が false のときはリンクを付けず、文中のURLらしき文字列も消す。
DOMAIN_RE = re.compile(r"https?://\S+|\b[\w.-]+\.(?:com|jp|net|org|io|me|tv|ly)\b\S*")


def no_links(text):
    return DOMAIN_RE.sub("", text).strip()


def hashtags(groups):
    """グループごとの代表タグ（#イコラブ など）＋ #イコノイジョイ"""
    return " ".join([GROUP[k]["tags"].split()[0] for k in groups] + [ALL_TAGS])


def news_text(item, site_url, links=True):
    src = GROUP[item.get("src", "equal-love")]["name"]
    tags = hashtags(item.get("groups") or [item.get("src", "equal-love")])
    if item["source"] == "YouTube":
        head = f"🎬 {src} 公式YouTubeに新しい動画\n\n"
        # 末尾のハッシュタグ群だけ落とす
        title = re.sub(r"(\s*#\S+)+\s*$", "", item["title"]).strip() or item["title"]
    else:
        head = f"📢 {src} 公式サイト更新（{item['category']}）\n\n"
        title = item["title"]
    # 「@」で他人へのメンションにならないよう全角にする
    title = title.replace("@", "＠")
    if links:
        tail = f"\n\n▶ {item['url']}\n{tags}"
    else:
        title = no_links(title)
        where = "公式YouTube" if item["source"] == "YouTube" else "公式サイト"
        tail = f"\n\n詳しくは{where}へ（予定一覧はプロフィールのリンクから）\n{tags}"
    return fit(head, title, tail)


def digest_text(data, today, site_url, links=True):
    todays = merge_dupes([s for s in data.get("schedule", []) if s["date"] == today.isoformat()])
    if not todays:
        return None
    lines = []
    for s in sorted(todays, key=lambda x: x.get("time") or "99"):
        t = (s.get("time") or "").split("〜")[0].split("～")[0]
        g = "".join(GROUP[k]["name"] for k in s["groups"])
        lines.append(f"・{t + ' ' if t else ''}[{g}] {s['title']}")
    groups = [k for k in GROUP_KEYS if any(k in s["groups"] for s in todays)]
    head = f"🗓 今日 {date_label(today)} のイコノイジョイ\n\n"
    tags = hashtags(groups)
    if links:
        tail = f"\n\n一覧 ▶ {site_url}\n{tags}"
    else:
        lines = [no_links(x) for x in lines]
        tail = f"\n\n時間・詳細はプロフィールのリンクから\n{tags}"
    # 入りきらない行は丸ごと省いて「ほか◯件」にする
    for n in range(len(lines), 0, -1):
        more = f"\n（ほか{len(lines) - n}件）" if n < len(lines) else ""
        text = head + "\n".join(lines[:n]) + more + tail
        if weighted_len(text) <= 280:
            return text.replace("@", "＠")
    return fit(head, lines[0], tail).replace("@", "＠")


# ---------- OAuth 1.0a 署名つき投稿 ----------
def _pct(s):
    return urllib.parse.quote(s, safe="~")


def post(text, keys):
    oauth = {
        "oauth_consumer_key": keys["X_API_KEY"],
        "oauth_nonce": secrets.token_hex(16),
        "oauth_signature_method": "HMAC-SHA1",
        "oauth_timestamp": str(int(time.time())),
        "oauth_token": keys["X_ACCESS_TOKEN"],
        "oauth_version": "1.0",
    }
    params = "&".join(f"{_pct(k)}={_pct(v)}" for k, v in sorted(oauth.items()))
    base = f"POST&{_pct(POST_URL)}&{_pct(params)}"
    key = f"{_pct(keys['X_API_SECRET'])}&{_pct(keys['X_ACCESS_SECRET'])}"
    oauth["oauth_signature"] = base64.b64encode(
        hmac.new(key.encode(), base.encode(), hashlib.sha1).digest()).decode()
    auth = "OAuth " + ", ".join(f'{_pct(k)}="{_pct(v)}"' for k, v in sorted(oauth.items()))
    req = urllib.request.Request(
        POST_URL, data=json.dumps({"text": text}).encode(), method="POST",
        headers={"Authorization": auth, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def main():
    names = ["X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET"]
    keys = {k: os.environ.get(k, "") for k in names}
    live = all(keys.values())
    cfg = json.load(open(os.path.join(os.path.dirname(__file__), "..", "config.json"),
                         encoding="utf-8"))
    site_url = cfg["site_url"]
    links = bool(cfg.get("post_links", False))
    now = now_jst()

    texts = []  # (文面, 投稿後にキューから消すID or None)
    log = load_json("post_log.json", {})
    if now.hour == DIGEST_HOUR and log.get("digest") != now.date().isoformat():
        d = digest_text(load_json("data.json", {}), now.date(), site_url, links)
        if d:
            texts.append((d, "__digest__"))
    queue = load_json("queue.json", [])
    # 3日より古い新着は今さら流さない（キー登録前に溜まった分など）
    cutoff = (now.date().toordinal() - 3)
    queue = [i for i in queue if date.fromisoformat(i["date"]).toordinal() >= cutoff]
    # 古いものから順に投稿
    for item in sorted(queue, key=lambda x: x["date"]):
        texts.append((news_text(item, site_url, links), item["id"]))
    texts = texts[:MAX_POSTS_PER_RUN]

    posted = set()
    for text, ident in texts:
        print("-----\n" + text + f"\n({weighted_len(text)}/280)")
        if not live:
            continue
        try:
            post(text, keys)
            posted.add(ident)
            time.sleep(5)
        except urllib.error.HTTPError as ex:
            print("post failed:", ex.code, ex.read()[:300])
            break  # 制限に当たったら次回に回す

    if not live:
        print("\n（X のキーが無いのでお試しモード：投稿していません）")
        save_json("queue.json", queue)
        return
    if "__digest__" in posted:
        log["digest"] = now.date().isoformat()
        save_json("post_log.json", log)
    save_json("queue.json", [i for i in queue if i["id"] not in posted])


if __name__ == "__main__":
    main()
