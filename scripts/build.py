"""state/ のデータから docs/（公開するページ）を作る。

作るページ:
  /                     3グループまとめ（今日・これから・ニュース）
  /<グループ>/           グループ別（equal-love / not-equal-me / nearly-equal-joy）
  /members/             メンバー一覧（グループごと）
  /members/<slug>/      メンバー別
  /archive/             過去の予定（月一覧）
  /archive/YYYY-MM/     月ごとの過去の予定
"""
import hashlib
import html
import json
import os
import re
import urllib.parse
from datetime import date, datetime, timedelta

from common import (ALL_TAGS, DOCS_DIR, GROUP, GROUP_KEYS, GROUPS, ROOT, WEEKDAYS,
                    date_label, load_json, norm_title, now_jst)

SCHEDULE_DAYS = 14
KIND_LABEL = {"tv": "TV", "radio": "ラジオ", "magazine": "雑誌", "live": "ライブ",
              "stream": "配信", "release": "発売"}
MEMBERS_OF = {}   # {グループkey: [名前]}（main で設定）

e = html.escape


def load_config():
    with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
        return json.load(f)


# ---------- データの下ごしらえ ----------
def merge_dupes(items):
    """グループをまたいで同じ予定が載っているものを1件にまとめる。"""
    out, index = [], {}
    for x in items:
        key = (x["date"], split_time(x.get("time"))[0], norm_title(x["title"]))
        if key in index:
            y = index[key]
            y["groups"] = [k for k in GROUP_KEYS if k in set(y["groups"]) | set(x["groups"])]
            y["members"] = y["members"] + [m for m in x["members"] if m not in y["members"]]
            continue
        x = dict(x)
        index[key] = x
        out.append(x)
    return out


def in_group(x, gk):
    return gk in x["groups"]


def for_member(x, name, gk):
    """メンバー個人の出演か、そのグループ全体（そのグループの個人名が無い）出演か。"""
    if name in x["members"]:
        return True
    return gk in x["groups"] and not any(m in x["members"] for m in MEMBERS_OF.get(gk, []))


def attrs(x):
    return (f'data-groups="{e(" ".join(x["groups"]))}" '
            f'data-members="{e(" ".join(x["members"]))}"')


def who_text(x):
    if x["members"]:
        return "・".join(x["members"])
    return "・".join(GROUP[k]["name"] for k in x["groups"])


def badges(x, show):
    if not show:
        return ""
    return "".join(f'<span class="gb gb-{k}">{e(GROUP[k]["name"])}</span>' for k in x["groups"])


def split_time(t):
    """「19:00～19:50」→ ("19:00", "〜19:50")。時間が無ければ ("", "")。"""
    t = (t or "").strip()
    m = re.match(r"(\d{1,2}[:：]\d{2})\s*(.*)", t)
    if m:
        rest = m.group(2).replace("～", "〜").strip()
        return m.group(1).replace("：", ":"), "" if rest in ("〜", "~", "-") else rest
    return "", t


def by_time(x):
    return x.get("time") or "99"


# ---------- アフィリエイト ----------
def product_query(x):
    """商品を検索するための語句。「」の中身があればそれを使う。"""
    title = x["title"]
    m = re.search(r"[「『](.+?)[」』]", title)
    core = m.group(1) if m else re.sub(r"【[^】]*】", "", title)
    core = re.sub(r"※.*$", "", core).strip()
    if x["members"] and "掲載" in title:
        return f"{core} {x['members'][0]}"[:60]
    if not any(GROUP[k]["name"][1:] in core for k in x["groups"]):
        core = f'{GROUP[x["groups"][0]]["name"]} {core}'
    return core[:60]


def shop_links(x, cfg):
    q = product_query(x)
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


