"""
ユーティリティモジュール

ロギング、プログレス表示などの汎用関数
"""

import logging
from pathlib import Path


def setup_logging(log_level: str = "INFO") -> logging.Logger:
    logger = logging.getLogger("mkkit_simulation")
    logger.setLevel(getattr(logging, log_level))

    console_handler = logging.StreamHandler()
    console_handler.setLevel(getattr(logging, log_level))

    formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )
    console_handler.setFormatter(formatter)

    logger.addHandler(console_handler)
    return logger


def ensure_logs_dir() -> Path:
    logs_dir = Path(__file__).parent.parent / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    return logs_dir


def print_header(text: str) -> None:
    line = "=" * 60
    print(f"\n{line}")
    print(f"  {text}")
    print(f"{line}\n")


def print_section(text: str) -> None:
    print(f"\n--- {text} ---")


def print_progress(current: int, total: int, prefix: str = "") -> None:
    percentage = (current / total) * 100
    bar_length = 40
    filled = int((current / total) * bar_length)
    bar = "█" * filled + "░" * (bar_length - filled)

    print(f"\r{prefix} [{bar}] {percentage:.1f}% ({current}/{total})", end="", flush=True)
