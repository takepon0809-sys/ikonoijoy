"""state/data.json から docs/index.html（公開するページ）を作る。"""
import html
import json
import os
import re
import urllib.parse
from datetime import date, datetime, timedelta

from common import DOCS_DIR, MEMBERS, ROOT, date_label, load_json, now_jst

SCHEDULE_DAYS = 14
KIND_LABEL = {"tv": "TV", "radio": "ラジオ", "magazine": "雑誌", "live": "ライブ",
              "stream": "配信", "release": "発売"}

e = html.escape


def load_config():
    with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
        return json.load(f)


def member_attr(members):
    return e(" ".join(members))


def member_text(members):
    return "・".join(members)


# ---------- アフィリエイト ----------
def product_query(title):
    """商品を検索するための語句。「」の中身があればそれを使う。"""
    m = re.search(r"[「『](.+?)[」』]", title)
    core = m.group(1) if m else re.sub(r"【[^】]*】", "", title)
    core = re.sub(r"※.*$", "", core).strip()
    names = [x for x in MEMBERS if x in title.replace(" ", "")]
    q = core
    if "LOVE" not in q:
        q = "=LOVE " + q
    if names and "掲載" in title:
        magazine = re.search(r"[「『](.+?)[」』]", title)
        q = f"{magazine.group(1) if magazine else core} {names[0]}"
    return q[:60]


def shop_links(title, cfg):
    q = product_query(title)
    amazon = "https://www.amazon.co.jp/s?k=" + urllib.parse.quote(q)
    if cfg.get("amazon_associate_tag"):
        amazon += "&tag=" + urllib.parse.quote(cfg["amazon_associate_tag"])
    rakuten = "https://search.rakuten.co.jp/search/mall/" + urllib.parse.quote(q) + "/"
    if cfg.get("rakuten_affiliate_id"):
        rakuten = (f"https://hb.afl.rakuten.co.jp/hgc/{cfg['rakuten_affiliate_id']}/?pc="
                   + urllib.parse.quote(rakuten, safe=""))
    rel = 'rel="sponsored noopener" target="_blank"'
    return (f'<a class="btn amz" href="{e(amazon)}" {rel}>Amazon</a>'
            f'<a class="btn rkt" href="{e(rakuten)}" {rel}>楽天</a>')


def release_items(data, today):
    """発売・掲載情報。スケジュールの今後の分と、最近のニュースから拾う。"""
    out, seen = [], set()
    for s in data["schedule"]:
        d = date.fromisoformat(s["date"])
        if d >= today and s["kind"] in ("release", "magazine"):
            out.append((d, s["title"], s["members"], s["url"]))
    for n in data["news"]:
        if n["category"] == "リリース" or "【掲載情報】" in n["title"] or "発売" in n["title"]:
            d = date.fromisoformat(n["date"])
            if d >= today - timedelta(days=14):
                out.append((d, n["title"], n["members"], n["url"]))
    result = []
    for d, t, m, u in sorted(out, key=lambda x: x[0]):
        key = product_query(t)
        if key in seen or re.search(r"(生写真|FC限定|会場限定|オフィシャルショップ)", t):
            continue
        seen.add(key)
        result.append((d, t, m, u))
    return result[:6]


# ---------- 各ブロック ----------
def split_time(t):
    """「19:00～19:50」→ ("19:00", "〜19:50")。時間が無ければ ("", "")。"""
    t = (t or "").strip()
    m = re.match(r"(\d{1,2}[:：]\d{2})\s*(.*)", t)
    if m:
        rest = m.group(2).replace("～", "〜").strip()
        return m.group(1).replace("：", ":"), "" if rest in ("〜", "~", "-") else rest
    return "", t


