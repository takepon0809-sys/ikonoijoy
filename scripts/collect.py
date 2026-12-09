"""公式サイト（ニュース・スケジュール）と公式YouTubeから情報を集めて state/ に保存する。

新しく見つかったものは state/queue.json に積み、post_x.py が投稿する。
初回実行時は既存の情報をすべて「既読」にするだけで、投稿キューには積まない。
"""
import html
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta

from common import (BASE, YOUTUBE_CHANNEL_ID, fetch, load_json, members_in,
                    now_jst, polite_sleep, save_json)

DETAIL_DAYS = 14  # 今日から何日先までの予定は詳細ページから時間を取るか


def clean(s):
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).strip()


# ---------- ニュース ----------
NEWS_RE = re.compile(
    r'<a href="/news/detail/(\d+)".*?<span class="cat\d+">([^<]*)</span>'
    r'([\d.]+).*?<p class="tit">(.*?)</p>', re.S)


def collect_news():
    page = fetch(f"{BASE}/news/")
    items = []
    for nid, cat, d, tit in NEWS_RE.findall(page):
        title = clean(tit)
        items.append({
            "id": f"news-{nid}",
            "source": "公式サイト",
            "category": cat.strip(),
            "date": d.replace(".", "-"),
            "title": title,
            "members": members_in(title),
            "url": f"{BASE}/news/detail/{nid}",
        })
    return items


# ---------- スケジュール ----------
CELL_RE = re.compile(r'<div class="cell">\s*<span class="date">(\d*)</span>(.*?)(?=<div class="cell">|</div>\s*</div>\s*<div class="week">|<!-- /calendarBody|\Z)', re.S)
ENTRY_RE = re.compile(
    r'<a href="/schedule/detail/(\d+)">.*?<span class="cat">([^<]*)</span>.*?'
    r'<span class="tit">(.*?)</span>', re.S)


def kind_of(cat, title):
    """一覧での色分け用の種類。"""
    if "リリース" in cat or "発売" in title:
        return "release"
    if any(k in cat for k in ("ライブ", "イベント", "握手", "お話し会")):
        return "live"
    if "掲載" in title or re.search(r"(出版|社「|館「|FLASH|BUBKA|週刊|月刊|号」|号』|KADOKAWA)", title):
        return "magazine"
    if re.search(r"(ラジオ|放送「|FM|AM|NACK5|ニッポン放送|文化放送|ラジオ日本|bayfm|J-WAVE)", title):
        return "radio"
    if re.search(r"(YouTube|配信|ABEMA|FOD|Hulu|TVer|SHOWROOM|ニコニコ|Lemino|Netflix|TELASA|Artistspoken|U-NEXT|Prime Video)", title):
        return "stream"
    return "tv"


def fetch_month(y, m):
    """公式カレンダー1か月分の予定。"""
    page = fetch(f"{BASE}/schedule/calender/{y}/{m}/")
    body = page[page.find('class="calendarBody"'):]
    entries = []
    for day, cell in CELL_RE.findall(body):
        if not day:
            continue
        d = date(y, m, int(day))
        for sid, cat, tit in ENTRY_RE.findall(cell):
            title = clean(tit)
            entries.append({
                "id": f"sch-{sid}-{d.isoformat()}",
                "detail_id": sid,
                "date": d.isoformat(),
                "category": cat.strip(),
                "kind": kind_of(cat, title),
                "title": title,
                "members": members_in(title),
                "url": f"{BASE}/schedule/detail/{sid}",
            })
    return entries


def collect_schedule(today):
    months = [(today.year, today.month)]
    nxt = (today.replace(day=1) + timedelta(days=32))
    months.append((nxt.year, nxt.month))
    entries = []
    for i, (y, m) in enumerate(months):
        if i:
            polite_sleep()
        entries += fetch_month(y, m)
    return entries, months


def merge_archive(entries, months):
    """過去の予定を state/archive.json に積み上げる。
    取得した月は丸ごと最新の内容に置き換える（中止・削除された予定を消すため）。"""
    archive = load_json("archive.json", [])
    fetched = {f"{y:04d}-{m:02d}" for y, m in months}
    keep = [a for a in archive if a["date"][:7] not in fetched]
    slim = [{k: v for k, v in x.items() if k != "detail_id"} for x in entries]
    merged = sorted(keep + slim, key=lambda x: (x["date"], x["id"]))
    save_json("archive.json", merged)
    return merged


TIME_RE = re.compile(r"【\s*(?:時\s*間|放送時間|配信時間|開演|時刻)\s*】\s*([^<【]+)")
OPEN_RE = re.compile(r"(開場|開演)[^0-9]{0,4}(\d{1,2}[:：]\d{2})")


