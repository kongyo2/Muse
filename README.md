# Muse カスタマイズ

Meta のパーソナルエージェント Muse 向けの常駐ファイルとカスタムスキルです。ねらいは3つあります。

- 毎ターン読み込まれる常駐ファイルに、規則や失敗の記録が溜まっていかないようにする
- 複数の手順やセッションにまたがる作業を、最後まで進めさせる
- 常駐ファイルの変更を git で記録し、後から確認したり戻したりできるようにする

## 中身

`bundle/` の中は Muse のホームディレクトリ（`~`）と同じ構成です。

| パス | 内容 |
|---|---|
| `AGENTS.md` | 常駐ファイルへの書き方と、作業の進め方 |
| `SOUL.md` | 人格の土台 |
| `HEARTBEAT.md` | ハートビートごとの処理（履歴のスナップショット、進行中の作業の継続） |
| `workspace/custom-skills/long_task/` | 長い作業を状態ファイルで管理するスキル |
| `workspace/custom-skills/md_versioning/` | 常駐ファイルの履歴を扱うスキルと、スクリプト `mdgit.sh` |
| `workspace/custom-skills/memory_dreaming/` | 記憶ファイルをユーザーの発言やツールの結果と照らし合わせて直すスキルと、スクリプト `dream.py` |
| `workspace/custom-skills/llm_advisor/` | 外部の LLM（OpenAI 互換または Anthropic 互換の API）に助言を求めるスキルと、スクリプト `advisor.py` |
| `workspace/custom-skills/verified_coding/` | コーディング作業の要件ごとに、最後の編集の後に実行したチェックで動作を確かめてから完了を報告させるスキルと、スクリプト `ledger.py` |

## 導入

`bundle/` 内の各ファイルを、Muse のホームの同じパスに置きます（例：`bundle/AGENTS.md` → `~/AGENTS.md`）。このリポジトリに含まれないファイルはそのままにしてください。

## mdgit

`bash ~/workspace/custom-skills/md_versioning/scripts/mdgit.sh <コマンド>`

| コマンド | 動作 |
|---|---|
| `snap "<メッセージ>"` | 追跡対象の変更をコミット。初回は自動で初期化。`snap auto` はハートビート用 |
| `status` / `log [n]` / `since "24 hours ago"` | 未記録の変更と履歴の確認 |
| `diff [rev] [-- path]` / `show <rev>:<path>` | 差分と過去の版の表示 |
| `restore <rev> <path>` | 1ファイルを指定した版に戻す |
| `paths` | 追跡対象の一覧 |

- 履歴は `~/.mdgit` に保存されます（作業ツリーは `~`）。過去の版も残るので、履歴ごと消すには `~/.mdgit` を削除します。
- 作業ツリーがホーム全体なので、`git checkout .` や `git clean` を直接実行しないでください。