def today_html(data, today):
    """ページ最上部の「今日の予定」。無い日は次の予定を案内する。"""
    by_day = {}
    for s in data["schedule"]:
        d = date.fromisoformat(s["date"])
        if d >= today:
            by_day.setdefault(d, []).append(s)
    head = (f'<div class="today-head"><span class="today-label">TODAY</span>'
            f'<b>{today.month}/{today.day}</b>'
            f'<span class="wd">({"月火水木金土日"[today.weekday()]})</span></div>')
    events = sorted(by_day.get(today, []), key=lambda x: x.get("time") or "99")
    if events:
        rows = []
        for s in events:
            start, rest = split_time(s.get("time"))
            meta = [x for x in (rest, member_text(s["members"])) if x]
            rows.append(
                f'<a class="tev" href="{e(s["url"])}" target="_blank" rel="noopener" '
                f'data-members="{member_attr(s["members"])}">'
                f'<span class="ttime">{e(start) if start else "終日"}</span>'
                f'<div><span class="tag {s["kind"]}">{KIND_LABEL[s["kind"]]}</span>'
                f'<div class="t">{e(s["title"])}</div>'
                f'<div class="m">{e(" ／ ".join(meta))}</div></div></a>')
        body = (f'<p class="today-count">今日は <b>{len(events)}件</b> の予定があります</p>'
                + "".join(rows)
                + '<p class="today-none-filter hidden">このメンバーの今日の予定はありません</p>')
    else:
        future = [d for d in sorted(by_day) if d > today]
        if future:
            nd = future[0]
            diff = (nd - today).days
            when = "明日" if diff == 1 else f"{diff}日後"
            nxt = sorted(by_day[nd], key=lambda x: x.get("time") or "99")[:3]
            items = "".join(
                f'<li><a href="{e(s["url"])}" target="_blank" rel="noopener">'
                f'{e(split_time(s.get("time"))[0] + " " if split_time(s.get("time"))[0] else "")}'
                f'{e(s["title"])}</a></li>' for s in nxt)
            more = f'<li class="more">ほか{len(by_day[nd]) - 3}件</li>' if len(by_day[nd]) > 3 else ""
            body = (f'<p class="today-empty">今日の予定はありません</p>'
                    f'<div class="next"><p class="next-label">次の予定は <b>{when}</b> '
                    f'{nd.month}/{nd.day}({"月火水木金土日"[nd.weekday()]})</p>'
                    f'<ul>{items}{more}</ul></div>')
        else:
            body = '<p class="today-empty">今日の予定はありません</p>'
    return f'<section class="card today" id="today">{head}{body}</section>'


def schedule_html(data, today):
    days = {}
    for s in data["schedule"]:
        d = date.fromisoformat(s["date"])
        # 今日の分は上の「今日の予定」に出すので、ここは明日から
        if today < d <= today + timedelta(days=SCHEDULE_DAYS):
            days.setdefault(d, []).append(s)
    if not days:
        return '<p class="empty">この先2週間の予定はまだ発表されていません</p>'
    rows = []
    for d in sorted(days):
        evs = []
        for s in sorted(days[d], key=lambda x: x.get("time") or "99"):
            meta = [x for x in (s.get("time", ""), member_text(s["members"])) if x]
            evs.append(
                f'<a class="ev" href="{e(s["url"])}" target="_blank" rel="noopener" '
                f'data-members="{member_attr(s["members"])}">'
                f'<span class="tag {s["kind"]}">{KIND_LABEL[s["kind"]]}</span>'
                f'<div><div class="t">{e(s["title"])}</div>'
                f'<div class="m">{e(" ／ ".join(meta))}</div></div></a>')
        is_today = d == today
        label = "今日" if is_today else ("明日" if d == today + timedelta(days=1) else "")
        rows.append(
            f'<div class="day"><div class="date{" today" if is_today else ""}">'
            f'<b>{d.day}</b><span>{d.month}月({"月火水木金土日"[d.weekday()]})'
            f'{"<br>" + label if label else ""}</span></div><div>{"".join(evs)}</div></div>')
    return "".join(rows)


