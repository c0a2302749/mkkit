"""
ローカル LLM プロバイダの実装

ollama を使用してローカルで実行する LLM プロバイダです。
ollama serve で起動したモデルに接続します。
"""

import asyncio
import json
import os
from typing import Optional, Dict, Any
import aiohttp

from src.llm_provider import LLMProvider, LLMError, LLMConnectionError, LLMResponseError, LLMTimeoutError


class LocalLLMProvider(LLMProvider):
    """
    ローカル LLM プロバイダ

    現在は `ollama` と LM Studio のローカル (OpenAI 互換) サーバーの両方をサポートします。

    設定:
    - provider: 'ollama' (デフォルト) または 'lm_studio'
    - 環境変数 (provider に依存):
      - OLLAMA_BASE_URL / OLLAMA_MODEL
      - LM_STUDIO_BASE_URL / LM_STUDIO_MODEL / LM_STUDIO_API_KEY
    """

    def __init__(self, config: Dict[str, Any]):
        """
        LocalLLMProvider の初期化
        
        Args:
            config: 設定辞書
        """
        super().__init__(config)
        
        # provider 選択 (config > LOCAL_LLM_PROVIDER > 自動検出 > デフォルト ollama)
        env_provider = os.getenv("LOCAL_LLM_PROVIDER")
        if "provider" in config:
            self.provider = str(config.get("provider")).lower()
        elif env_provider:
            self.provider = env_provider.lower()
        else:
            # 自動検出: LM Studio のベースURL が設定されていればそちらを優先
            if os.getenv("LM_STUDIO_BASE_URL") or config.get("base_url") and "3000" in str(config.get("base_url")):
                self.provider = "lm_studio"
            else:
                self.provider = "ollama"

        if self.provider == "lm_studio":
            # LM Studio (OpenAI 互換) ローカルサーバー
            self.base_url = os.getenv(
                "LM_STUDIO_BASE_URL",
                config.get("base_url", "http://localhost:3000")
            )
            self.model = os.getenv(
                "LM_STUDIO_MODEL",
                config.get("model", "gpt-4o")
            )
            self.api_endpoint = f"{self.base_url.rstrip('/')}/v1/chat/completions"
            self.models_endpoint = f"{self.base_url.rstrip('/')}/v1/models"
            self.api_key = os.getenv("LM_STUDIO_API_KEY", config.get("api_key"))
        else:
            # デフォルト: ollama
            self.base_url = os.getenv(
                "OLLAMA_BASE_URL",
                config.get("base_url", "http://localhost:11434")
            )
            self.model = os.getenv(
                "OLLAMA_MODEL",
                config.get("model", "llama2")
            )
            self.api_endpoint = f"{self.base_url}/api/generate"
            self.chat_endpoint = f"{self.base_url}/api/chat"
            self.models_endpoint = f"{self.base_url}/api/tags"

    async def invoke(
        self,
        system_prompt: str,
        user_prompt: str,
        response_format: Optional[str] = None
    ) -> str:
        """
        ollama に非同期でクエリを実行
        
        Args:
            system_prompt: システムプロンプト
            user_prompt: ユーザープロンプト
            response_format: レスポンス形式（ローカルではサポート外）
            
        Returns:
            LLM からのレスポンス
        """
        try:
            async with aiohttp.ClientSession() as session:
                messages = [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ]

                if self.provider == "lm_studio":
                    payload = {
                        "model": self.model,
                        "messages": messages,
                        "temperature": self.temperature,
                    }

                    headers = {}
                    if getattr(self, "api_key", None):
                        headers["Authorization"] = f"Bearer {self.api_key}"

                    async with session.post(
                        self.api_endpoint,
                        json=payload,
                        headers=headers if headers else None,
                        timeout=aiohttp.ClientTimeout(total=120)
                    ) as response:
                        if response.status != 200:
                            error_text = await response.text()
                            raise LLMResponseError(
                                f"LM Studio API エラー (status={response.status}): {error_text}"
                            )

                        data = await response.json()
                        # OpenAI 互換のレスポンスを想定
                        content = ""
                        if isinstance(data, dict):
                            choices = data.get("choices") or []
                            if choices:
                                first = choices[0]
                                content = (
                                    first.get("message", {}).get("content")
                                    or first.get("text")
                                    or ""
                                )
                            # 一部サーバーは top-level に出力を置く場合がある
                            if not content:
                                content = data.get("output", "") or data.get("text", "")

                        if not content:
                            raise LLMResponseError("LM Studio からの空のレスポンス")

                        return content

                else:
                    payload = {
                        "model": self.model,
                        "messages": messages,
                        "stream": False,
                        "temperature": self.temperature,
                    }

                    async with session.post(
                        self.chat_endpoint,
                        json=payload,
                        timeout=aiohttp.ClientTimeout(total=120)
                    ) as response:
                        if response.status != 200:
                            error_text = await response.text()
                            raise LLMResponseError(
                                f"ollama API エラー (status={response.status}): {error_text}"
                            )

                        data = await response.json()
                        content = data.get("message", {}).get("content", "")
                        if not content:
                            raise LLMResponseError("ollama からの空のレスポンス")
                        return content

        except asyncio.TimeoutError:
            raise LLMTimeoutError(f"{self.provider} API のタイムアウト（120秒）")
        except aiohttp.ClientConnectorError as e:
            raise LLMConnectionError(
                f"{self.provider} に接続できません ({self.base_url}): {e}"
            )
        except Exception as e:
            raise LLMResponseError(f"{self.provider} API エラー: {e}")

    async def test_connection(self) -> bool:
        """
        ollama への接続をテスト
        
        Returns:
            接続成功時 True
        """
        try:
            response = await self.invoke(
                system_prompt="You are a helpful assistant.",
                user_prompt="Say 'OK'"
            )
            return bool(response)
        except Exception as e:
            print(f"⚠️  接続テスト失敗 ({self.provider}): {e}")
            return False

    def get_provider_name(self) -> str:
        """
        プロバイダ名を取得
        
        Returns:
            provider 名 (e.g. "local-ollama", "local-lmstudio")
        """
        return f"local-{ 'lmstudio' if self.provider=='lm_studio' else 'ollama' }"

    async def list_available_models(self) -> list:
        """
        利用可能なモデル一覧を取得
        
        Returns:
            モデル名のリスト
        """
        try:
            async with aiohttp.ClientSession() as session:
                if self.provider == "lm_studio":
                    async with session.get(self.models_endpoint, timeout=aiohttp.ClientTimeout(total=10)) as response:
                        if response.status == 200:
                            data = await response.json()
                            models = data.get("data") or []
                            return [m.get("id") or m.get("name") for m in models]
                        return []
                else:
                    async with session.get(self.models_endpoint, timeout=aiohttp.ClientTimeout(total=10)) as response:
                        if response.status == 200:
                            data = await response.json()
                            models = data.get("models", [])
                            return [m.get("name") for m in models]
                        return []
        except Exception:
            return []

    def __repr__(self) -> str:
        """
        プロバイダ情報の文字列表現
        """
        return (
            f"LocalLLMProvider(provider={self.provider}, model={self.model}, endpoint={self.base_url})"
        )
