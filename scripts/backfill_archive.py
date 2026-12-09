"""過去の予定を公式カレンダーから一括で取り込む（最初に1回だけ実行すればよい）。

使い方: python scripts/backfill_archive.py 2017-09
（指定した月から先月までを取得して state/archive.json に追加する）
"""
import sys

from collect import fetch_month, merge_archive
from common import now_jst, polite_sleep


def main():
    start = sys.argv[1] if len(sys.argv) > 1 else "2017-09"
    y, m = map(int, start.split("-"))
    today = now_jst().date()
    while (y, m) < (today.year, today.month):
        try:
            entries = fetch_month(y, m)
            merge_archive(entries, [(y, m)])
            print(f"{y}-{m:02d}: {len(entries)}件")
        except Exception as ex:
            print(f"{y}-{m:02d}: 失敗 {ex}")
        polite_sleep()
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


if __name__ == "__main__":
    main()
