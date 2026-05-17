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

### 2.2 Governance Layer

DAO 側のガバナンス層（`GovernanceLayer`）は以下を行う。

- 提案テキスト・議論メッセージからのリスクキーワードスキャン
- 発言集中度・ハブ支配度の計測によるシステムリスクスコア $W$ の算出
- リスクスコアに応じたシステム警告文の生成（全エージェントのプロンプトに注入）
- 意見動学モデル（$W \to R_i \to O_i$）を通じたエージェント行動への間接的影響
- 将来的にはアクセス制御、スラッシング、投票制限を担当

**設計上の決定**: Security Expert は通常エージェントとして振る舞う（persona パラメータ `w_sys` / `beta` でリスク感受性を表現）。システム警告の発行は Governance 層が一元管理する。

> Governance 層の詳細な API・設定・拡張方法は別文書 → [`governance_layer_interface.md`](./governance_layer_interface.md)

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

## 5. Governance Agent Interface

### 5.1 Responsibility

DAO 側のガバナンス層（`GovernanceLayer`）は、参加者の出力を監視し、リスクスコア $W$ を算出、全エージェントにシステム警告を注入する。

### 5.2 Interface

```python
class GovernanceLayer:
    def compute_system_risk_score(self, state, social_graph=None) -> float:
        ...

    def build_system_warning(self, risk_score, details=None) -> str:
        ...

    def get_summary(self) -> dict:
        ...
```

### 5.3 Input

- 全提案（タイトル＋内容）
- 全議論メッセージ
- ソーシャルグラフ（フォロワー関係）
- 過去のリスクスコア履歴

### 5.4 Output

- システムリスクスコア $W$（0.0〜1.0）
- システム警告文（`[SYSTEM] Caution: ...` / `[SYSTEM WARNING] ...`、閾値は設定ファイルで調整可能）
- サマリー情報（履歴付き）

### 5.5 Current Code Mapping

- リスク検知・スコア合成・警告生成: [src/governance.py](../../src/governance.py)
- 提案レベルの監査情報: [src/timeline.py](../../src/timeline.py)
- システム警告のエージェントプロンプト注入: [src/agent_manager.py](../../src/agent_manager.py) / [src/prompt_engine.py](../../src/prompt_engine.py)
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

  subgraph Governance[Governance Layer]
    G1[Risk Detection: keywords / concentration / hub dominance]
    G2[System Risk Score W]
    G3[System Warning Injection → All Agents]
  end

  subgraph Analytics[Observation / Analytics]
    S1[Statistics Logger]
    S2[Belief Update Audit]
    S3[Plots / Network Views]
  end

  A1 --> A2 --> UI
  UI --> TL --> LD
  TL --> G1
  G1 --> G2
  G2 --> G3
  G3 -.->|system_warning injected| A1
  TL --> S1
  TL --> S2
  S1 --> S3
  S2 --> S3
```

## 7. Sequence 図

```mermaid
sequenceDiagram
  participant Gov as Governance Layer
  participant OD as Opinion Dynamics
  participant Agent as Participant Agent
  participant Sim as Simulation Engine
  participant TL as Timeline Manager
  participant Ana as Analytics

  Note over Gov,TL: Turn start: Governance computes W
  Gov->>Gov: compute_system_risk_score(state, graph)
  Gov-->>OD: W = {risk_score}

  Note over OD,Agent: Opinion update (W → R_i → O_i)
  OD->>OD: update_risk_perception(W)
  OD-->>Agent: updated R_i, O_i

  Note over Agent,TL: Agent decides with system warning
  Gov-->>Agent: system_warning (if W > threshold)
  Agent->>Sim: decide_action()
  Sim->>TL: add_proposal / add_discussion_message / add_proposal_vote

  Note over Sim,Ana: After action: statistics
  Sim->>Ana: export logs and statistics
  Ana-->>Human: charts / audit report
```

## 8. 実装優先度

1. ~~監視エージェントを独立クラス化し、Participant Agent から分離する。~~ **→ 完了（`GovernanceLayer` として独立）**
2. リスク検知をキーワード中心から、頻度・関係構造・意味内容の3軸へ拡張する（フェーズ2実装予定）。
3. ~~100 名規模の設定と、少数の攻撃者注入シナリオを標準化する。~~ **→ 完了（`max_agents: 100`, `agitator_ratio` + `PersonaType.AGITATOR`）**
4. ~~ネットワーク可視化を追加し、影響伝播と中心性を見える化する。~~ **→ 完了（`network_viz.py` + `plot_network.py`）**
5. DAO ルールとしての制御アクション（自動スラッシング、投票制限）を実行可能にする。

## 9. 現状との差分

- 参加者エージェント: 実装済み。
- ガバナンス層（`GovernanceLayer`）: **実装済み**（リスクキーワードスキャン + 発言集中度 + ハブ支配度 → システム警告注入）
- 意見動学モデル（$W \to R_i \to O_i$）: **実装済み**（ガバナンスの $W$ を `_update_opinions` でエージェントの $R_i$ に反映）
- Security Expert 特権ロジック: **削除済み**（persona パラメータで自然にリスク感受性を表現）
- 明示的な interface 契約: この文書で定義。
- 代表図: この文書で定義。
- 100 名規模: **実装済み**（`max_agents: 100`, エージェント定義を循環、`agitator_ratio` で扇動者注入可能）
- ネットワーク可視化: **実装済み**（`network_viz.py` JSON + `plot_network.py` PDF）
