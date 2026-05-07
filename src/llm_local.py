"""
ローカル LLM プロバイダの実装

ollama を使用してローカルで実行する LLM プロバイダです。
ollama serve で起動したモデルに接続します。
"""

import asyncio
import json
from typing import Optional, Dict, Any
import aiohttp

from src.llm_provider import LLMProvider, LLMError, LLMConnectionError, LLMResponseError, LLMTimeoutError


class LocalLLMProvider(LLMProvider):
    """
    ローカル LLM（ollama）を使用するプロバイダ
    
    環境変数:
    - OLLAMA_BASE_URL: ollama のエンドポイント（デフォルト: http://localhost:11434）
    - OLLAMA_MODEL: 使用するモデル（デフォルト: llama2）
    """

    def __init__(self, config: Dict[str, Any]):
        """
        LocalLLMProvider の初期化
        
        Args:
            config: 設定辞書
        """
        super().__init__(config)
        
        # ollama 設定
        import os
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

                payload = {
                    "model": self.model,
                    "messages": messages,
                    "stream": False,
                    "temperature": self.temperature,
                }

                async with session.post(
                    self.chat_endpoint,
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=60)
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
            raise LLMTimeoutError("ollama API のタイムアウト（60秒）")
        except aiohttp.ClientConnectorError as e:
            raise LLMConnectionError(
                f"ollama に接続できません ({self.base_url}): {e}"
            )
        except Exception as e:
            raise LLMResponseError(f"ollama API エラー: {e}")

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
            print(f"⚠️  接続テスト失敗: {e}")
            return False

    def get_provider_name(self) -> str:
        """
        プロバイダ名を取得
        
        Returns:
            "local-ollama"
        """
        return "local-ollama"

    async def list_available_models(self) -> list:
        """
        利用可能なモデル一覧を取得
        
        Returns:
            モデル名のリスト
        """
        try:
            async with aiohttp.ClientSession() as session:
                url = f"{self.base_url}/api/tags"
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as response:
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
            f"LocalLLMProvider("
            f"model={self.model}, "
            f"endpoint={self.base_url})"
        )
