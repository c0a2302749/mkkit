"""
軽量イベントプロデューサインタフェース

目的: Kafka や他のメッセージバスを差し込むための薄い抽象層を提供する。

使い方:
  from src.streams import get_event_producer
  producer = get_event_producer()
  producer.publish(topic, event_dict)

実運用では Kafka プロバイダ実装をここに追加し、環境変数で切り替えてください。
"""
from __future__ import annotations

import json
import os
import queue
import sys
import textwrap
from datetime import datetime
from typing import Any, Dict, List


class EventProducer:
    """イベントプロデューサのインタフェース"""

    def publish(self, topic: str, event: Dict[str, Any]) -> None:
        raise NotImplementedError()


class NoopProducer(EventProducer):
    """デフォルト実装: stdout に出すだけのプロデューサ（テスト/ローカル用）"""

    def __init__(self):
        self._buffer: List[Dict[str, Any]] = []

    def publish(self, topic: str, event: Dict[str, Any]) -> None:
        record = {"topic": topic, "event": event}
        # append internal buffer for tests
        self._buffer.append(record)
        # also write a short log to file if LOG_EVENTS env is set
        if os.getenv("MKKIT_LOG_EVENTS"):
            out_dir = os.getenv("MKKIT_LOG_DIR", "logs")
            fname = os.path.join(out_dir, "events_stream.log")
            try:
                with open(fname, "a", encoding="utf-8") as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
            except Exception:
                # fallback to stdout
                print("EVENT:", json.dumps(record, ensure_ascii=False))
        else:
            print("EVENT:", topic, json.dumps(event, ensure_ascii=False))

    def get_buffer(self) -> List[Dict[str, Any]]:
        return list(self._buffer)


_GLOBAL_PRODUCER: EventProducer | None = None


def get_event_producer() -> EventProducer:
    """グローバルプロデューサを返す。将来的に Kafka 実装に差し替え可能。"""
    global _GLOBAL_PRODUCER
    if _GLOBAL_PRODUCER is None:
        # TODO: add real Kafka/Confluent implementation and env switch
        _GLOBAL_PRODUCER = NoopProducer()
    return _GLOBAL_PRODUCER


def set_event_producer(producer: EventProducer) -> None:
    """テストやランタイムでプロデューサを差し替えるために公開"""
    global _GLOBAL_PRODUCER
    _GLOBAL_PRODUCER = producer


class WebStreamingProducer(NoopProducer):
    """Web SSE 配信用プロデューサ

    シミュレーション中のイベントを thread-safe な queue.Queue に積み、
    HTTP サーバの SSE エンドポイントからブラウザに配信する。
    全イベントを内部バッファにも保持し、初期データ要求に応える。
    """

    def __init__(self, q: queue.Queue, max_buffer: int = 2000):
        super().__init__()
        self._queue = q
        self._buffer: List[Dict[str, Any]] = []
        self._max_buffer = max_buffer
        self._running = True

    def publish(self, topic: str, event: Dict[str, Any]) -> None:
        # stdout logging (via NoopProducer)
        print("EVENT:", topic, json.dumps(event, ensure_ascii=False))
        record = {"topic": topic, "event": event}
        self._buffer.append(record)
        if len(self._buffer) > self._max_buffer:
            self._buffer.pop(0)
        if self._running:
            try:
                self._queue.put_nowait(record)
            except queue.Full:
                pass

    def get_initial_data(self, limit: int = 50) -> Dict[str, List]:
        """直近の proposals / discussion_messages を返す"""
        proposals = []
        discussions = []
        for item in self._buffer[-limit:]:
            t = item["topic"]
            if t == "proposals":
                proposals.append(item["event"])
            elif t == "discussion_messages":
                discussions.append(item["event"])
        return {"proposals": proposals, "discussions": discussions}

    def mark_ended(self) -> None:
        self._running = False
        try:
            self._queue.put_nowait({"topic": "system", "event": {"type": "simulation_end"}})
        except queue.Full:
            pass


