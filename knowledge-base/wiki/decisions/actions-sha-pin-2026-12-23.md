# GitHub Actions の mutable tag → commit SHA pin (2026-12-23、rule:R3、autopilot)

**結論**: `.github/workflows/*.yml` の `uses:` 14 行のうち **6 workflow 12 行が `actions/checkout@v4` / `actions/setup-python@v5` の mutable tag** のままだった (semgrep WARNING、[[actions-cron-liveness-2026-12-21]] §5 の R3 候補、[[sprint-1122-close-review-2026-12-22]] §4 #4 (i))。全て ci.yml が既に使っている commit SHA に揃え、`mof-statements-daily.yml` の旧 pin (v4.2.2 / v5.4.0) も同じ SHA に統一した。live パラメータ・シグナル・DB・gate・凍結 pre-reg 非接触。code 変更は workflow のみだが、同 PR の registry JSON (app.py 実行時読取パス) で Render deploy は発火した (dep-dclke6ff3r2c73c88i70 live 2026-12-23 04:01:17Z、engine tick ok) — 初稿の「deploy なし」は誤りで訂正。PR #435 merge 73aa6bccc 03:59:19Z。

## §1 なぜ R3 か (構造、統計ではない)

- 未 pin だった 6 本 = `trade-monitor` / `r2-alert-scheduled` / `kb-rescue-fold` / `daily-report` / `bug-check` / `alpha-scan` — **全て secrets を持つ** (`PAT_TOKEN` (contents: write) / `DISCORD_WEBHOOK_URL` / `DISCORD_ERROR_WEBHOOK_URL` / `ANTHROPIC_API_KEY`)。mutable tag は upstream で再 point できるので、tag 参照のままでは「workflow が何を実行したか」を repo 側から観測できない (supply-chain 面)。SHA は immutable。
- 「本 repo の脅威モデルに無い」反証は 12-22 §4 #4 で partially refuted 済 (secrets を持つ workflow は supply chain 側のリスク)。優先度は固定日 readout より下 → 本日 12-23 は固定日ゼロ (次 12-29) の空き run で実施。

## §2 変更 (7 file、14 行、全て `uses:` 行のみ)

| workflow | before | after |
|---|---|---|
| trade-monitor / r2-alert-scheduled / kb-rescue-fold / daily-report / bug-check / alpha-scan | `actions/checkout@v4` / `actions/setup-python@v5` | `actions/checkout@34e114876b0b11c390a56381ad16ebd13914f8d5 # v4.3.1` / `actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5.6.0` |
| mof-statements-daily | `@11bd71901bbe…  # v4.2.2` / `@42375524e23c…  # v5.4.0` | 同上 (v4.3.1 / v5.6.0 に統一) |

SHA の出所 (本 run で `gh api repos/{owner}/{repo}/git/ref/tags/{tag}` を直接読んだ、転記ではない):

- `actions/checkout` `v4.3.1` → object.type `commit`、sha `34e114876b0b11c390a56381ad16ebd13914f8d5` (lightweight tag、deref 不要)
- `actions/setup-python` `v5.6.0` → object.type `commit`、sha `a26af69be951a213d495a4c3e4e4022e16d87065`
- upstream の最新 = checkout `v4.4.0` / setup-python `v5.6.0`。checkout は **v4.3.1 に据え置き** (ci.yml / weekly-audit / rate-anchor-daily / intervention-watch / zn-cache-refresh / cc-g0-rt の 6 本が既に v4.3.1 で CI green = 動作実績のある SHA に揃える方が「一 action 一 SHA」を満たす。v4.4.0 への更新は本件と別)。

## §3 pin (`tests/test_workflow_action_pins.py`、37 本)

1. `uses:` 全行が `owner/repo@<40 hex>` 形 (`./` の local action は skip) + `# vX.Y.Z` コメント併記 (hash の隣に人間可読の版を残す)
2. 同一 action は repo 全体で 1 SHA (version drift 禁止)
3. 陽性対照: `@v4` / `@v5` / `@v4.3.1` / `@main` / 短縮 SHA は regex が **拒否**、40 hex は受理
4. 適用前 **13 failed** (未 pin 12 行 + drift 1) → 適用後 37 passed。YAML は 13 本 parse OK (ruby `YAML.safe_load`)。

## §4 やらなかったこと / 残り

- checkout `v4.4.0` への更新 (動作実績優先、別 PR で可)。Dependabot / Renovate の `github-actions` ecosystem 設定 (SHA 更新の自動化) — 設定ファイル追加は repo 設定に近いので上程のみ: `.github/dependabot.yml` に `package-ecosystem: github-actions` を足せば SHA pin のまま更新 PR が来る (user 決裁不要の範囲だが、PR 本数 = 固定費なので sprint-1222 終了レビュー時に要否を判断)。
- 12-29 readout 後の他 cron 分シフト / 遡及再アンカー (KV 移行) は不変 ([[sprint-1122-close-review-2026-12-22]] §4 #4 (ii)(iii))。

## §5 同 run の運用 readout (記録のみ、非接触)

- `oanda-api-401-token-restore`: heartbeat `status error` / 401 同文 / `nav_at null` / open 0、`last_check` 2026-12-23T03:16:30Z → 初出 12-12 15:26:28Z から **251.8 h (11 日目、水曜 Tokyo 午後)**。trade-monitor 新 cron (分 23) の schedule run = 12-21 11:55Z / 21:07Z、12-22 06:48Z / 15:56Z / 21:30Z 全 success (relay 継続)。
- `local-main-staged-kb-carrier-rescue` readout #8: origin `kb-rescue/*` 0 本、fold cron 12-22 07:08Z / 19:42Z success (全 0)、`refs/kb-carrier/last` b55743b2b 不変、`.git/hooks/pre-push` 197 byte 旧版、主 checkout staged 48 → **49** (増分 = `sessions/2026-12-23-session.md` stub のみ、12-23 wiki-daily 成果物は未 staged) = 26 例目候補。index / hooks 非接触。