def release_items(schedule, news, today):
    """発売・掲載情報。スケジュールの今後の分と、最近のニュースから拾う。"""
    out = []
    for s in schedule:
        if s["date"] >= today.isoformat() and s["kind"] in ("release", "magazine"):
            out.append(s)
    for n in news:
        if n.get("category") == "リリース" or "【掲載情報】" in n["title"] or "発売" in n["title"]:
            if n["date"] >= (today - timedelta(days=14)).isoformat():
                out.append(n)
    result, seen = [], set()
    for x in sorted(out, key=lambda x: x["date"]):
        key = product_query(x)
        if key in seen or re.search(r"(生写真|FC限定|会場限定|オフィシャルショップ|振替|返品)", x["title"]):
            continue
        seen.add(key)
        result.append(x)
    return result[:8]


# ---------- 各ブロック ----------
def share_html(text, url):
    """X・共有メニュー（インスタ/LINEなど）・リンクコピーのボタン。"""
    intent = ("https://x.com/intent/post?text=" + urllib.parse.quote(text)
              + "&url=" + urllib.parse.quote(url, safe=""))
    return (f'<div class="share" data-text="{e(text)}" data-url="{e(url)}">'
            f'<a class="sh sx" href="{e(intent)}" target="_blank" rel="noopener">𝕏 でシェア</a>'
            f'<button type="button" class="sh sn">インスタ・LINE など</button>'
            f'<button type="button" class="sh sc">リンクをコピー</button></div>')


def today_share_text(schedule, today, who, tags):
    events = sorted((x for x in schedule if x["date"] == today.isoformat()), key=by_time)
    head = f"今日 {date_label(today)} の{who}"
    if events:
        lines = []
        for x in events[:2]:
            t = split_time(x.get("time"))[0]
            title = re.sub(r"\s*※.*$", "", x["title"])
            lines.append(f"{t + ' ' if t else ''}{title}")
        more = f" ほか{len(events) - 2}件" if len(events) > 2 else ""
        return f"{head}は{len(events)}件📺\n" + "\n".join("・" + l for l in lines) + f"{more}\n{tags}"
    future = sorted((x for x in schedule if x["date"] > today.isoformat()),
                    key=lambda x: (x["date"], by_time(x)))
    if future:
        nx = future[0]
        title = re.sub(r"\s*※.*$", "", nx["title"])
        return (f"{head}は予定なし。次は {date_label(date.fromisoformat(nx['date']))} "
                f"{title}\n{tags}")
    return f"{head}は予定なし\n{tags}"


def today_html(schedule, today, show_groups, share=""):
    """ページ最上部の「今日の予定」。無い日は次の予定を案内する。"""
    by_day = {}
    for s in schedule:
        d = date.fromisoformat(s["date"])
        if d >= today:
            by_day.setdefault(d, []).append(s)
    head = (f'<div class="today-head"><span class="today-label">TODAY</span>'
            f'<b>{today.month}/{today.day}</b>'
            f'<span class="wd">({WEEKDAYS[today.weekday()]})</span></div>')
    events = sorted(by_day.get(today, []), key=by_time)
    if events:
        rows = []
        for s in events:
            start, rest = split_time(s.get("time"))
            meta = [x for x in (rest, who_text(s)) if x]
            rows.append(
                f'<a class="tev" href="{e(s["url"])}" target="_blank" rel="noopener" {attrs(s)}>'
                f'<span class="ttime">{e(start) if start else "終日"}</span>'
                f'<div>{badges(s, show_groups)}<span class="tag {s["kind"]}">{KIND_LABEL[s["kind"]]}</span>'
                f'<div class="t">{e(s["title"])}</div>'
                f'<div class="m">{e(" ／ ".join(meta))}</div></div></a>')
        body = (f'<p class="today-count">今日は <b>{len(events)}件</b> の予定があります</p>'
                + "".join(rows)
                + '<p class="today-none-filter hidden">選んだ条件の今日の予定はありません</p>')
    else:
        future = [d for d in sorted(by_day) if d > today]
        if future:
            nd = future[0]
            diff = (nd - today).days
            when = "明日" if diff == 1 else f"{diff}日後"
            nxt = sorted(by_day[nd], key=by_time)
            items = []
            for s in nxt[:3]:
                t = split_time(s.get("time"))[0]
                items.append(f'<li><a href="{e(s["url"])}" target="_blank" rel="noopener">'
                             f'{badges(s, show_groups)}{e(t + " " if t else "")}{e(s["title"])}</a></li>')
            more = f'<li class="more">ほか{len(nxt) - 3}件</li>' if len(nxt) > 3 else ""
            body = (f'<p class="today-empty">今日の予定はありません</p>'
                    f'<div class="next"><p class="next-label">次の予定は <b>{when}</b> '
                    f'{nd.month}/{nd.day}({WEEKDAYS[nd.weekday()]})</p>'
                    f'<ul>{"".join(items)}{more}</ul></div>')
        else:
            body = '<p class="today-empty">今日の予定はありません</p>'
    return f'<section class="card today" id="today">{head}{body}{share}</section>'


