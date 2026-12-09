"""3グループ（=LOVE・≠ME・≒JOY）の公式サイト（ニュース・スケジュール・プロフィール）と
公式YouTubeから情報を集めて state/ に保存する。

新しく見つかったニュース・動画は state/queue.json に積み、post_x.py が投稿する。
あるグループを初めて取得したときは、既存の情報を「既読」にするだけで投稿キューには積まない。
"""
import html
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta

from common import (GROUPS, fetch, load_json, now_jst, polite_sleep, roster,
                    save_json, tag_item)

DETAIL_DAYS = 14   # 今日から何日先までの予定は詳細ページから時間を取るか
DETAIL_MAX = 30    # 1グループ・1回の実行で取りに行く詳細ページの上限


def clean(s):
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).replace("\xa0", " ").strip()


# ---------- メンバーのプロフィール（公式SNSへのリンク） ----------
SNS_LABEL = {"x_twitter": "X", "instagram": "Instagram", "tiktok": "TikTok",
             "showroom": "SHOWROOM", "ab": "ブログ"}


def collect_profiles(g):
    page = fetch(f"{g['base']}/feature/profile")
    members = []
    for block in page.split('<a href="/feature/')[1:]:
        path = block.split('"', 1)[0]
        if not path or path == "profile":
            continue
        block = block.split("</li>\n</ul>")[0]
        m = (re.search(r'<p class="name">\s*([^<]+)', block)
             or re.search(r'<div class="nameWrap">\s*<span>([^<]+)', block))
        y = re.search(r'class="yomi[^"]*">\s*([^<]+)', block)
        if not m:
            continue
        name = clean(m.group(1)).replace(" ", "").replace("　", "")
        links = []
        sns_part = block.split('class="snsList"', 1)[-1].split("</ul>")[0]
        for cls, url in re.findall(r'<li class="([\w_]+)"><a href="([^"]+)"', sns_part):
            if cls in SNS_LABEL:
                links.append({"label": SNS_LABEL[cls], "url": url.strip()})
        slug = re.sub(r"^profile_", "", path)
        members.append({"name": name, "yomi": clean(y.group(1)).title() if y else "",
                        "slug": slug, "group": g["key"],
                        "profile": f"{g['base']}/feature/{path}", "links": links})
    return members


# ---------- ニュース ----------
NEWS_BLOCK_RE = re.compile(r'<a href="/news/detail/(\d+)"(.*?)</a>', re.S)