def detail_time(sid):
    page = fetch(f"{BASE}/schedule/detail/{sid}")
    m = TIME_RE.search(page)
    if m:
        t = clean(m.group(1)).replace("&nbsp;", " ").replace("\xa0", " ")
        t = re.split(r"[※（(]", t)[0].strip()
        return t[:40]
    m = OPEN_RE.findall(page)
    if m:
        return " ".join(f"{a}{b}" for a, b in m[:2])
    return ""


def add_times(entries, today):
    cache = load_json("details.json", {})
    limit = today + timedelta(days=DETAIL_DAYS)
    fetched = 0
    for e in entries:
        d = date.fromisoformat(e["date"])
        sid = e["detail_id"]
        if today <= d <= limit and sid not in cache and fetched < 40:
            try:
                polite_sleep()
                cache[sid] = detail_time(sid)
            except Exception as ex:  # 1件失敗しても全体は止めない
                print("detail failed", sid, ex)
            fetched += 1
        e["time"] = cache.get(sid, "")
    save_json("details.json", cache)


# ---------- メンバーのプロフィール（公式SNSへのリンク） ----------
SNS_LABEL = {"x_twitter": "X", "instagram": "Instagram", "tiktok": "TikTok",
             "showroom": "SHOWROOM", "ab": "ブログ"}


def collect_profiles():
    page = fetch(f"{BASE}/feature/profile")
    members = []
    for block in page.split('<a href="/feature/')[1:]:
        slug = block.split('"', 1)[0]
        m = re.search(r'<p class="name">(.*?)<span class="yomi">(.*?)</span>', block, re.S)
        if not m:
            continue
        name = clean(m.group(1)).replace(" ", "").replace("　", "")
        links = []
        for cls, url in re.findall(r'<li class="([\w_]+)"><a href="([^"]+)"', block.split("</ul>")[0]):
            if cls in SNS_LABEL:
                links.append({"label": SNS_LABEL[cls], "url": url.strip()})
        members.append({"name": name, "yomi": clean(m.group(2)).title(), "slug": slug,
                        "profile": f"{BASE}/feature/{slug}", "links": links})
    return members


# ---------- YouTube ----------
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}


def collect_youtube():
    xml = fetch(f"https://www.youtube.com/feeds/videos.xml?channel_id={YOUTUBE_CHANNEL_ID}")
    root = ET.fromstring(xml)
    items = []
    for e in root.findall("a:entry", NS):
        vid = e.find("yt:videoId", NS).text
        title = e.find("a:title", NS).text or ""
        link = e.find("a:link", NS).get("href")
        pub = e.find("a:published", NS).text
        items.append({
            "id": f"yt-{vid}",
            "source": "YouTube",
            "category": "ショート" if "/shorts/" in link else "動画",
            "date": pub[:10],
            "title": title,
            "members": members_in(title),
            "url": link,
        })
    return items


def main():
    now = now_jst()
    today = now.date()
    results = {}
    for name, fn in [("news", collect_news), ("youtube", collect_youtube)]:
        try:
            results[name] = fn()
        except Exception as ex:
            print(f"{name} failed:", ex)
            results[name] = load_json("data.json", {}).get(name, [])
    try:
        schedule, months = collect_schedule(today)
        add_times(schedule, today)
        merge_archive(schedule, months)
    except Exception as ex:
        print("schedule failed:", ex)
        schedule = load_json("data.json", {}).get("schedule", [])

    # プロフィールは1日1回だけ取り直す
    old = load_json("data.json", {})
    profiles = old.get("profiles", [])
    if not profiles or old.get("profiles_date") != today.isoformat():
        try:
            polite_sleep()
            profiles = collect_profiles() or profiles
        except Exception as ex:
            print("profiles failed:", ex)

    data = {
        "updated_at": now.isoformat(timespec="minutes"),
        "profiles": profiles,
        "profiles_date": today.isoformat() if profiles else "",
        "news": results["news"],
        "youtube": results["youtube"],
        "schedule": schedule,
    }
    save_json("data.json", data)

    # 新着判定
    seen = load_json("seen.json", None)
    first_run = seen is None
    seen = set(seen or [])
    queue = load_json("queue.json", [])
    new_items = [i for i in data["news"] + data["youtube"] if i["id"] not in seen]
    for i in new_items:
        seen.add(i["id"])
        if not first_run:
            queue.append(i)
    save_json("seen.json", sorted(seen))
    save_json("queue.json", queue)
    print(f"news={len(data['news'])} youtube={len(data['youtube'])} "
          f"schedule={len(schedule)} new={len(new_items)} first_run={first_run}")


if __name__ == "__main__":
    main()