def ev_html(s, show_groups):
    meta = [x for x in (s.get("time", ""), who_text(s)) if x]
    return (f'<a class="ev" href="{e(s["url"])}" target="_blank" rel="noopener" {attrs(s)}>'
            f'<span class="tag {s["kind"]}">{KIND_LABEL[s["kind"]]}</span>'
            f'<div>{badges(s, show_groups)}<div class="t">{e(s["title"])}</div>'
            f'<div class="m">{e(" ／ ".join(meta))}</div></div></a>')


def days_html(entries, today, show_groups, future=True):
    days = {}
    for x in entries:
        days.setdefault(date.fromisoformat(x["date"]), []).append(x)
    rows = []
    for d in sorted(days):
        evs = "".join(ev_html(s, show_groups) for s in sorted(days[d], key=by_time))
        label = "明日" if future and d == today + timedelta(days=1) else ""
        rows.append(
            f'<div class="day"><div class="date"><b>{d.day}</b>'
            f'<span>{d.month}月({WEEKDAYS[d.weekday()]})'
            f'{"<br>" + label if label else ""}</span></div><div>{evs}</div></div>')
    return "".join(rows)


def schedule_html(schedule, today, show_groups, span=SCHEDULE_DAYS):
    items = [s for s in schedule
             if today < date.fromisoformat(s["date"]) <= today + timedelta(days=span)]
    return days_html(items, today, show_groups) or '<p class="empty">この先の予定はまだ発表されていません</p>'


def news_html(items, now, show_groups, limit=20):
    items = sorted(items, key=lambda x: x["date"], reverse=True)[:limit]
    if not items:
        return '<li class="empty">最近のニュース・動画はありません</li>'
    recent = (now.date() - timedelta(days=2)).isoformat()
    out = []
    for n in items:
        d = date.fromisoformat(n["date"])
        new = '<span class="new">NEW</span>' if n["date"] >= recent else ""
        out.append(
            f'<li {attrs(n)}><span class="src">{e(n["source"])}'
            f'<br><small>{d.month}/{d.day}</small></span>'
            f'<div>{badges(n, show_groups)}<a href="{e(n["url"])}" target="_blank" rel="noopener">'
            f'{e(n["title"])}</a></div>{new}</li>')
    return "".join(out)


def releases_html(schedule, news, today, cfg, show_groups):
    items = release_items(schedule, news, today)
    if not items:
        return ""
    rows = []
    for x in items:
        rows.append(
            f'<div class="item" {attrs(x)}><div>{badges(x, show_groups)}'
            f'<a class="t" href="{e(x["url"])}" target="_blank" rel="noopener">{e(x["title"])}</a>'
            f'<div class="m">{date_label(date.fromisoformat(x["date"]))}</div>'
            f'<div class="btns">{shop_links(x, cfg)}</div></div></div>')
    return ('<div class="card"><h2><span class="dot"></span>'
            '発売・掲載情報 <span class="pr">PR</span></h2>' + "".join(rows) + "</div>")


