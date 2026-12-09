"""過去の予定を公式カレンダーから一括で取り込む（最初に1回だけ実行すればよい）。

使い方:
  python scripts/backfill_archive.py                 # 全グループを結成月から
  python scripts/backfill_archive.py not-equal-me    # 指定したグループだけ
"""
import sys

from collect import fetch_month, merge_archive
from common import GROUP, GROUPS, load_json, now_jst, polite_sleep, roster


def main():
    keys = sys.argv[1:] or [g["key"] for g in GROUPS]
    members = roster(load_json("data.json", {}).get("profiles", []))
    today = now_jst().date()
    for key in keys:
        g = GROUP[key]
        y, m = map(int, g["start"].split("-"))
        total = 0
        while (y, m) < (today.year, today.month):
            try:
                entries = fetch_month(g, y, m, members)
                merge_archive(entries, [(key, y, m)])
                total += len(entries)
            except Exception as ex:
                print(f"{key} {y}-{m:02d}: 失敗 {ex}")
            polite_sleep()
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        print(f"{key}: {total}件")


if __name__ == "__main__":
    main()