class CLIStreamingProducer(NoopProducer):
    """CLI向けストリーミング出力を行うプロデューサ

    `discussion_messages` トピックを見やすく整形して標準出力に逐次表示します。
    小規模の実行やデバッグ、デモ表示向け。
    """

    def __init__(self, show_topic: bool = False):
        super().__init__()
        self.show_topic = show_topic
        self.max_len = int(os.getenv("MKKIT_STREAM_MAX_LEN", "200"))
        self.wrap_width = int(os.getenv("MKKIT_STREAM_WRAP", "100"))
        self.use_color = sys.stdout.isatty() and not os.getenv("MKKIT_NO_COLOR")

        # ANSI colors
        self.C = {
            "reset": "\033[0m" if self.use_color else "",
            "bold": "\033[1m" if self.use_color else "",
            "cyan": "\033[36m" if self.use_color else "",
            "green": "\033[32m" if self.use_color else "",
            "yellow": "\033[33m" if self.use_color else "",
            "red": "\033[31m" if self.use_color else "",
        }
        self._last_turn = None

    def _shorten(self, text: str) -> str:
        if len(text) <= self.max_len:
            return text
        return text[: self.max_len - 3] + "..."

    def _wrap(self, text: str) -> str:
        return "\n    ".join(textwrap.wrap(text, width=self.wrap_width))

    def publish(self, topic: str, event: Dict[str, Any]) -> None:
        try:
            # If event contains a `turn` and it changed since last printed event, emit a blank line
            turn = None
            try:
                turn = event.get("turn") if isinstance(event, dict) else None
            except Exception:
                turn = None
            if turn is not None:
                if self._last_turn is None:
                    self._last_turn = turn
                elif turn != self._last_turn:
                    print()
                    self._last_turn = turn
            if topic == "discussion_messages":
                turn = event.get("turn")
                speaker = event.get("speaker_id")
                proposal_id = event.get("proposal_id")
                stance = (event.get("stance") or "comment").lower()
                content = event.get("content") or ""
                timestamp = event.get("timestamp") or datetime.now().isoformat()

                short = self._shorten(content.strip())
                wrapped = self._wrap(short)

                stance_color = self.C["green"] if stance in {"support", "comment"} else self.C["yellow"] if stance == "oppose" else self.C["cyan"]

                header = (
                    f"[{self.C['bold']}{timestamp}{self.C['reset']}] "
                    f"Turn {turn} "
                    f"{self.C['cyan']}Proposal {proposal_id}{self.C['reset']} - "
                    f"{self.C['bold']}{speaker}{self.C['reset']}"
                )

                print(header)
                print(f"  {stance_color}{stance.upper()}{self.C['reset']}: {wrapped}")

            elif topic == "proposals":
                title = event.get("title") or "(no title)"
                author = event.get("author_id")
                pid = event.get("proposal_id")
                created = event.get("created_turn")
                short_title = self._shorten(title)
                print(f"{self.C['bold']}{self.C['cyan']}[Proposal #{pid}]{self.C['reset']} {short_title} — by {self.C['bold']}{author}{self.C['reset']} (turn {created})")

            else:
                if self.show_topic:
                    print(self.C['yellow'] + "EVENT:" + self.C['reset'], topic)
                    print(json.dumps(event, ensure_ascii=False))
                else:
                    print(json.dumps(event, ensure_ascii=False))
            
            # pretty-print belief updates when received as events
            if topic == "belief_updates":
                try:
                    agent = event.get("agent_id")
                    turn = event.get("turn")
                    pid = event.get("target_proposal_id")
                    prior = event.get("prior_action") or "none"
                    posterior = event.get("posterior_action") or "none"
                    changed = bool(event.get("is_changed"))
                    primary = event.get("primary_influencer") or "-"
                    evidence = (event.get("evidence") or "").strip()
                    timestamp = event.get("timestamp") or datetime.now().isoformat()

                    short = self._shorten(evidence)
                    wrapped = self._wrap(short) if short else ""

                    header = (
                        f"[{self.C['bold']}{timestamp}{self.C['reset']}] "
                        f"Turn {turn} "
                        f"{self.C['cyan']}Proposal {pid}{self.C['reset']} - "
                        f"BeliefUpdate by {self.C['bold']}{agent}{self.C['reset']}"
                    )

                    status = f"{self.C['red']}CHANGED{self.C['reset']}" if changed else f"{self.C['green']}UNCHANGED{self.C['reset']}"

                    print(header)
                    print(f"  {status} : {prior} -> {posterior} (primary_influencer: {self.C['bold']}{primary}{self.C['reset']})")
                    if wrapped:
                        print(f"  Evidence: {wrapped}")
                except Exception:
                    # fall back to default JSON dump for belief_updates
                    print(json.dumps(event, ensure_ascii=False))
        except Exception:
            super().publish(topic, event)
