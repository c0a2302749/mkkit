# mkkit

Web3 上の SNS を舞台に、エージェンティック DAO のふるまいをシミュレーションするプロジェクトです。\
LLM ベースの参加者エージェントが投稿・提案・議論・投票を行い、その結果をもとに信念更新や監査、将来的には外部の監視基盤との連携まで見据えています。

## 何をするプロジェクトか

- SNS 上の議論をシミュレーションする
- 複数のエージェントが提案、コメント、支持、反対、投票を行う
- そのふるまいから信念更新や影響関係を記録する
- 監査や可視化、将来的なリアルタイム検知基盤への接続を想定する

## 全体像

本プロジェクトは、単なる会話生成ではなく、次の流れを持つシミュレーション基盤です。

1. エージェントが LLM で行動を決める
2. 行動がタイムラインに記録される
3. 提案・議論・投票・信念更新がイベントとして外部に出せる
4. 監視システム側が検知・可視化する

### 構成要素

- `SimulationEngine`: シミュレーション全体の進行管理
- `AgentManager`: 各エージェントの行動決定
- `TimelineManager`: 投稿、提案、議論、投票の記録
- `EventProducer`: 外部ストリームへ送るための抽象インタフェース
- `NoopProducer`: 開発・テスト用の送信しない実装

## アーキテクチャ

ざっくりした関係は次の通りです。

```mermaid
flowchart LR
	AGT[AgentManager / LLM] --> TL[TimelineManager]
	TL --> EVT[EventProducer]
	EVT --> KAFKA[(Kafka)]
	KAFKA --> FLINK[Flink / Monitoring]
	FLINK --> REDIS[(Redis)]
	REDIS --> UI[Visualization / Dashboard]
```

詳細な設計は以下を参照してください。

- [全体アーキテクチャ](docs/architecture/overall_architecture.md)
- [参加者・監視エージェント I/F 仕様](docs/architecture/agent_interface_spec_detailed.md)
- [責任分界表](docs/architecture/responsibility_matrix.md)
- [可視化向け node/edge 例](docs/architecture/network_visualization_handoff.md)
- [Kafka / Stream 連携仕様](docs/integration/kafka_event_schema.md)

## 何ができるか

- 参加者エージェントの行動シミュレーション
- 提案と投票のライフサイクル管理
- 議論の影響から信念更新を追跡
- 監査ログや分析レポートの生成
- 将来的なストリーミング検知基盤への接続

## 使い方

実行例は `main.py` から起動します。

```bash
uv run main.py --turns 50 --agents 5 --verbose
uv run main.py --llm local --turns 10 --agents 3
uv run main.py --llm azure --turns 10 --agents 3
uv run main.py --seed 12345
```

よく使うオプション:

- `--turns`: シミュレーションのターン数
- `--agents`: エージェント数
- `--balance`: 初期トークン残高
- `--llm`: `mock` / `local` / `azure`
- `--verbose`: 詳細ログ出力
- `--seed`: 再現性のための乱数シード

### 必要な前提

- Python 3.12 以上
- `uv` もしくは同等の Python 実行環境
- LLM を使う場合は `.env` や環境変数でプロバイダ設定

## ディレクトリの見方

- `src/`: 実装本体
- `docs/`: 設計書と連携仕様
- `logs/`: シミュレーション実行結果や監査ログ
- `outputs/`: 生成物や可視化出力
- `config/`: エージェント、インセンティブ、シミュレーション設定


## ドキュメントの起点

最初に読むなら以下が分かりやすいです。

1. [全体アーキテクチャ](docs/architecture/overall_architecture.md)
2. [責任分界表](docs/architecture/responsibility_matrix.md)
3. [参加者・監視エージェント I/F 仕様](docs/architecture/agent_interface_spec_detailed.md)
4. [Kafka / Stream 連携仕様](docs/integration/kafka_event_schema.md)
