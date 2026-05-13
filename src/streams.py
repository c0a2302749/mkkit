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
