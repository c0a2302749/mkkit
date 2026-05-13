# ネットワーク可視化担当者向け I/F 例

この文書は、可視化担当者がそのまま受け取って実装できるように、node / edge の JSON 例を定義します。\
入力元は主に `discussion_messages` と `belief_updates` で、必要に応じて `proposals` と `risk_flags` を補助的に使います。

## 1. 目的

- シミュレーション内の関係性をグラフとして可視化する。
- ノードはエージェントや提案、エッジは発言・影響・支持/反対の関係を表す。
- 受け側はこの JSON をそのまま可視化エンジンに流せることを目標にする。

## 2. 共通ルール

- JSON は UTF-8。
- 時刻は ISO8601。
- ID は文字列で統一する。
- `event_id` は冪等性のため必須。
- `version` を追加しても後方互換を壊さない。

## 3. Node 例

各ノードは以下の情報を持ちます。`node_type` で描画スタイルを切り替え、`label` と `status`/`risk_level` で色分けしてください。

### 3.1 Agent Node

**何か**: シミュレーション内のエージェント。
**描画ヒント**: 円、色は reputation で段階化（高いほど濃い）、サイズは influence 度合い。

```json
{
  "version": 1,
  "event_id": "8e6e0b8b-6b77-4f9b-9b2a-1d8d3ec3f100",
  "node_type": "agent",
  "node_id": "agent_03",
  "label": "agent_03",
  "persona": "moderator",
  "reputation": 72,
  "balance": 115,
  "status": "active",
  "timestamp": "2026-05-13T11:36:16Z"
}
```

**フィールド意味**: `node_type` = "agent" (描画スタイル)、`label` = 表示名、`reputation` = 信頼度指標 (色濃淡)、`persona` = ツールチップ表示、`status` = 失効判定。

### 3.2 Proposal Node

**何か**: シミュレーション内の提案。議論の中心。
**描画ヒント**: 四角、色は `risk_level` で段階化（低=青、中=黄、高=赤）。

```json
{
  "version": 1,
  "event_id": "b1bcf8fd-4b5f-4f5a-9e59-2d1b3b5b2f55",
  "node_type": "proposal",
  "node_id": "proposal_12",
  "label": "proposal_12",
  "author_id": "agent_01",
  "title": "Improve moderation policy",
  "status": "active",
  "risk_level": "low",
  "timestamp": "2026-05-13T11:36:18Z"
}
```

**フィールド意味**: `node_type` = "proposal" (四角描画)、`risk_level` = 色分け根拠、`title` = ノード表示、`author_id` = ホバー表示。

## 4. Edge 例

各エッジは関係性を表します。`edge_type` で描画スタイルを切り替え、`weight` で太さを、`label`/`severity` で色を決めてください。

### 4.1 Discussion Edge

**何か**: エージェント A が提案 X に対して発言した関係。
**描画ヒント**: agent → proposal への実線矢印、色は stance (support=緑、oppose=赤、comment=灰)、太さは weight。

`discussion_messages` から生成。

```json
{
  "version": 1,
  "event_id": "f0cdb4a5-7f4f-44d2-93e1-55f5b9c451c1",
  "edge_type": "discussion",
  "source_id": "agent_02",
  "target_id": "proposal_12",
  "label": "support",
  "weight": 0.73,
  "confidence": "medium",
  "timestamp": "2026-05-13T11:36:20Z",
  "message_id": 50,
  "round_index": 2
}
```

**フィールド意味**: `label` = 色分け (stance)、`weight` = 太さ、`confidence` = ツールチップ表示。

### 4.2 Influence Edge

**何か**: エージェント A がエージェント B の立場を変えた関係。世論操作の追跡に重要。
**描画ヒント**: agent → agent への破線矢印、色は primary_influencer (濃=主要、淡=補助)、太さは weight。

`belief_updates` から生成。

```json
{
  "version": 1,
  "event_id": "98db4f39-7c3d-4b2f-a83b-5b1d7f4c4a7e",
  "edge_type": "influence",
  "source_id": "agent_05",
  "target_id": "agent_03",
  "label": "support_shift",
  "weight": 0.61,
  "confidence": "high",
  "timestamp": "2026-05-13T11:36:21Z",
  "proposal_id": 12,
  "primary_influencer": true
}
```

**フィールド意味**: `primary_influencer` = 色濃淡、`weight` = 太さ、`proposal_id` = フィルタ用。

### 4.3 Risk Edge

**何か**: リスク検知システムがエージェント/提案を「異常」と判定した関係。
**描画ヒント**: 赤い破線、太さは固定 (1.0)、色は severity (高=濃赤)。

`risk_flags` から生成。

```json
{
  "version": 1,
  "event_id": "e7f4a3b6-0a2e-4f9d-8fd0-6d7a1d0a9df2",
  "edge_type": "risk",
  "source_id": "agent_07",
  "target_id": "risk_flag_bot_like_behavior",
  "label": "flagged",
  "weight": 1.0,
  "severity": "high",
  "timestamp": "2026-05-13T11:36:22Z",
  "rule_id": "bot_posting_10s_5"
}
```

**フィールド意味**: `severity` = 色濃淡、`rule_id` = 検知ルール特定 (ツールチップ)。

## 5. 入力変換ルール

- `discussion_messages` → agent node + proposal node + discussion edge
- `belief_updates` → agent node + agent node + influence edge
- `proposals` → proposal node
- `risk_flags` → risk node + risk edge

## 6. 最低限の受入条件

- 可視化担当者は `node_type` と `edge_type` だけで描画方針を決められる。
- 追加属性が来ても無視できる。
- ノード/エッジは別ストリームでも同一ストリームでもよいが、`event_id` と `version` は必須。

## 7. 実装メモ

- 可視化担当者はこの JSON を直接 UI で使ってよい。
- もしプロトタイプを早く作るなら、`discussion_messages` をエッジに変換するところから始めるとよい。
