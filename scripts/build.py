"""state/data.json から docs/index.html（公開するページ）を作る。"""
import hashlib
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


def share_html(text, url):
    """X・共有メニュー（インスタ/LINEなど）・リンクコピーのボタン。"""
    intent = ("https://x.com/intent/post?text=" + urllib.parse.quote(text)
              + "&url=" + urllib.parse.quote(url, safe=""))
    return (f'<div class="share" data-text="{e(text)}" data-url="{e(url)}">'
            f'<a class="sh sx" href="{e(intent)}" target="_blank" rel="noopener">𝕏 でシェア</a>'
            f'<button type="button" class="sh sn">インスタ・LINE など</button>'
            f'<button type="button" class="sh sc">リンクをコピー</button></div>')


def today_share_text(data, today, who="イコラブ", tags="#イコラブ #イコールラブ"):
    events = sorted((x for x in data["schedule"] if x["date"] == today.isoformat()),
                    key=lambda x: x.get("time") or "99")
    head = f"今日 {date_label(today)} の{who}"
    if events:
        lines = []
        for x in events[:2]:
            t = split_time(x.get("time"))[0]
            title = re.sub(r"\s*※.*$", "", x["title"])
            lines.append(f"{t + ' ' if t else ''}{title}")
        more = f" ほか{len(events) - 2}件" if len(events) > 2 else ""
        body = "\n".join("・" + l for l in lines) + more
        return f"{head}は{len(events)}件📺\n{body}\n{tags}"
    future = sorted((x for x in data["schedule"] if x["date"] > today.isoformat()),
                    key=lambda x: (x["date"], x.get("time") or "99"))
    if future:
        nx = future[0]
        title = re.sub(r"\s*※.*$", "", nx["title"])
        return (f"{head}は予定なし。次は {date_label(date.fromisoformat(nx['date']))} "
                f"{title}\n{tags}")
    return f"{head}は予定なし\n{tags}"


def today_html(data, today, share=""):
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
    return f'<section class="card today" id="today">{head}{body}{share}</section>'


def schedule_html(data, today, span=SCHEDULE_DAYS):
    days = {}
    for s in data["schedule"]:
        d = date.fromisoformat(s["date"])
        # 今日の分は上の「今日の予定」に出すので、ここは明日から
        if today < d <= today + timedelta(days=span):
            days.setdefault(d, []).append(s)
    if not days:
        return '<p class="empty">この先の予定はまだ発表されていません</p>'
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


def days_html(entries, today):
    """予定のリストを日付ごとに並べた HTML（アーカイブ用）。"""
    days = {}
    for x in entries:
        days.setdefault(date.fromisoformat(x["date"]), []).append(x)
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
        rows.append(
            f'<div class="day"><div class="date"><b>{d.day}</b>'
            f'<span>{d.month}月({"月火水木金土日"[d.weekday()]})</span></div>'
            f'<div>{"".join(evs)}</div></div>')
    return "".join(rows) or '<p class="empty">この月の記録はありません</p>'


def past_html(entries, root, limit=10):
    """メンバーページ用の「最近の出演」。新しい順。"""
    items = sorted(entries, key=lambda x: x["date"], reverse=True)[:limit]
    if not items:
        return '<p class="empty">まだ記録がありません</p>'
    lis = "".join(
        f'<li><span class="pd">{date_label(date.fromisoformat(x["date"]))}<br>{date.fromisoformat(x["date"]).year}</span>'
        f'<a href="{e(x["url"])}" target="_blank" rel="noopener">{e(x["title"])}</a></li>' for x in items)
    return f'<ul>{lis}</ul>'


def news_html(data, now, limit=14):
    items = sorted(data["news"] + data["youtube"], key=lambda x: x["date"], reverse=True)[:limit]
    if not items:
        return '<li class="empty">最近のニュース・動画はありません</li>'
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


def for_member(data, name):
    """そのメンバーの分だけに絞ったデータ。予定はグループでの出演も含める。"""
    d = dict(data)
    d["schedule"] = [x for x in data["schedule"]
                     if name in x["members"] or "グループ" in x["members"]]
    d["news"] = [x for x in data["news"] if name in x["members"]]
    d["youtube"] = [x for x in data["youtube"] if name in x["members"]]
    return d


def next_solo(data, name, today):
    """そのメンバー個人の、今日以降で一番近い予定。"""
    items = sorted((x for x in data["schedule"]
                    if name in x["members"] and x["date"] >= today.isoformat()),
                   key=lambda x: (x["date"], x.get("time") or "99"))
    return items[0] if items else None


def profiles_by_name(data):
    ps = {p["name"]: p for p in data.get("profiles", [])}
    # プロフィールが取れていなくてもページは作れるようにする
    return {m: ps.get(m, {"name": m, "yomi": "", "slug": "", "profile": "", "links": []})
            for m in MEMBERS}


