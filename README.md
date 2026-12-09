# 今日のイコノイジョイ（=LOVE・≠ME・≒JOY 非公式ファンサイト）

=LOVE・≠ME・≒JOY の3グループの公式サイトと公式YouTubeを30分ごとにチェックして、

1. スケジュール・新着ニュースのページ（`docs/index.html`）を自動更新し、
2. 新着があれば X に自動投稿し、毎朝7時台に「今日の予定」を投稿する

仕組みです。GitHub Actions で動くため、サーバー代はかかりません。

## ファイル構成

| ファイル | 役割 |
|---|---|
| `scripts/common.py` | 3グループの設定（公式サイト・YouTube・X・ハッシュタグなど）と共通の道具 |
| `scripts/collect.py` | 各グループの公式サイトのニュース・スケジュール（今月と来月）、メンバーのプロフィールと公式SNSリンク（1日1回）、公式YouTubeのRSSを取得 |
| `scripts/backfill_archive.py` | 過去の予定をまとめて取り込む（最初に1回だけ手で実行。例: `python scripts/backfill_archive.py not-equal-me`） |
| `scripts/build.py` | 取得したデータから公開ページ（3グループまとめのトップ・グループ別・メンバー一覧・メンバー別・過去の予定・sitemap.xml）を作成。グループをまたいだ同じ予定は1件にまとめます |
| `scripts/layout.html` / `index_body.html` / `member_body.html` / `members_index_body.html` / `archive_body.html` / `style.css` | ページの見た目（共通部分・各ページの中身・デザイン） |
| `scripts/post_x.py` | 新着を X に投稿（1回の実行で最大3件） |
| `config.json` | サイトのURL、Xアカウント、アフィリエイトID、AdSense ID |
| `state/` | 取得データと「既読」の記録（自動で更新・保存されます） |
| `.github/workflows/update.yml` | 30分ごとの自動実行の設定 |

Python の標準ライブラリだけで動きます（追加インストール不要）。

## 公開までの手順

1. GitHub で新しいリポジトリ（例: `ikonoijoy`、Public）を作り、このフォルダの中身をすべてアップロードする。
2. リポジトリの **Settings → Pages** で、Source を「Deploy from a branch」、Branch を `main` / `/docs` にする。
   数分後に `https://ユーザー名.github.io/ikonoijoy/` で公開されます。
3. `config.json` の `site_url` を、手順2で公開されたURLに書き換える。
4. **Actions** タブで「update」を開き、「Run workflow」で一度手動で動かして、正しく動くか確かめる。
   以後は30分ごとに自動で動きます。

この時点では X には投稿されません（お試しモード）。投稿される文面は Actions のログで確認できます。

## X への自動投稿をオンにする

1. 投稿用の X アカウントを作る。プロフィールに「非公式」「自動投稿」と書き、
   設定の「アカウント情報 → 自動化」で、運用者のアカウントを登録して「自動」ラベルを付ける。
2. X Developer Portal（developer.x.com）でアプリを作る。
   - User authentication settings で権限を **Read and write** にする。
   - API Key / API Key Secret と、Access Token / Access Token Secret を発行する
     （権限を変えた後に Access Token を発行し直すこと）。
3. GitHub リポジトリの **Settings → Secrets and variables → Actions** に、次の4つを登録する。
   `X_API_KEY` / `X_API_SECRET` / `X_ACCESS_TOKEN` / `X_ACCESS_SECRET`
4. `config.json` の `x_account` に投稿用アカウントのID（@なし）を書くと、サイトにフォローボタンが出ます。

X API の料金と投稿数の上限は変わることがあるので、開発者ポータルで最新の条件を確認してください。
1日の投稿は、新着の数件と朝のまとめ1件くらいの想定です。

## 投稿にリンクを付けるか（`post_links`）

X API は従量課金で、**リンク付きの投稿は通常の投稿より大幅に高く**設定されています（2026年時点の公表額で、通常 $0.015、リンク付き $0.20）。
そのため初期設定は `"post_links": false` で、投稿にはリンクを付けず、「プロフィールのリンクから」と案内します。
`true` にすると、各投稿に公式ページやサイトへのリンクが付きます。

## 収益化の設定

- `amazon_associate_tag`：Amazon アソシエイトのトラッキングID（例: `xxxx-22`）
- `rakuten_affiliate_id`：楽天アフィリエイトのID（`hb.afl.rakuten.co.jp/hgc/` の後ろの部分）
- `adsense_client`：AdSense の審査に通った後に発行される `ca-pub-...`

IDを入れると、「発売・掲載情報」のボタンがアフィリエイトリンクになり、広告枠が表示されます。
「このサイトについて」ページとフッターの広告・プライバシーの説明文（Amazonアソシエイトの決まった文言など）も自動で切り替わります。
空欄のままなら普通の検索リンクになり、広告も出ません。

## グループを増やす・変える

`scripts/common.py` の `GROUPS` に、名前・公式サイトのURL・YouTubeのチャンネルID・X・ハッシュタグを足します。
公式サイトが同じ作り（plusmember）なら、そのまま取得できます。過去の予定は `backfill_archive.py` で取り込みます。

## お問い合わせ先（`contact_url`）

`config.json` の `contact_url` に Googleフォームなどの URL を入れると、「このサイトについて」ページにお問い合わせボタンが出ます。
空欄で `x_account` が入っていれば X の DM を案内し、どちらも空なら「準備中」と表示します。
プライバシーポリシーを書き換えたときは、`policy_updated` に「／改定：2027年1月1日」のように書くと日付が出ます。

## 運用上の注意

- 公式の写真・画像・本文は使わず、タイトルと公式へのリンクだけを載せています。この方針は変えないでください。
- 公式サイトへの負荷を抑えるため、アクセスの間に間隔を空け、詳細ページは一度取得したら再取得しません。
- 公式サイトの作りが変わると取得できなくなります。Actions のログに `failed` が出たら、取得部分（`collect.py`）を直してください。
  取得に失敗しても前回のデータでページは出し続けます。
- 事務所や公式から削除などを求められたら、すぐに対応してください。
