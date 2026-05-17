# mkkit — Agentic DAO Governance Simulator

**mkkit** は、AI エージェントが DAO（分散型自律組織）の中で議論し、
投票し、互いに影響し合う様子をシミュレーションするプロジェクトです。
リスクのある投稿やガバナンス警告が意見形成に与える影響を意見動学
モデルで計算し、すべてを監査・可視化できる形で記録します。

簡単に言えば **Web3 ガバナンスの社会実験室**です。エージェントの性格
（8種類）やトークン保有量、ガバナンスのリスク閾値を設定し、シミュレー
ションを走らせると、意見がどう変化し、どの提案が可決され、ガバナンス
介入が安定化に効くかが数値として出てきます。

---

## アーキテクチャ概要

```
                           Governance Layer
                        (リスクスキャン → 警告)
                               │
                               ▼
                     ┌───────────────────┐
   SNS データ ──────► │  意見動学         │──► 意見 O_i (エージェントごと)
   (提案, 議論)      │  W → R_i → O_i    │
                     └───────────────────┘
                               │
                               ▼
                     ┌───────────────────┐
                     │  エージェント決定  │──► アクション (提案/投票/コメント/…)
                     │  (LLM or モック)   │
                     └───────────────────┘
                               │
                               ▼
                     ┌───────────────────┐
                     │  SNS に反映       │──► 新しい提案・議論・投票
                     └───────────────────┘
```

1ターン = このサイクル1回。シミュレーションは 10〜100 ターン実行します。

---

## できること

- **3〜100 体のエージェント**でシミュレーション実行。ペルソナは合理派・同調型・無関心・扇動者など 8 種類
- **扇動者 (Agitator) の注入** — `agitator_ratio: 0.3` で 30% を危険投稿者に。ガバナンスの耐性テスト
- **ガバナンス ON/OFF 比較** — 同じシナリオで governance の有無を切り替え、意見の二極化への影響を計測
- **論文品質のプロット生成** — リスクスコア推移、意見分布、Oᵢ 対 アクション選択の相関など
- **ソーシャルネットワークの可視化** — 誰が誰をフォローしているか、影響がどう伝播するか
- **イベント出力** — Kafka/Flink などの外部監視基盤に流すためのイベントを発行

---

## クイックスタート

```bash
# 1. とりあえず動かす（5ターン、3エージェント、モック=API不要）
uv run main.py --llm mock --turns 5 --agents 3

# 2. 少し大きく（20ターン、10エージェント）
uv run main.py --llm mock --turns 20 --agents 10

# 3. seed 指定で再現可能に
uv run main.py --llm mock --turns 20 --agents 10 --seed 42
```

結果は `logs/{run_id}/` に出力されます。最初に見るファイルは
`simulation_summary_{symbol}.json` です。

---

## 主要コンセプト

### エージェント（ペルソナ）

| タイプ | コード | 特徴 |
|---|---|---|
| 合理的貢献者 | A | バランス型、証拠ベース |
| 権威盲従型 | B | 権威（大量投稿者）に従う |
| 同調圧力型 | C | 多数派に追従 |
| 情報探索型 | D | 積極的に投稿・探索 |
| 無関心型 | E | 低参加 |
| クジラ | W | 大量トークン保有、影響力大 |
| セキュリティ専門家 | S | リスク敏感（通常エージェント） |
| **扇動者** | **X** | 分断・リスク投稿を狙う |

意思決定は **LLM**（Azure / ollama / LM Studio）または **モックルール**
（ペルソナ別確率）で行われます。LLM がエラーを返した場合は自動で
モックにフォールバックします。

### ガバナンス層

`GovernanceLayer` が毎ターンの提案と議論メッセージをスキャンし、
リスクキーワード・投稿集中度・ハブ支配度からシステムリスクスコア W を
計算します。W が閾値を超えるとシステム警告文を生成し、次ターンの全
エージェントのプロンプトに注入します。

ガバナンスはエージェントの行動を**直接上書きしません**。意見動学
（W → Rᵢ → Oᵢ）を通じて間接的に影響を与える、シミュレーションの
「免疫系」です。

### 意見動学

各エージェントは提案ごとに意見 Oᵢ ∈ [0, 1] を持ち、毎ターン以下に
より更新されます：

- **社会的影響** — フォロー先エージェントの意見からの圧力
- **リスク認識 Rᵢ** — ガバナンスのシステムリスク W をシグモイド変換
- **確信的抵抗** — 初期意見に引き戻す慣性項
- **感情変調** — 不安が高ければリスク忌避↑、同調性が高ければ社会的影響↑

---

