# Kafka / Stream Integration: Event Schema & Integration Points

この文書は、`mkkit` シミュレーションと外部ストリーム基盤（Kafka / Flink / Redis / Web UI）を結合するための設計書です。実装担当者が迷わないように、topic 定義、イベントスキーマ、パブリッシュ箇所、検知ルール案をまとめます。

## 1. 目的

- シミュレーション内の重要な出来事（提案作成、議論メッセージ、投票、信念更新）を外部ストリームへ非同期に流す。
- Flink 等でリアルタイム検知（例: 10 秒窓で投稿数が閾値超過 → Bot 検出）を行う。
- 検知結果を Redis に保存してダッシュボードで可視化する。

## 2. Topics

- `proposals` — 提案作成イベント
- `discussion_messages` — 議論メッセージ（comment/support/oppose）
- `votes` — 投票（proposal_vote / post_vote）
- `belief_updates` — 信念更新（エージェントの立場変化）
- 将来的: `risk_flags`, `audit_events`

## 3. イベントスキーマ（例）

各フィールドの意味を以下に説明します。なぜこの情報が必要かを理解すると、実装が進めやすくなります。

### proposals

**何か**: 新しい提案が作成されたときに発行される。議論の対象となる提案オブジェクト。
**用途**: Flink で提案の総数を集計、可視化で提案ノードの作成、監査ログに記録。

```json
{
  "type": "proposal_created",
  "proposal_id": 5,
  "author_id": "agent_whale",
  "title": "...",
  "content": "...",
  "created_turn": 1,
  "timestamp": "2026-05-13T11:36:16.00",
  "metadata": {}
}
```

**フィールド解説**:
- `proposal_id`: 提案の一意識別子。他イベント（投票・議論）で参照される。
- `author_id`: 提案者のエージェント ID。提案者を追跡するのに必須。
- `title`: 提案のタイトル。可視化やダッシュボードに表示。
- `content`: 提案の本文。影響分析や監査のため。
- `created_turn`: シミュレーションのターン数。時系列分析に使用。
- `metadata`: リスク分析結果など、拡張フィールド用。後方互換性維持。

### discussion_messages

**何か**: 提案に対するエージェントの発言。comment、support、oppose のいずれかの stance を持つ。
**用途**: Flink で 10 秒窓ボット検知、belief_update の影響源特定、ネットワーク可視化の discussion edge。

```json
{
  "type": "discussion_message",
  "message_id": 18,
  "proposal_id": 5,
  "speaker_id": "agent_A1",
  "turn": 4,
  "round_index": 3,
  "stance": "support",
  "content": "...",
  "rationale": "...",
  "confidence": "medium",
  "timestamp": "2026-05-13T11:36:18.00"
}
```

**フィールド解説**:
- `message_id`: 発言の一意識別子。重複検知（event_id と併用）に使用。
- `proposal_id`: どの提案に対する発言か。discussion edge の target に使用。
- `speaker_id`: 発言者のエージェント ID。ボット検知（同一ユーザの多数投稿検知）に使用。
- `stance`: comment / support / oppose のいずれか。信念変化の因果を追跡。
- `round_index`: 議論ラウンド。同一提案内での議論の段階を示す。
- `confidence`: 発言の自信度。影響スコア計算に使用（高いほどスコア上昇）。
- `rationale`: 発言理由。監査と belief_update の根拠に使用。

### votes

**何か**: 最終投票。提案に対するエージェントの支持/反対を記録。
**用途**: 提案の可決/否決判定、Flink で投票パターン分析。

```json
{
  "type": "proposal_vote",
  "proposal_id": 6,
  "voter_id": "agent_A1",
  "support": true,
  "timestamp": "..."
}
```

**フィールド解説**:
- `voter_id`: 投票者のエージェント ID。投票パターン分析に使用。
- `support`: true なら支持、false なら反対。提案の可決/否決判定に使用。

### belief_updates

