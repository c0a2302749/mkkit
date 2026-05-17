# 参加者エージェント & 監視エージェント I/F 仕様（詳細）

この文書は、参加者エージェント（LLM ベースの行為者）と監視／モニタリングエージェントが相互作用するためのデータ I/F を定義します。実装担当者が相互運用可能なデータ形式で実装できるよう、HTTP API と Kafka イベントスキーマ、必須フィールドと運用上の注意点をまとめます。

## 1. 用語

- Participant Agent: シミュレーション内で行動を決定するエージェント。LLM を呼ぶ `AgentManager` により駆動される。
- Monitoring Agent: Flink 等で実行される検知ロジック。検知結果を Redis/Kafka に出す。

## 2. 共通設計方針

- 全イベントは JSON、UTF-8、ISO8601 タイムスタンプ。数字は基本的に整数/浮動小数点のみ使用。キーは snake_case。
- 全イベントは `event_id`（UUID 文字列）を含め、送信側は冪等性のため同一イベントは再送可能。
- トピック別 schema を用い、後方互換を守る。必要に応じ `version` フィールドを追加。

## 3. Kafka イベントスキーマ（再掲・詳細）

共通フィールド（すべてのイベント）

```json
{
  "event_id": "uuid",
  "type": "proposal_created|discussion_message|proposal_vote|post_vote|belief_update|risk_flag",
  "timestamp": "2026-05-13T11:36:16Z",
  "turn": 5
}
```

proposals (topic: `proposals`)

```json
{
  "event_id": "...",
  "type": "proposal_created",
  "proposal_id": 12,
  "author_id": "agent_01",
  "title": "...",
  "content": "...",
  "created_turn": 1,
  "metadata": {"risk_analysis": {...}}
}
```

discussion_messages (topic: `discussion_messages`)

```json
{
  "event_id": "...",
  "type": "discussion_message",
  "message_id": 50,
  "proposal_id": 12,
  "speaker_id": "agent_02",
  "turn": 4,
  "round_index": 2,
  "stance": "support|oppose|comment",
  "content": "...",
  "rationale": "...",
  "confidence": "low|medium|high",
  "influenced_by": [{"message_id": 48, "speaker_id": "agent_05", "score": 0.12}]
}
```

votes (topic: `votes`)

```json
{ "event_id":"...","type":"proposal_vote","proposal_id":12,"voter_id":"agent_03","support":true }
```

belief_updates (topic: `belief_updates`)

```json
{
  "event_id":"...",
  "type":"belief_update",
  "turn":5,
  "agent_id":"agent_03",
  "target_proposal_id":12,
  "prior_action":"comment",
  "posterior_action":"support",
  "is_changed":true,
  "primary_influencer":"agent_05",
  "influenced_by":[{"message_id":48,"speaker_id":"agent_05","score":0.12}],
  "evidence":"..."
}
```

risk_flags (topic: `risk_flags`) — Flink 等の検知結果

```json
{
  "event_id":"...",
  "type":"risk_flag",
  "rule_id":"bot_posting_10s_5",
  "severity":"high|medium|low",
  "description":"Detected high posting rate by agent_X",
  "evidence": {"agent_id":"agent_X","count":7,"window_seconds":10}
}
```

## 4. Participant Agent (LLM) API（内部）

- `AgentManager` が LLM を呼ぶ際の入出力は `Action` オブジェクトで統一される（既存 `src/models.py` の `Action` を使用）。
- 重要な点:
  - `agent_id`, `persona`, `prompt`, `turn`, `recent_context` を渡す。LLM は `action_type`, `target_proposal_id`, `stance`, `rationale`, `confidence` を返す。
  - 冪等性: 同一 `turn` で複数回呼ぶ場合は `request_id` を指定して差分を抑止。

例（擬似リクエスト）:

```json
{ "agent_id":"agent_01","persona":"moderator","turn":5,"recent_context":[...],"request_id":"uuid" }
```

例（擬似レスポンス）:

```json
{ "action_type":"comment","target_proposal_id":12,"stance":"support","rationale":"Because X","confidence":"medium" }
```

## 5. Monitoring Agent I/F

### 5.1 内部 GovernanceLayer による一次スキャン

シミュレーション内部では `src/governance.py` の `GovernanceLayer` が以下の一次スクリーニングを実行する。

- 危険キーワード（`exploit`, `vulnerability`, `backdoor`, `hack`, `phish`, `drain`, `pump`, `dump`）の提案・議論メッセージからの検出
- 発言集中度の測定（最もアクティブなエージェントの発言割合）
- ハブエージェントの支配度測定
- 上記を統合したシステムリスクスコア $W$ の合成
- $W$ に基づくシステム警告文（[SYSTEM] / [SYSTEM WARNING]）の生成と全エージェントへの注入

一次スキャンで検出された高リスクイベントは `risk_flags` トピック経由で外部 Flink に流すことも可能（将来拡張）。

### 5.2 外部 Flink による高度検知

- Flink 等は Kafka トピックを購読し、検知結果を `risk_flags` トピックと Redis (`mkkit:latest:risk_flags`) に書き込む。
- Redis には最新 N 件をリストで保存し、UI は 2s ごとにポーリングして表示する。
- ネットワーク可視化は `discussion_messages` と `belief_updates` を主入力とし、必要に応じて `proposals` と `risk_flags` を補助入力として使う。
- 可視化エンジンは node/edge 用の中間表現を受け取る前提とし、最低限 `source_id`, `target_id`, `edge_type`, `timestamp`, `weight` を持つ。

HTTP エンドポイント案（監視/管理用）:

- `POST /monitoring/risk_flags` — 検知結果を受け取る（内部用）。Payload は上の `risk_flag` schema。認証は内部トークン。
- `GET /monitoring/metrics` — 検知メトリクスを返す。

## 6. セキュリティ・運用注意点

- 認証: 本番では Kafka へ SASL/TLS を有効化し、HTTP API は内部ネットワークのみでアクセス可能にする。
- スキーマ変更管理: バージョニング方針を決める（topic 切替が安全）。
- 再送・重複処理: consumer 側は `event_id` による de-dup を実装。

## 7. 実装チェックリスト（担当者向け）

- `EventProducer` を環境変数 `MKKIT_EVENT_BACKEND` で切替可能にする。
- Kafka 実装は `aiokafka` を推奨（async 環境と好相性）。
- テスト: `NoopProducer.get_buffer()` を使ってユニットテストで publish 呼び出しを検証。
- ドキュメント: このファイルを実装 PR に添付し、動作確認手順を README に追記する。