## コマンド一覧

```bash
# LLM バックエンドの指定
uv run main.py --llm mock             # 外部API不要（デフォルト）
uv run main.py --llm azure            # .env に AZURE_OPENAI_* が必要
uv run main.py --llm local            # Ollama → LM Studio の順にフォールバック

# よく使うフラグ
uv run main.py --turns 50 --agents 20 --seed 12345
uv run main.py --stream               # イベントを標準出力に表示
uv run main.py --run-id 051301        # 特定の run_id を再利用
```

---

## プロットと可視化

```bash
# 論文品質のグラフ（リスクスコア・意見分布・アクション相関…）
uv run plot_paper.py --run-id 051301

# 2つのランを比較（例: 扇動者0% vs 30%）
uv run plot_paper.py --run-id 051301 051302 --stress-labels "0%" "30%"

# ソーシャルネットワーク（PDF）
python plot_network.py --run-id 051413
python plot_network.py --run-id 051413 --symbol governance --max-turn 3

# 簡易サマリープロット
uv run plot.py --run-id 051301
```

---

## テスト

```bash
python -m pytest tests/ -v
```

61 件のテストが含まれます：意見動学の数式、ガバナンス閾値、モック意思決定、
設定バリデーション、フェーズルーティング、ソーシャルグラフ類似度、扇動者動作。

---

## プロジェクト構成

```
mkkit/
├── main.py                  # エントリポイント
├── plot_paper.py            # 論文品質グラフ（PDF）
├── plot_network.py          # ネットワークグラフ（PDF）
├── plot.py                  # 簡易サマリープロット
├── analyze_*.py             # 分析スクリプト
├── audit_*.py               # 監査レポート
│
├── src/
│   ├── simulation_engine.py # ターン進行の制御
│   ├── agent_manager.py     # エージェントの意思決定（LLM + モック）
│   ├── governance.py        # リスク検知・警告生成
│   ├── opinion_dynamics.py  # W → R_i → O_i 数式
│   ├── social_graph.py      # フォローネットワーク
│   ├── timeline.py          # 提案・議論・投票の管理
│   ├── config_loader.py     # JSON設定読み込み + 検証
│   ├── config_validator.py  # 設定ファイルのスキーマ検証
│   ├── network_viz.py       # ノード/エッジ JSON 生成
│   ├── models.py            # データクラス (Agent, Proposal, …)
│   ├── ledger.py            # 残高・レピュテーション管理
│   ├── incentives.py        # 報酬・ペナルティ
│   ├── prompt_engine.py     # LLM プロンプトテンプレート
│   ├── runner.py            # CLI → シナリオ実行
│   ├── cli.py               # 引数パーサー
│   ├── streams.py           # イベントプロデューサー抽象化
│   ├── extension_points.py  # プラグインレジストリ
│   └── storage.py / analyzer.py  # 将来の保存・解析基盤
│
├── config/
│   ├── agents_config.json       # ペルソナ定義
│   ├── simulation_config.json   # 全体的なパラメータ
│   ├── incentives_config.json   # コスト・報酬
│   └── scenarios_config.json    # シナリオ定義
│
├── logs/                    # 実行結果 (JSON/CSV)
├── outputs/                 # 生成プロット
├── tests/                   # pytest (61 tests)
├── docs/                    # 設計書・I/F仕様
├── README.md                # English version
├── README.ja.md             # 日本語版（このファイル）
└── AGENTS.md                # 開発者向けコマンドリファレンス
```

---

## ドキュメント一覧

| ドキュメント | 内容 |
|---|---|
| [Governance Layer Interface](docs/architecture/governance_layer_interface.md) | ガバナンスの全API・閾値・リスク計算・拡張方法 |
| [全体アーキテクチャ](docs/architecture/overall_architecture.md) | 配備・スケーリング・ストリーム連携 |
| [Agent Interface Spec](docs/architecture/agent_interface_spec.md) | レイヤー役割・データ契約・実装優先度 |
| [詳細 I/F 仕様](docs/architecture/agent_interface_spec_detailed.md) | Kafka スキーマ・イベントトピック・API 契約 |
| [責任分界表](docs/architecture/responsibility_matrix.md) | シミュレーション側 vs 監視システム側の担当範囲 |
| [Network Visualization Handoff](docs/architecture/network_visualization_handoff.md) | ノード/エッジ JSON スキーマ |
| [Kafka 連携仕様](docs/integration/kafka_event_schema.md) | イベントトピック・パーティション・スキーマ |
| [AGENTS.md](AGENTS.md) | 開発者向けコマンドリファレンス・設定キー・テスト詳細 |
