# 全体アーキテクチャ（配備・スケール詳細）

目的: エージェンティックDAO シミュレーションをクラウド/オンプレのストリーム基盤と連携し、リアルタイム検知・可視化・監査を実現する。ここでは、どのコンポーネントを独立配備するか、どこを水平分割するか、初期スケールをどう置くかを明確化する。

## 構成要素

- Simulation（`mkkit`）: `SimulationEngine`、`AgentManager`、`GovernanceLayer`、`OpinionDynamicsEngine`、`TimelineManager`。LLM エージェント（`llm_local`/`llm_azure`/`llm_mock`）を用いて投稿・提案・投票をシミュレート。イベントは `EventProducer` を通じて外部へ送出。
  - Governance 層の API 詳細 → [`governance_layer_interface.md`](./governance_layer_interface.md)
- Event Bus: Kafka（topic: `proposals`, `discussion_messages`, `votes`, `belief_updates`, `risk_flags`）。イベントの分散キーは `agent_id` または `proposal_id`。
- Stream Processor: Flink（または Kafka Streams）で検知ルール（10s スライディング窓等）を実行。検知結果は Redis と Kafka に出力。
- Storage / Cache: Redis（検知結果、メトリクス、UI キャッシュ）。
- UI / API: Flask（軽量ダッシュボード）、2s ポーリングで Redis を参照。
- Monitoring / Audit: ログ収集（ファイル/ELK）、監査レポート生成（`audit_emergent_influence.py`）。
- Control Plane: 環境変数、Secrets、監視設定、デプロイ定義（Docker Compose / Kubernetes）。

## デプロイ配置（論理図）

### 論理構成

```mermaid
flowchart LR
  subgraph Client[Client / UI]
    BROWSER[Browser]
    FLASK[Flask Dashboard]
  end

  subgraph Stream[Streaming & Detection]
    KAFKA[(Kafka Cluster)]
    FLINK[Flink Job\nparallelism=N]
    REDIS[(Redis)]
  end

  subgraph Sim[Simulation Tier]
    SIM[SimulationEngine]
    GOV[GovernanceLayer]
    OD[OpinionDynamics]
    AGT[AgentManager]
    TL[TimelineManager]
  end

  subgraph LLM[LLM Tier]
    LOCAL[llm_local]
    AZURE[llm_azure]
    MOCK[llm_mock]
  end

  SIM --> GOV
  SIM --> OD
  GOV -->|W| OD
  OD -->|updated R_i, O_i| AGT
  SIM --> AGT
  AGT --> LOCAL
  AGT --> AZURE
  AGT --> MOCK
  TL -->|publish events| KAFKA
  SIM -->|belief updates| KAFKA
  KAFKA -->|consume| FLINK
  FLINK -->|risk flags| KAFKA
  FLINK -->|cache write| REDIS
  REDIS -->|poll| FLASK
  FLASK --> BROWSER
```

### 配備単位

- Simulation Tier: 1 プロセスまたは複数ワーカー（試験環境は 1、負荷試験は複数）
- Kafka: 3 broker 以上（本番）、1 broker（ローカル開発）
- Flink: JobManager 1 + TaskManager 複数（ジョブ数に応じてスケール）
- Redis: 1 primary + 1 replica（本番）、1 インスタンス（開発）
- Flask UI: 1〜2 インスタンス（読み取り専用なら水平増設可）

## スケール要件

### 1. シミュレーション層

- 目安: 1 agent あたり 1〜3 イベント/turn。turn 数が増えても burst は短時間に集中するため、Producer は non-blocking を優先。
- スケール指標: `num_agents × turn_rate × message_length`。LLM 呼び出しが支配的なため、CPU よりも LLM 待ち時間がボトルネックになりやすい。
- 推奨: エージェント数が 50 を超える場合は、LLM 呼び出しの並列度を制御し、`TimelineManager` への書き込みとイベント publish を分離する。

### 2. Kafka 層

- 初期値（開発）: 1 broker / 1 partition/topic / replication factor 1
- 初期値（検証）: 3 brokers / 3 partitions for `discussion_messages`, 1〜3 partitions for others / replication factor 3
- 分散キー:
  - `discussion_messages`: `proposal_id` か `speaker_id`
  - `votes`: `proposal_id`
  - `belief_updates`: `agent_id`
- 目安: 1 topic あたり consumer lag が持続的に増える場合は partition 数または consumer parallelism を増やす。

### 3. Flink 層

- 初期 parallelism: 1〜2（開発）、4〜8（検証）、本番は Kafka partition 数に合わせる。
- ルール処理: 10 秒スライディング窓、イベント時間ベース、遅延許容 1〜3 秒。
- 背圧が出る場合: window 集約のサンプリング率を下げるか、rule ごとにジョブを分割する。

### 4. Redis / UI 層

- Redis は検知結果の最新状態のみ保持し、履歴は Kafka/ログに委ねる。
- UI は 2 秒ごとにポーリングし、表示は直近 20 件程度に制限する。
- 横展開は UI 読み取り負荷が上がった時のみ実施。

### 5. 可観測性

- 最低限のメトリクス: Kafka consumer lag、Flink job throughput/latency、Redis write latency、Simulation の turn/sec。
- アラート: consumer lag の持続増加、Flink checkpoint 失敗連続、Simulation publish 失敗率の増加。

## 推奨サイジング（最初の目安）

| 環境 | Simulation | Kafka | Flink | Redis | UI |
|---|---:|---:|---:|---:|---:|
| 開発 | 1 プロセス / 2 vCPU / 2-4GB | 1 broker | 1 TaskManager | 1 instance | 1 instance |
| 検証 | 2-4 worker / 4-8 vCPU | 3 brokers / 3 partitions | 1 JobManager + 2 TaskManager | 1 primary + 1 replica | 1-2 instances |
| 本番 | 負荷に応じて水平分割 | 3+ brokers / RF=3 | parallelism = partition 数に追従 | HA 構成 | 2+ instances |

## 運用上の留意点

- イベント送出は非阻害（失敗してもシミュレーションは継続）。再試行とバッファリングは Producer 側で管理する。
- 本番では TLS/SASL、メトリクス（Prometheus）、ログ集約を必須とする。
- スキーマ変更は後方互換を維持するため `version` フィールドまたは topic 切替を使用する。
- 再現性が必要な実験では、`random_seed` とイベント時刻の基準を固定する。