def news_html(data, now):
    items = sorted(data["news"] + data["youtube"], key=lambda x: x["date"], reverse=True)[:14]
    out = []
    recent = (now.date() - timedelta(days=2)).isoformat()
    for n in items:
        d = date.fromisoformat(n["date"])
        new = '<span class="new">NEW</span>' if n["date"] >= recent else ""
        out.append(
            f'<li data-members="{member_attr(n["members"])}"><span class="src">{e(n["source"])}'
            f'<br><small>{d.month}/{d.day}</small></span>'
            f'<a href="{e(n["url"])}" target="_blank" rel="noopener">{e(n["title"])}</a>{new}</li>')
    return "".join(out)


def releases_html(data, today, cfg):
    items = release_items(data, today)
    if not items:
        return ""
    rows = []
    for d, t, m, u in items:
        rows.append(
            f'<div class="item" data-members="{member_attr(m)}"><div>'
            f'<a class="t" href="{e(u)}" target="_blank" rel="noopener">{e(t)}</a>'
            f'<div class="m">{date_label(d)}</div>'
            f'<div class="btns">{shop_links(t, cfg)}</div></div></div>')
    return ('<div class="card"><h2><span class="dot" style="background:var(--amber)"></span>'
            '発売・掲載情報 <span class="pr">PR</span></h2>' + "".join(rows) + "</div>")


def x_html(cfg):
    if not cfg.get("x_account"):
        return ""
    acc = e(cfg["x_account"].lstrip("@"))
    return (f'<div class="card x-cta"><h2>新着を X で速報中</h2>'
            f'<p>更新があると自動でポストします（自動投稿アカウント）</p>'
            f'<a class="follow" href="https://x.com/{acc}" target="_blank" rel="noopener">'
            f'@{acc} をフォロー</a></div>')


def ad_html(cfg):
    if not cfg.get("adsense_client"):
        return ""
    return ('<div class="ad"><ins class="adsbygoogle" style="display:block" '
            f'data-ad-client="{e(cfg["adsense_client"])}" data-ad-format="auto" '
            'data-full-width-responsive="true"></ins>'
            '<script>(adsbygoogle=window.adsbygoogle||[]).push({});</script></div>')


def main():
    cfg = load_config()
    data = load_json("data.json", None)
    now = now_jst()
    today = now.date()
    updated = datetime.fromisoformat(data["updated_at"])
    chips = "".join(f'<button class="chip" data-m="{e(m)}">{e(m)}</button>'
                    for m in ["グループ"] + MEMBERS)
    adsense_head = ""
    if cfg.get("adsense_client"):
        adsense_head = ('<script async src="https://pagead2.googlesyndication.com/pagead/js/'
                        f'adsbygoogle.js?client={e(cfg["adsense_client"])}" crossorigin="anonymous"></script>')
    with open(os.path.join(ROOT, "scripts", "template.html"), encoding="utf-8") as f:
        tpl = f.read()
    page = (tpl
            .replace("{{TITLE}}", e(cfg["site_title"]))
            .replace("{{SITE_URL}}", e(cfg["site_url"]))
            .replace("{{ADSENSE_HEAD}}", adsense_head)
            .replace("{{UPDATED}}", f"{updated.month}/{updated.day} {updated:%H:%M}")
            .replace("{{CHIPS}}", chips)
            .replace("{{TODAY}}", today_html(data, today))
            .replace("{{SCHEDULE}}", schedule_html(data, today))
            .replace("{{NEWS}}", news_html(data, now))
            .replace("{{RELEASES}}", releases_html(data, today, cfg))
            .replace("{{X}}", x_html(cfg))
            .replace("{{AD}}", ad_html(cfg))
            .replace("{{YEAR}}", str(today.year)))
    os.makedirs(DOCS_DIR, exist_ok=True)
    with open(os.path.join(DOCS_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    # GitHub Pages で Jekyll 処理をさせない
    open(os.path.join(DOCS_DIR, ".nojekyll"), "w").close()
    print("built docs/index.html")


if __name__ == "__main__":
    main()