def official_html(keys):
    out = []
    for k in keys:
        g = GROUP[k]
        prefix = f'<b class="gb gb-{k}">{e(g["name"])}</b>' if len(keys) > 1 else ""
        out.append(
            f'<div class="olinks{" multi" if prefix else ""}">{prefix}'
            f'<a href="{g["base"]}/" target="_blank" rel="noopener">公式サイト</a>'
            f'<a href="{g["base"]}/schedule" target="_blank" rel="noopener">公式スケジュール</a>'
            f'<a href="https://www.youtube.com/channel/{g["youtube"]}" target="_blank" rel="noopener">YouTube</a>'
            f'<a href="https://x.com/{g["x"]}" target="_blank" rel="noopener">X</a>'
            f'<a href="{g["shop"]}" target="_blank" rel="noopener">公式ショップ</a></div>')
    return "".join(out)


def past_html(entries, limit=10):
    items = sorted(entries, key=lambda x: x["date"], reverse=True)[:limit]
    if not items:
        return '<p class="empty">まだ記録がありません</p>'
    lis = "".join(
        f'<li><span class="pd">{date_label(date.fromisoformat(x["date"]))}<br>{x["date"][:4]}</span>'
        f'<a href="{e(x["url"])}" target="_blank" rel="noopener">{e(x["title"])}</a></li>' for x in items)
    return f'<ul>{lis}</ul>'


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


def chip(label, f, on=False, cls=""):
    return (f'<button class="chip{" on" if on else ""}{" " + cls if cls else ""}" '
            f'data-f="{e(f)}">{e(label)}</button>')


# ---------- 出力 ----------
def read_tpl(name):
    with open(os.path.join(ROOT, "scripts", name), encoding="utf-8") as f:
        return f.read()


def fill(tpl, values):
    for k, v in values.items():
        tpl = tpl.replace("{{" + k + "}}", v)
    return tpl