**何か**: エージェントの立場（支持/反対）が変わった（または変わらなかった）ことを記録。信念更新の根拠（誰の発言で変わったか）も含む。
**用途**: 世論形成の追跡、影響関係の分析、可視化の influence edge、監査対象。

```json
{
  "type": "belief_update",
  "turn": 5,
  "agent_id": "agent_A1",
  "target_proposal_id": 6,
  "prior_action": "comment",
  "posterior_action": "support",
  "is_changed": true,
  "primary_influencer": "agent_C",
  "influenced_by": [{"message_id": 50, "speaker_id": "agent_C", "score": 0.16}],
  "evidence": "..."
}
```

**フィールド解説**:
- `prior_action`: 変更前の立場。これが changed 判定の基準。
- `posterior_action`: 変更後の立場。新しい信念状態。
- `is_changed`: true なら立場が変わった。Flink で「急激な信念変化」の異常検知に使用。
- `primary_influencer`: 最も影響を与えたエージェント。世論操作の追跡に重要。
- `influenced_by`: 影響元の候補リスト。スコア順。可視化で influence edge の重みに使用。
- `evidence`: 変更の根拠テキスト。監査ログで「なぜ立場が変わったか」を確認。

## 4. Publish ポイント（コード上）

- `TimelineManager.add_proposal` → `proposals` topic
- `TimelineManager.add_discussion_message` → `discussion_messages` topic
- `TimelineManager.add_proposal_vote` / `add_vote` → `votes` topic
- `SimulationEngine._track_belief_updates` → `belief_updates` topic

上記は既に `src/streams.py` の `get_event_producer().publish(...)` 経由で送信されます。現行実装は NoopProducer（stdout 書き出し）ですが、ここを Kafka 実装に差し替えます。

## 5. Flink 側の検知ルール（暫定）

- ルール A (Bot 投稿): `discussion_messages` を 10 秒スライド窓で集計し、同一 speaker_id が 10 秒で >=5 件を検出 → emit `risk_flag` (severity=high)
- ルール B (Burst 投稿): 任意の speaker の投稿数合計が 10 秒で >=10 → emit `risk_flag` (severity=medium)
- ルール C (リスク語彙連鎖): `discussion_messages` の content にリスクキーワードが連続して N 件以上出現した場合 → severity=medium
- ルール D (急激な信念変化): `belief_updates` における is_changed の発生頻度が短時間で集中 → 異常な世論操作の兆候

Flink は検知時に Redis と Kafka 両方へ結果を出し、Web UI は Redis をポーリングして 2 秒ごとに更新します。

## 6. Redis キー設計（例）

- `mkkit:latest:risk_flags` — list (recent N 件の検知)（JSON配列）
- `mkkit:agent:{agent_id}:recent_count` — sliding window のカウンタ（TTLつき）
- `mkkit:metrics:posting_rate` — 時系列メトリクス (TSDB 併用も可)

## 7. Developer 手順（最小構成で動かす）

1. 実装担当: `src/streams.py` に KafkaProducer 実装を追加し `get_event_producer()` が env で切替できるようにする。
   - 例: MKKIT_EVENT_BACKEND=kafka
2. Kafka を Docker Compose で立てる（zookeeper, broker）。
3. Flink ジョブを作成して上のルールを実装し、Kafka の topic を購読する。
4. Flink 検知結果を Redis に書き込む。
5. Web UI を Redis 参照に差し替え、2 秒毎に最新検知を表示。

## 8. 既存コードとのマッピング

- Producer: `src/agent_manager.py` / LLM の出力がイベントの元になる（議論メッセージ）。
- イベント送信: `src/timeline.py` と `src/simulation_engine.py` に差し込み済み。
- 設計書: `docs/integration/kafka_event_schema.md`（このファイル）

## 9. 次のステップ提案

1. Kafka 実装を `src/streams.py` に追加（Confluent / aiokafka）。
2. Docker Compose で Kafka / Zookeeper / Redis / Flink の最小環境を用意する。
3. Flink ジョブを開発して検知ルールを実装し、テストシナリオを作る。
4. UI 側で Redis の表示を追加する。