def slug_of(p):
    return p["slug"] or f"m{MEMBERS.index(p['name']) + 1}"


def read_tpl(name):
    with open(os.path.join(ROOT, "scripts", name), encoding="utf-8") as f:
        return f.read()


def fill(tpl, values):
    for k, v in values.items():
        tpl = tpl.replace("{{" + k + "}}", v)
    return tpl


def write_page(rel_path, html_text):
    path = os.path.join(DOCS_DIR, rel_path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html_text)


def main():
    cfg = load_config()
    data = load_json("data.json", None)
    now = now_jst()
    today = now.date()
    updated = datetime.fromisoformat(data["updated_at"])
    site = cfg["site_url"].rstrip("/") + "/"
    title = cfg["site_title"]
    css = read_tpl("style.css")
    adsense_head = ""
    if cfg.get("adsense_client"):
        adsense_head = ('<script async src="https://pagead2.googlesyndication.com/pagead/js/'
                        f'adsbygoogle.js?client={e(cfg["adsense_client"])}" crossorigin="anonymous"></script>')
    layout = read_tpl("layout.html")
    common_vals = {
        "TITLE": e(title), "ADSENSE_HEAD": adsense_head, "YEAR": str(today.year),
        "CSSV": hashlib.md5(css.encode()).hexdigest()[:8],
        "UPDATED": f"{updated.month}/{updated.day} {updated:%H:%M}",
        "X": x_html(cfg), "AD": ad_html(cfg), "SITE": e(site),
        "SITE_SHARE": share_html(
            f"=LOVE（イコールラブ）の今日の予定・出演情報がひと目でわかる非公式ファンサイト「{title}」"
            "\n#イコラブ #イコールラブ", site),
    }

    def page(rel_path, root, page_title, desc, body):
        canonical = site + rel_path.replace("index.html", "")
        # 本文を先に差し込んでから、本文内の {{ROOT}} なども含めて一度に置き換える
        html_text = fill(layout.replace("{{BODY}}", body),
                         {**common_vals, "ROOT": root, "PAGE_TITLE": e(page_title),
                          "DESCRIPTION": e(desc), "CANONICAL": e(canonical)})
        write_page(rel_path, html_text)
        return canonical

    urls = []
    profiles = profiles_by_name(data)

    # トップページ
    chips = "".join(f'<button class="chip" data-m="{e(m)}">{e(m)}</button>'
                    for m in ["グループ"] + MEMBERS)
    body = fill(read_tpl("index_body.html"), {
        "CHIPS": chips,
        "TODAY": today_html(data, today, share_html(today_share_text(data, today), site)),
        "SCHEDULE": schedule_html(data, today), "NEWS": news_html(data, now),
        "RELEASES": releases_html(data, today, cfg)})
    urls.append(page("index.html", "", f"{title}（非公式）｜=LOVE（イコールラブ）のTV・ラジオ・ライブ予定",
                     "=LOVE（イコールラブ）とメンバーの今日の予定、TV・ラジオ・雑誌・ライブの出演情報を"
                     "公式情報から自動でまとめている非公式ファンサイトです。", body))

    # メンバー一覧
    cards = []
    for m in MEMBERS:
        p = profiles[m]
        nx = next_solo(data, m, today)
        if nx:
            d = date.fromisoformat(nx["date"])
            when = "今日" if d == today else date_label(d)
            nx_html = f'<div class="nx"><span>{when}</span>{e(nx["title"])}</div>'
        else:
            nx_html = '<div class="nx none">個人の予定はまだ発表されていません</div>'
        cards.append(f'<a class="mcard" href="{slug_of(p)}/"><b>{e(m)}</b>'
                     f'<small>{e(p["yomi"])}</small>{nx_html}</a>')
    urls.append(page("members/index.html", "../", f"メンバー別の出演予定｜{title}（=LOVE 非公式）",
                     "=LOVE（イコールラブ）メンバー10人それぞれの出演予定・最新ニュースのページ一覧です。",
                     fill(read_tpl("members_index_body.html"), {"CARDS": "".join(cards)})))

    archive = load_json("archive.json", [])
    archive_past = [x for x in archive if x["date"] < today.isoformat()]

    # メンバーごとのページ
    member_tpl = read_tpl("member_body.html")
    for m in MEMBERS:
        p = profiles[m]
        md = for_member(data, m)
        sns = []
        if p["profile"]:
            sns.append(f'<a class="main" href="{e(p["profile"])}" target="_blank" rel="noopener">公式プロフィール</a>')
        sns += [f'<a href="{e(l["url"])}" target="_blank" rel="noopener">{e(l["label"])}</a>'
                for l in p["links"]]
        others = "".join(f'<a href="../{slug_of(profiles[o])}/">{e(o)}</a>'
                         for o in MEMBERS if o != m)
        body = fill(member_tpl, {
            "NAME": e(m), "YOMI": e(p["yomi"]), "SNS": "".join(sns),
            "TODAY": today_html(md, today, share_html(
                today_share_text(md, today, who=m, tags=f"#イコラブ #{m}"),
                f"{site}members/{slug_of(p)}/")),
            "SCHEDULE": schedule_html(md, today, span=45),
            "NEWS": news_html(md, now, limit=20), "RELEASES": releases_html(md, today, cfg),
            "OTHERS": others,
            "PAST": past_html([x for x in archive_past if m in x["members"]], "../../"),
            "PAST_COUNT": str(sum(1 for x in archive_past if m in x["members"]))})
        urls.append(page(f"members/{slug_of(p)}/index.html", "../../",
                         f"{m}の出演予定・スケジュール｜{title}（=LOVE 非公式）",
                         f"=LOVE（イコールラブ）{m}のTV・ラジオ・雑誌・配信の出演予定と最新ニュースを"
                         "公式情報から自動でまとめています（非公式ファンサイト）。", body))

    # 過去の予定（アーカイブ）
    by_month = {}
    for x in archive_past:
        by_month.setdefault(x["date"][:7], []).append(x)
    months = sorted(by_month)
    arc_tpl = read_tpl("archive_body.html")
    chips_html = ('<div class="chips"><button class="chip on" data-m="">全員</button>'
                  + chips + '</div>')
    for i, ym in enumerate(months):
        y, mo = map(int, ym.split("-"))
        prev_l = (f'<a href="../{months[i-1]}/">‹ {int(months[i-1][5:])}月</a>' if i > 0 else "")
        next_l = (f'<a href="../{months[i+1]}/">{int(months[i+1][5:])}月 ›</a>' if i + 1 < len(months) else "")
        nav = f'<div class="monthnav">{prev_l}<span></span>{next_l}</div>'
        body = fill(arc_tpl, {
            "CRUMB": f" › {y}年{mo}月", "HEADING": f"{y}年{mo}月の出演・イベント記録",
            "SUB": f"=LOVE（イコールラブ）とメンバーの{y}年{mo}月の予定 {len(by_month[ym])}件",
            "CHIPS": chips_html + share_html(
                f"{y}年{mo}月の=LOVE 出演・イベント記録（{len(by_month[ym])}件）\n#イコラブ",
                f"{site}archive/{ym}/"),
            "MONTHNAV": nav, "LIST": days_html(by_month[ym], today)})
        urls.append(page(f"archive/{ym}/index.html", "../../",
                         f"{y}年{mo}月の=LOVE 出演・イベント記録｜{title}（非公式）",
                         f"=LOVE（イコールラブ）とメンバーの{y}年{mo}月のTV・ラジオ・雑誌・ライブなどの"
                         f"出演記録 {len(by_month[ym])}件をまとめています。", body))
    years = {}
    for ym in months:
        years.setdefault(ym[:4], []).append(ym)
    blocks = []
    for y in sorted(years, reverse=True):
        links = "".join(f'<a href="{ym}/">{int(ym[5:])}月<small>{len(by_month[ym])}件</small></a>'
                        for ym in sorted(years[y], reverse=True))
        blocks.append(f'<div class="year"><h2>{y}年</h2><div class="months">{links}</div></div>')
    body = fill(arc_tpl, {
        "CRUMB": "", "HEADING": "過去の予定（アーカイブ）",
        "SUB": f"公式スケジュールに載った予定を月ごとに残しています（{months[0][:4]}年〜・全{len(archive_past)}件）"
               if months else "まだ記録がありません",
        "CHIPS": "", "MONTHNAV": "", "LIST": "".join(blocks)})
    body = body.replace('<div class="card" id="archive">', '<div id="archive">')
    urls.append(page("archive/index.html", "../", f"過去の予定（アーカイブ）｜{title}（=LOVE 非公式）",
                     "=LOVE（イコールラブ）とメンバーの過去の出演・イベントを月ごとにまとめたアーカイブです。",
                     body))

    # CSS・検索エンジン向けファイル
    write_page("style.css", css)
    write_page("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n'
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
               + "".join(f"<url><loc>{e(u)}</loc><lastmod>{today.isoformat()}</lastmod></url>\n"
                         for u in urls) + "</urlset>\n")
    write_page("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {site}sitemap.xml\n")
    # 画像（シェア用カード・アイコン）
    for name in ("ogp.png", "apple-touch-icon.png"):
        src = os.path.join(ROOT, "scripts", "assets", name)
        with open(src, "rb") as fi, open(os.path.join(DOCS_DIR, name), "wb") as fo:
            fo.write(fi.read())
    # GitHub Pages で Jekyll 処理をさせない
    open(os.path.join(DOCS_DIR, ".nojekyll"), "w").close()
    print(f"built {len(urls)} pages")


if __name__ == "__main__":
    main()
