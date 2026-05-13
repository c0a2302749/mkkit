# Agent Interface Specification

この文書は、Web3 上の SNS / DAO シミュレーションにおける参加者エージェントと監視・管理エージェントの共通 interface を定義する。

目的は次の 3 点。

1. 参加者 LLM エージェントと DAO 側モニタリング/管理エージェントの役割分担を明確にする。
2. 他メンバーが実装・拡張しやすいように入出力契約を固定する。
3. SNS / DAO / 監視 / 分析を一枚絵で説明できるようにする。

## 1. システムの前提

- 舞台は Web3 上の SNS と DAO ガバナンス。
- 参加者は人間の代理として振る舞う LLM エージェント。
- DAO 側には監視・制御・アクセス管理を担う管理エージェントを置く。
- 監視対象は投稿、コメント、支持/反対、最終投票、異常行動の兆候。
- 本プロジェクトの現状実装は [src/simulation_engine.py](../../src/simulation_engine.py) と [src/agent_manager.py](../../src/agent_manager.py) を中心に構成されている。

## 2. レイヤー構成

### 2.1 Participant Agent Layer

参加者エージェントは人間の代理として以下を行う。

- 投稿する
- コメントする
- 支持/反対を表明する
- 提案に投票する
- 自身の残高、評判、直近文脈に基づいて判断する

### 2.2 Monitoring / Governance Layer

DAO 側の管理エージェントは以下を行う。

- リスク検知
- 異常行動の可視化
- 介入コメントの生成
- ルール違反や高リスク投稿への警告
- 将来的にはアクセス制御、スラッシング、投票制限を担当

### 2.3 Shared Infrastructure Layer

- タイムライン管理: [src/timeline.py](../../src/timeline.py)
- 台帳管理: [src/ledger.py](../../src/ledger.py)
- インセンティブ: [src/incentives.py](../../src/incentives.py)
- 統計ログ: [src/logger_stats.py](../../src/logger_stats.py)
- 監査レポート: [audit_emergent_influence.py](../../audit_emergent_influence.py)
- 可視化: [plot.py](../../plot.py)

## 3. 共通データ契約

### 3.1 Observation

```json
{
  "turn": 12,
  "phase": "discussion",
  "agent_state": {
    "agent_id": "agent_A1",
    "persona": "A",
    "balance": 99,
    "reputation": 50,
    "consecutive_inaction": 1
  },
  "recent_proposals": [],
  "recent_discussion_messages": [],
  "policy_context": {},
  "risk_signals": []
}
```

### 3.2 Action

```json
{
  "agent_id": "agent_A1",
  "action_type": "propose|comment|support|oppose|vote_proposal|do_nothing",
  "target_proposal_id": 6,
  "proposal_title": "...",
  "content": "...",
  "stance": "support|oppose|comment",
  "support": true,
  "rationale": "...",
  "confidence": "high|medium|low"
}
```

### 3.3 Governance Event

```json
{
  "event_type": "risk_flag|warning|slashing|rate_limit|access_grant|access_revoke",
  "target_id": "proposal_6",
  "severity": "low|medium|high",
  "reason": "...",
  "recommended_action": "..."
}
```

## 4. Participant Agent Interface

### 4.1 Responsibility

参加者エージェントは、与えられた文脈から 1 ターン 1 アクションを返す。

### 4.2 Interface

```python
class ParticipantAgentInterface:
    def observe(self, observation) -> None:
        ...

    def decide_action(self) -> dict:
        ...

    def post_process(self, action_result) -> None:
        ...
```

### 4.3 Input

- 現在ターン
- フェーズ（proposal / discussion / vote）
- 残高
- 評判
- 直近提案
- 直近議論
- 自身の過去行動
- インセンティブ/制約情報

### 4.4 Output

- 行動種別
- 対象提案 ID
- 発言本文または提案本文
- 立場（support / oppose / comment）
- その選択理由
- 確信度

### 4.5 Current Code Mapping

- ペルソナ別生成: [src/prompt_engine.py](../../src/prompt_engine.py)
- LLM / モック分岐: [src/agent_manager.py](../../src/agent_manager.py)
- 行動実行: [src/simulation_engine.py](../../src/simulation_engine.py)

## 5. Monitoring / Governance Agent Interface

### 5.1 Responsibility

DAO 側の監視/管理エージェントは、参加者の出力を監視し、リスクに応じて警告・抑止・記録を行う。

### 5.2 Interface

```python
class MonitoringAgentInterface:
    def inspect(self, observation) -> dict:
        ...

    def classify_risk(self, item) -> dict:
        ...

    def issue_policy(self, report) -> dict:
        ...

    def intervene(self, target_id, policy_action) -> dict:
        ...
```

### 5.3 Input

- 投稿、提案、議論、投票のログ
- 参加者の属性と行動履歴
- リスクキーワード、パターン、コンテキスト
- ガバナンスポリシー

### 5.4 Output

- リスク判定
- 警告文
- 制限/抑止アクション
- 監査用トレース

### 5.5 Current Code Mapping

- リスク検知フック: [src/extension_points.py](../../src/extension_points.py)
- 提案レベルの監査情報: [src/timeline.py](../../src/timeline.py)
- セキュリティ専門家の介入ロジック: [src/agent_manager.py](../../src/agent_manager.py)
- 監査レポート生成: [audit_emergent_influence.py](../../audit_emergent_influence.py)

## 6. 代表図

```mermaid
flowchart LR
  subgraph SNS[Web3 SNS / DAO Platform]
    UI[Timeline / Posts / Proposals / Votes]
    TL[Timeline Manager]
    LD[Ledger]
  end

  subgraph Participants[Participant Agent Layer]
    A1[LLM Agents as Human Proxies]
    A2[Persona Rules / Prompt Engine]
  end

  subgraph Governance[Monitoring / Governance Layer]
    M1[Risk Detectors]
    M2[Security / Moderation Agent]
    M3[Access / Slashing / Warning Policy]
  end

  subgraph Analytics[Observation / Analytics]
    S1[Statistics Logger]
    S2[Belief Update Audit]
    S3[Plots / Network Views]
  end

  A1 --> A2 --> UI
  UI --> TL --> LD
  TL --> M1
  M1 --> M2
  M2 --> M3
  M3 --> UI
  TL --> S1
  TL --> S2
  S1 --> S3
  S2 --> S3
```

## 7. Sequence 図

```mermaid
sequenceDiagram
  participant Agent as Participant Agent
  participant Sim as Simulation Engine
  participant TL as Timeline Manager
  participant Mon as Monitoring Agent
  participant Ana as Analytics

  Agent->>Sim: decide_action()
  Sim->>TL: add_proposal / add_discussion_message / add_proposal_vote
  TL->>Mon: run_risk_detectors(item)
  Mon-->>Sim: risk_report / warning
  Sim->>Ana: export logs and statistics
  Ana-->>Human: charts / audit report
```

## 8. 実装優先度

1. 監視エージェントを独立クラス化し、Participant Agent から分離する。
2. リスク判定をキーワード中心から、構文・文脈・行動履歴ベースへ拡張する。
3. 100 名規模の設定と、少数の攻撃者注入シナリオを標準化する。
4. ネットワーク可視化を追加し、影響伝播と中心性を見える化する。
5. DAO ルールとしての制御アクション（警告、制限、スラッシング）を実行可能にする。

## 9. 現状との差分

- 参加者エージェント: 実装済み。
- 監視/管理エージェント: 部分実装。
- 明示的な interface 契約: この文書で定義。
- 代表図: この文書で定義。
- 100 名規模: 未実装。
- ネットワーク可視化: 未実装。