def write_page(rel_path, text):
    path = os.path.join(DOCS_DIR, rel_path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    cfg = load_config()
    data = load_json("data.json", None)
    now = now_jst()
    today = now.date()
    updated = datetime.fromisoformat(data["updated_at"])
    site = cfg["site_url"].rstrip("/") + "/"
    title = cfg["site_title"]
    css = read_tpl("style.css")
    profiles = data.get("profiles", [])
    MEMBERS_OF.clear()
    for p in profiles:
        MEMBERS_OF.setdefault(p["group"], []).append(p["name"])

    schedule = merge_dupes(sorted(data["schedule"], key=lambda x: (x["date"], x["id"])))
    news = data["news"] + data["youtube"]
    archive = load_json("archive.json", [])
    archive_past = merge_dupes(sorted((x for x in archive if x["date"] < today.isoformat()),
                                      key=lambda x: (x["date"], x["id"])))

    adsense_head = ""
    if cfg.get("adsense_client"):
        adsense_head = ('<script async src="https://pagead2.googlesyndication.com/pagead/js/'
                        f'adsbygoogle.js?client={e(cfg["adsense_client"])}" crossorigin="anonymous"></script>')
    # アクセス解析（Google アナリティクス）と Search Console の所有確認
    if cfg.get("ga_id"):
        gid = e(cfg["ga_id"])
        adsense_head += (f'<script async src="https://www.googletagmanager.com/gtag/js?id={gid}"></script>'
                         "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
                         f"gtag('js',new Date());gtag('config','{gid}');</script>")
    if cfg.get("search_console"):
        adsense_head += f'<meta name="google-site-verification" content="{e(cfg["search_console"])}">'
    layout = read_tpl("layout.html")
    common_vals = {
        "TITLE": e(title), "ADSENSE_HEAD": adsense_head, "YEAR": str(today.year),
        "CSSV": hashlib.md5(css.encode()).hexdigest()[:8],
        "UPDATED": f"{updated.month}/{updated.day} {updated:%H:%M}",
        "X": x_html(cfg), "AD": ad_html(cfg), "SITE": e(site),
        "AFF_NOTE": ("Amazonのアソシエイトとして、当サイトは適格販売により収入を得ています。<br>"
                     if cfg.get("amazon_associate_tag") else ""),
        "SITE_SHARE": share_html(
            f"=LOVE・≠ME・≒JOY の今日の予定と出演情報がひと目でわかる非公式ファンサイト「{title}」"
            f"\n{ALL_TAGS}", site),
    }
    urls = []

    def page(rel_path, root, page_title, desc, body):
        canonical = site + rel_path.replace("index.html", "")
        text = fill(layout.replace("{{BODY}}", body),
                    {**common_vals, "ROOT": root, "PAGE_TITLE": e(page_title),
                     "DESCRIPTION": e(desc), "CANONICAL": e(canonical)})
        write_page(rel_path, text)
        urls.append(canonical)

    index_tpl = read_tpl("index_body.html")
    group_links = ('<div class="glinks">' + "".join(
        f'<a class="gl gl-{g["key"]}" href="{{{{ROOT}}}}{g["key"]}/">{e(g["name"])}'
        f'<small>{e(g["nick"])}のページ ›</small></a>' for g in GROUPS) + "</div>")

    # トップ（3グループまとめ）
    chips = chip("すべて", "", on=True) + "".join(
        chip(g["name"], "g:" + g["key"], cls="gc-" + g["key"]) for g in GROUPS)
    body = fill(index_tpl, {
        "TODAY": today_html(schedule, today, True, share_html(
            today_share_text(schedule, today, "イコノイジョイ", ALL_TAGS), site)),
        "HERO_CLASS": "", "CRUMB": "",
        "H1": "=LOVE・≠ME・≒JOY の今日の予定と、これからの出演情報",
        "SUB": "3グループの公式サイトと公式YouTubeの更新を自動でチェックしてまとめています",
        "GROUP_LINKS": group_links, "CHIPS": chips, "MEMBERS_ANCHOR": "",
        "SCHEDULE": schedule_html(schedule, today, True),
        "NEWS": news_html(news, now, True, limit=24),
        "RELEASES": releases_html(schedule, news, today, cfg, True),
        "OFFICIAL": official_html(GROUP_KEYS)})
    page("index.html", "", f"{title}（非公式）｜=LOVE・≠ME・≒JOY の今日の予定・出演情報",
         "=LOVE（イコールラブ）・≠ME（ノットイコールミー）・≒JOY（ニアリーイコールジョイ）の"
         "今日の予定、TV・ラジオ・雑誌・ライブの出演情報を公式情報から自動でまとめている非公式ファンサイトです。",
         body)

    # グループ別
    for g in GROUPS:
        k = g["key"]
        gs = [x for x in schedule if in_group(x, k)]
        gn = [x for x in news if in_group(x, k)]
        chips = chip("全員", "", on=True) + "".join(chip(m, "m:" + m) for m in MEMBERS_OF.get(k, []))
        body = fill(index_tpl, {
            "TODAY": today_html(gs, today, False, share_html(
                today_share_text(gs, today, g["nick"], g["tags"]), f"{site}{k}/")),
            "HERO_CLASS": "hero-" + k,
            "CRUMB": f'<p class="crumb"><a href="{{{{ROOT}}}}">トップ</a> › {e(g["name"])}</p>',
            "H1": f'{e(g["name"])}（{e(g["kana"])}）の今日の予定と出演情報',
            "SUB": f'{e(g["name"])}の公式サイトと公式YouTubeの更新を自動でチェックしてまとめています',
            "GROUP_LINKS": "", "CHIPS": chips, "MEMBERS_ANCHOR": "#" + k,
            "SCHEDULE": schedule_html(gs, today, False),
            "NEWS": news_html(gn, now, False),
            "RELEASES": releases_html(gs, gn, today, cfg, False),
            "OFFICIAL": official_html([k])})
        page(f"{k}/index.html", "../",
             f"{g['name']}（{g['nick']}）の今日の予定・出演情報｜{title}（非公式）",
             f"{g['name']}（{g['kana']}）とメンバーの今日の予定、TV・ラジオ・雑誌・ライブの出演情報を"
             "公式情報から自動でまとめています（非公式ファンサイト）。", body)

    # メンバー一覧
    slugs, used = {}, set()
    for p in profiles:
        s = p["slug"] or p["name"]
        if s in used:
            s = f"{p['group']}-{s}"
        used.add(s)
        slugs[p["name"]] = s
    sections = []
    for g in GROUPS:
        cards = []
        for p in [p for p in profiles if p["group"] == g["key"]]:
            mine = sorted((x for x in schedule if p["name"] in x["members"]
                           and x["date"] >= today.isoformat()),
                          key=lambda x: (x["date"], by_time(x)))
            if mine:
                d = date.fromisoformat(mine[0]["date"])
                when = "今日" if d == today else date_label(d)
                nx = f'<div class="nx"><span>{when}</span>{e(mine[0]["title"])}</div>'
            else:
                nx = '<div class="nx none">個人の予定はまだ発表されていません</div>'
            cards.append(f'<a class="mcard mc-{g["key"]}" href="{slugs[p["name"]]}/"><b>{e(p["name"])}</b>'
                         f'<small>{e(p["yomi"])}</small>{nx}</a>')
        sections.append(f'<section class="msec" id="{g["key"]}"><h2 class="msec-h">'
                        f'<span class="gb gb-{g["key"]}">{e(g["name"])}</span>{e(g["nick"])}'
                        f'<small>{len(cards)}人</small></h2>'
                        f'<div class="mgrid">{"".join(cards)}</div></section>')
    page("members/index.html", "../", f"メンバー別の出演予定｜{title}（=LOVE・≠ME・≒JOY 非公式）",
         "=LOVE・≠ME・≒JOY のメンバーそれぞれの出演予定・最新ニュースのページ一覧です。",
         fill(read_tpl("members_index_body.html"), {"CARDS": "".join(sections)}))

    # メンバー別
    member_tpl = read_tpl("member_body.html")
    for p in profiles:
        m, k = p["name"], p["group"]
        g = GROUP[k]
        ms = [x for x in schedule if for_member(x, m, k)]
        mn = [x for x in news if m in x["members"]]
        mp = [x for x in archive_past if m in x["members"]]
        sns = []
        if p.get("profile"):
            sns.append(f'<a class="main" href="{e(p["profile"])}" target="_blank" rel="noopener">公式プロフィール</a>')
        sns += [f'<a href="{e(l["url"])}" target="_blank" rel="noopener">{e(l["label"])}</a>'
                for l in p.get("links", [])]
        others = "".join(f'<a href="../{slugs[o]}/">{e(o)}</a>' for o in MEMBERS_OF[k] if o != m)
        body = fill(member_tpl, {
            "NAME": e(m), "YOMI": e(p["yomi"]), "SNS": "".join(sns), "GKEY": k,
            "GNAME": e(g["name"]), "GKANA": e(g["kana"]),
            "TODAY": today_html(ms, today, False, share_html(
                today_share_text(ms, today, m, f"{g['tags'].split()[0]} #{m}"),
                f"{site}members/{slugs[m]}/")),
            "SCHEDULE": schedule_html(ms, today, False, span=45),
            "NEWS": news_html(mn, now, False), "RELEASES": releases_html(ms, mn, today, cfg, False),
            "OTHERS": others, "PAST": past_html(mp), "PAST_COUNT": str(len(mp))})
        page(f"members/{slugs[m]}/index.html", "../../",
             f"{m}（{g['name']}）の出演予定・スケジュール｜{title}（非公式）",
             f"{g['name']}（{g['kana']}）{m}のTV・ラジオ・雑誌・配信の出演予定と最新ニュースを"
             "公式情報から自動でまとめています（非公式ファンサイト）。", body)

    # 過去の予定（アーカイブ）
    by_month = {}
    for x in archive_past:
        by_month.setdefault(x["date"][:7], []).append(x)
    months = sorted(by_month)
    arc_tpl = read_tpl("archive_body.html")
    group_chips = chip("すべて", "", on=True) + "".join(
        chip(g["name"], "g:" + g["key"], cls="gc-" + g["key"]) for g in GROUPS)
    for i, ym in enumerate(months):
        y, mo = map(int, ym.split("-"))
        items = by_month[ym]
        cnt = "・".join(f'{GROUP[k]["name"]} {n}件' for k in GROUP_KEYS
                       if (n := sum(1 for x in items if k in x["groups"])))
        prev_l = f'<a href="../{months[i-1]}/">‹ {int(months[i-1][5:])}月</a>' if i > 0 else ""
        next_l = f'<a href="../{months[i+1]}/">{int(months[i+1][5:])}月 ›</a>' if i + 1 < len(months) else ""
        nav = f'<div class="monthnav">{prev_l}<span></span>{next_l}</div>'
        body = fill(arc_tpl, {
            "CRUMB": f" › {y}年{mo}月", "HEADING": f"{y}年{mo}月の出演・イベント記録",
            "SUB": f"{y}年{mo}月の予定（{cnt}）",
            "CHIPS": f'<div class="chips">{group_chips}</div>' + share_html(
                f"{y}年{mo}月のイコノイジョイ 出演・イベント記録\n{ALL_TAGS}", f"{site}archive/{ym}/"),
            "MONTHNAV": nav, "LIST": days_html(items, today, True, future=False)})
        page(f"archive/{ym}/index.html", "../../",
             f"{y}年{mo}月の=LOVE・≠ME・≒JOY 出演・イベント記録｜{title}（非公式）",
             f"=LOVE・≠ME・≒JOY とメンバーの{y}年{mo}月のTV・ラジオ・雑誌・ライブなどの出演記録をまとめています。",
             body)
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
        "SUB": (f"3グループの公式スケジュールに載った予定を月ごとに残しています"
                f"（{months[0][:4]}年〜・全{len(archive_past)}件）") if months else "まだ記録がありません",
        "CHIPS": "", "MONTHNAV": "", "LIST": "".join(blocks)})
    body = body.replace('<div class="card" id="archive">', '<div id="archive">')
    page("archive/index.html", "../", f"過去の予定（アーカイブ）｜{title}（=LOVE・≠ME・≒JOY 非公式）",
         "=LOVE・≠ME・≒JOY とメンバーの過去の出演・イベントを月ごとにまとめたアーカイブです。", body)

    # このサイトについて・プライバシーポリシー
    ad_lines, priv = [], [
        "<li>GitHub Pages（GitHub社）：当サイトの公開に使っているサービスです。表示の際にアクセスの記録が残ります。</li>",
        "<li>Google Fonts（Google社）：文字の表示に使っています。</li>",
        "<li>X（旧Twitter）・LINE・Instagram など：シェアボタンを押した場合のみ、各サービスに移動します。</li>"]
    if cfg.get("amazon_associate_tag"):
        ad_lines.append("<li>Amazonのアソシエイトとして、当サイトは適格販売により収入を得ています。</li>")
        priv.append("<li>Amazon（アマゾンジャパン合同会社）：「Amazon」ボタンを押した場合</li>")
    if cfg.get("rakuten_affiliate_id"):
        ad_lines.append("<li>当サイトは楽天アフィリエイトに参加しています。</li>")
        priv.append("<li>楽天グループ株式会社：「楽天」ボタンを押した場合</li>")
    if cfg.get("ga_id"):
        priv.append("<li>Google アナリティクス（Google社）：サイトの利用状況（見られたページ、閲覧時間など）を把握するために使っています。"
                    "Cookieを使って匿名のデータを集めており、個人を特定するものではありません。"
                    '詳しくは<a href="https://marketingplatform.google.com/about/analytics/terms/jp/" target="_blank" rel="noopener">Google アナリティクス利用規約</a>と'
                    '<a href="https://policies.google.com/technologies/partner-sites?hl=ja" target="_blank" rel="noopener">Googleのポリシー</a>をご覧ください。'
                    '無効にしたい場合は<a href="https://tools.google.com/dlpage/gaoptout?hl=ja" target="_blank" rel="noopener">オプトアウトアドオン</a>をご利用ください。</li>')
    if cfg.get("adsense_client"):
        ad_lines.append("<li>当サイトは第三者配信の広告サービス「Google AdSense」を利用しています。</li>")
        priv.append("<li>Google AdSense（Google社）：広告の表示のため、Cookieを使ってユーザーの興味に合わせた広告を表示することがあります。"
                    '詳しくは<a href="https://policies.google.com/technologies/ads?hl=ja" target="_blank" rel="noopener">Googleの広告に関するポリシー</a>をご覧ください。</li>')
    if not ad_lines:
        ad_lines.append("<li>現在、「Amazon」「楽天」のボタンは通常の商品検索ページへのリンクで、当サイトに収入は発生していません。"
                        "アフィリエイトなどに参加した場合は、このページでお知らせします。</li>")
    if cfg.get("contact_url"):
        contact = (f'<a class="btn-contact" href="{e(cfg["contact_url"])}" target="_blank" rel="noopener">'
                   'お問い合わせフォームを開く</a>')
    elif cfg.get("x_account"):
        acc = e(cfg["x_account"].lstrip("@"))
        contact = f'X（<a href="https://x.com/{acc}" target="_blank" rel="noopener">@{acc}</a>）のDMでご連絡ください。'
    else:
        contact = "お問い合わせ窓口は現在準備中です。"
    body = fill(read_tpl("about_body.html"), {
        "AD_LINES": "".join(ad_lines), "PRIVACY_LINES": "".join(priv),
        "CONTACT": contact,
        "ANALYTICS_NOTE": ("" if cfg.get("ga_id") else
                           "<p>当サイトは、アクセス解析ツールは使っていません（導入する場合は、このページでお知らせします）。</p>"),
        "PRIVACY_FORM": ("<p>当サイトには会員登録はありません。お問い合わせフォーム（Googleフォーム）で入力いただいたお名前・メールアドレスなどは、"
                         "お問い合わせへの返信と対応のためだけに使い、法令に基づく場合を除いて第三者に渡すことはありません。"
                         "対応が終わったものは、必要な期間を過ぎたら削除します。</p>" if cfg.get("contact_url") else
                         "<p>当サイトには会員登録や入力フォームはなく、お名前やメールアドレスなどの個人情報を当サイトが直接集めることはありません。</p>"), "DOC_UPDATED": e(cfg.get("policy_updated", ""))})
    page("about/index.html", "../", f"このサイトについて・プライバシーポリシー｜{title}（非公式）",
         f"{title}（=LOVE・≠ME・≒JOY 非公式ファンサイト）の運営方針、免責事項、広告とプライバシーポリシー、お問い合わせについて。",
         body)

    # CSS・画像・検索エンジン向けファイル
    write_page("style.css", css)
    for name in ("ogp.png", "apple-touch-icon.png"):
        with open(os.path.join(ROOT, "scripts", "assets", name), "rb") as fi, \
                open(os.path.join(DOCS_DIR, name), "wb") as fo:
            fo.write(fi.read())
    write_page("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n'
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
               + "".join(f"<url><loc>{e(u)}</loc><lastmod>{today.isoformat()}</lastmod></url>\n"
                         for u in urls) + "</urlset>\n")
    write_page("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {site}sitemap.xml\n")
    # GitHub Pages で Jekyll 処理をさせない
    open(os.path.join(DOCS_DIR, ".nojekyll"), "w").close()
    print(f"built {len(urls)} pages")


if __name__ == "__main__":
    main()