def collect_news(g, members):
    page = fetch(g["base"] + g["news_path"])
    items = []
    for nid, block in NEWS_BLOCK_RE.findall(page):
        d = re.search(r"(\d{4})\.(\d{2})\.(\d{2})", block)
        cat = re.search(r'<span class="cat\d+">([^<]*)</span>', block)
        tit = re.search(r'<p class="tit">(.*?)</p>', block, re.S)
        if not (d and tit):
            continue
        title = clean(tit.group(1))
        mem, groups = tag_item(title, g["key"], members)
        items.append({
            "id": f"{g['key']}-news-{nid}", "src": g["key"], "source": "公式サイト",
            "category": clean(cat.group(1)) if cat else "",
            "date": "-".join(d.groups()), "title": title,
            "members": mem, "groups": groups,
            "url": f"{g['base']}/news/detail/{nid}",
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
    if "掲載" in title or re.search(r"(出版|社「|館「|FLASH|BUBKA|週刊|月刊|号」|号』|KADOKAWA|ナタリー」)", title):
        return "magazine"
    if re.search(r"(ラジオ|放送「|FM|AM|NACK5|ニッポン放送|文化放送|ラジオ日本|bayfm|J-WAVE|ステーション」)", title):
        return "radio"
    if re.search(r"(YouTube|配信|ABEMA|FOD|Hulu|TVer|SHOWROOM|ニコニコ|Lemino|Netflix|TELASA|Artistspoken|U-NEXT|Prime Video)", title):
        return "stream"
    return "tv"


def fetch_month(g, y, m, members):
    """公式カレンダー1か月分の予定。"""
    page = fetch(f"{g['base']}/schedule/calender/{y}/{m}/")
    body = page[page.find('class="calendarBody"'):]
    entries = []
    for day, cell in CELL_RE.findall(body):
        if not day:
            continue
        d = date(y, m, int(day))
        for sid, cat, tit in ENTRY_RE.findall(cell):
            title = clean(tit)
            mem, groups = tag_item(title, g["key"], members)
            entries.append({
                "id": f"{g['key']}-sch-{sid}-{d.isoformat()}",
                "detail_id": sid, "src": g["key"],
                "date": d.isoformat(),
                "category": cat.strip(),
                "kind": kind_of(cat, title),
                "title": title,
                "members": mem, "groups": groups,
                "url": f"{g['base']}/schedule/detail/{sid}",
            })
    return entries


TIME_RE = re.compile(r"【\s*(?:時\s*間|放送時間|配信時間|開演|時刻)\s*】\s*([^<【]+)")
OPEN_RE = re.compile(r"(開場|開演)[^0-9]{0,4}(\d{1,2}[:：]\d{2})")


def detail_time(g, sid):
    page = fetch(f"{g['base']}/schedule/detail/{sid}")
    m = TIME_RE.search(page)
    if m:
        t = clean(m.group(1)).replace("&nbsp;", " ")
        t = re.split(r"[※（(]", t)[0].strip()
        return t[:40]
    m = OPEN_RE.findall(page)
    if m:
        return " ".join(f"{a}{b}" for a, b in m[:2])
    return ""


def add_times(g, entries, today, cache):
    limit = today + timedelta(days=DETAIL_DAYS)
    fetched = 0
    for x in entries:
        d = date.fromisoformat(x["date"])
        key = f"{g['key']}:{x['detail_id']}"
        if today <= d <= limit and key not in cache and fetched < DETAIL_MAX:
            try:
                polite_sleep()
                cache[key] = detail_time(g, x["detail_id"])
            except Exception as ex:  # 1件失敗しても全体は止めない
                print("detail failed", key, ex)
            fetched += 1
        x["time"] = cache.get(key, "")


def merge_archive(entries, group_months):
    """過去の予定を state/archive.json に積み上げる。
    取得した（グループ, 月）は丸ごと最新の内容に置き換える（中止・削除された予定を消すため）。"""
    archive = load_json("archive.json", [])
    fetched = {(gk, f"{y:04d}-{m:02d}") for gk, y, m in group_months}
    keep = [a for a in archive if (a.get("src", "equal-love"), a["date"][:7]) not in fetched]
    slim = [{k: v for k, v in x.items() if k != "detail_id"} for x in entries]
    merged = sorted(keep + slim, key=lambda x: (x["date"], x["id"]))
    save_json("archive.json", merged)
    return merged


def migrate_archive(members):
    """=LOVE だけだった頃の形式のアーカイブを、3グループ対応の形式に直す（1回だけ効く）。"""
    archive = load_json("archive.json", [])
    if not archive or all("src" in a for a in archive):
        return
    for a in archive:
        if "src" not in a:
            a["src"] = "equal-love"
            if not a["id"].startswith("equal-love-"):
                a["id"] = "equal-love-" + a["id"]
            a["members"], a["groups"] = tag_item(a["title"], "equal-love", members)
    save_json("archive.json", sorted(archive, key=lambda x: (x["date"], x["id"])))


# ---------- YouTube ----------
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}


def collect_youtube(g, members):
    xml = fetch(f"https://www.youtube.com/feeds/videos.xml?channel_id={g['youtube']}")
    root = ET.fromstring(xml)
    items = []
    for x in root.findall("a:entry", NS):
        vid = x.find("yt:videoId", NS).text
        title = x.find("a:title", NS).text or ""
        link = x.find("a:link", NS).get("href")
        pub = x.find("a:published", NS).text
        mem, groups = tag_item(title, g["key"], members)
        items.append({
            "id": f"{g['key']}-yt-{vid}", "src": g["key"], "source": "YouTube",
            "category": "ショート" if "/shorts/" in link else "動画",
            "date": pub[:10], "title": title,
            "members": mem, "groups": groups, "url": link,
        })
    return items


def main():
    now = now_jst()
    today = now.date()
    old = load_json("data.json", {})

    # プロフィール（メンバー名簿）は1日1回だけ取り直す
    profiles = [p for p in old.get("profiles", []) if "group" in p]
    have = {p["group"] for p in profiles}
    if old.get("profiles_date") != today.isoformat() or len(have) < len(GROUPS):
        fresh = []
        for g in GROUPS:
            try:
                polite_sleep()
                fresh += collect_profiles(g)
            except Exception as ex:
                print(g["key"], "profiles failed:", ex)
                fresh += [p for p in profiles if p["group"] == g["key"]]
        profiles = fresh or profiles
    members = roster(profiles)
    migrate_archive(members)

    news, youtube, schedule, months = [], [], [], []
    cache = load_json("details.json", {})
    # 古い形式（=LOVE の番号だけ）のキャッシュを引き継ぐ
    cache = {(k if ":" in k else f"equal-love:{k}"): v for k, v in cache.items()}
    nxt = today.replace(day=1) + timedelta(days=32)
    for g in GROUPS:
        try:
            polite_sleep()
            news += collect_news(g, members)
        except Exception as ex:
            print(g["key"], "news failed:", ex)
            news += [x for x in old.get("news", []) if x.get("src") == g["key"]]
        try:
            youtube += collect_youtube(g, members)
        except Exception as ex:
            print(g["key"], "youtube failed:", ex)
            youtube += [x for x in old.get("youtube", []) if x.get("src") == g["key"]]
        try:
            got, got_months = [], []
            for y, m in [(today.year, today.month), (nxt.year, nxt.month)]:
                polite_sleep()
                got += fetch_month(g, y, m, members)
                got_months.append((g["key"], y, m))
            add_times(g, got, today, cache)
            schedule += got
            months += got_months
        except Exception as ex:
            print(g["key"], "schedule failed:", ex)
            schedule += [x for x in old.get("schedule", []) if x.get("src") == g["key"]]
    save_json("details.json", cache)
    if months:
        fetched = {(gk, y, m) for gk, y, m in months}
        merge_archive([x for x in schedule
                       if (x["src"], int(x["date"][:4]), int(x["date"][5:7])) in fetched], months)

    data = {
        "updated_at": now.isoformat(timespec="minutes"),
        "profiles": profiles,
        "profiles_date": today.isoformat() if profiles else "",
        "news": news, "youtube": youtube, "schedule": schedule,
    }
    save_json("data.json", data)

    # 新着判定（グループごとに、初めて取得したときは投稿しない）
    seen = set(load_json("seen.json", []) or [])
    queue = load_json("queue.json", [])
    new_items = [i for i in news + youtube if i["id"] not in seen]
    first_groups = {g["key"] for g in GROUPS
                    if not any(s.startswith(g["key"] + "-") for s in seen)}
    for i in new_items:
        seen.add(i["id"])
        if i["src"] not in first_groups:
            queue.append(i)
    save_json("seen.json", sorted(seen))
    save_json("queue.json", queue)
    print(f"profiles={len(profiles)} news={len(news)} youtube={len(youtube)} "
          f"schedule={len(schedule)} new={len(new_items)} first={sorted(first_groups)}")


if __name__ == "__main__":
    main()
