# 聴覚・音情報処理研究室（小澤・鳥谷研究室）ホームページ

https://uy-cs-aslab.github.io/

論文・学会発表・受賞は、教員2名の researchmap（[小澤](https://researchmap.jp/sabuchan)・[鳥谷](https://researchmap.jp/t-toya)）から毎日自動で取得し、**トピックス**と**業績**に反映します。

## ふだんの更新

| やりたいこと | やること |
|---|---|
| 論文・発表・受賞をトピックスに載せる | **教員が researchmap に登録するだけ**。翌朝（03:37 JST）に反映。すぐ反映したいときは **Actions → Build & deploy site → Run workflow** |
| 行事（配属・卒業式・発表会など）をトピックスに載せる | `content/topics.yaml` に数行追記 |
| メンバーを入れ替える（年度替わり） | `content/members.yaml` |
| 研究プロジェクトの文章・図を変える | `content/projects.yaml`、図は `assets/img/projects/` |
| 研究室紹介の写真を変える | `content/lab.yaml`、写真は `assets/img/lab/` |
| 研究室名・住所・リンク | `content/site.yaml` |
| 自動トピックスを隠す／業績の分類を変える | `content/overrides.yaml` |

`content/` のファイルは GitHub の画面上（鉛筆アイコン）で直接編集でき、保存（Commit）すると数分で公開されます。

### 自動トピックスの文面
researchmap の著者・発表者名を `members.yaml` の名簿と照らし合わせ、
「〇〇にて小澤教授、草田さんが発表を行いました。」のような文を自動で作ります。
修了・卒業した人も `alumni` に残しておくと、名前で書かれます。

## 手元で確認する

```sh
pip install -r requirements.txt
python scripts/fetch_researchmap.py   # 最新データ取得（任意）
python build.py                        # _site/ に出力
python -m http.server -d _site 8000    # http://localhost:8000
```

## 構成

```
content/                 手で書く情報（YAML）
data/researchmap/<ID>/   researchmap から取得したデータ（ビルド時に最新化）
templates/               HTML テンプレート（Jinja2）
assets/                  CSS・JS・画像
build.py                 サイト生成
scripts/fetch_researchmap.py  researchmap API 取得
.github/workflows/deploy.yml  自動ビルド・公開（push 時＋毎日）
```

公開には、リポジトリの **Settings → Pages → Build and deployment → Source** を「GitHub Actions」にしておく必要があります。
