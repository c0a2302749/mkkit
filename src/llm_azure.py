"""
Azure OpenAI プロバイダの実装

Azure OpenAI API を使用する LLM プロバイダです。
環境変数から認証情報を取得します。
"""

import os
import asyncio
import json
from typing import Optional, Dict, Any
from src.llm_provider import LLMProvider, LLMError, LLMConnectionError, LLMResponseError, LLMTimeoutError


class AzureOpenAIProvider(LLMProvider):
    """
    Azure OpenAI API を使用するプロバイダ
    
    環境変数:
    - AZURE_OPENAI_KEY: API キー
    - AZURE_OPENAI_ENDPOINT: エンドポイント
    - AZURE_OPENAI_DEPLOYMENT_ID: デプロイメント ID
    - AZURE_OPENAI_API_VERSION: API バージョン（デフォルト: 2024-02-15-preview）
    """

    def __init__(self, config: Dict[str, Any]):
        """
        AzureOpenAIProvider の初期化
        
        Args:
            config: 設定辞書（オプション - 環境変数から自動ロード）
        """
        super().__init__(config)
        
        # 環境変数から認証情報を取得
        self.api_key = os.getenv("AZURE_OPENAI_KEY", config.get("api_key", ""))
        self.endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", config.get("endpoint", ""))
        self.deployment_id = os.getenv(
            "AZURE_OPENAI_DEPLOYMENT_ID",
            config.get("deployment_id", "gpt-4o")
        )
        self.api_version = os.getenv(
            "AZURE_OPENAI_API_VERSION",
            config.get("api_version", "2024-02-15-preview")
        )

        self._client = None
        self._initialize_client()

    def _initialize_client(self):
        """
        Azure OpenAI クライアントを初期化
        """
        try:
            from openai import AsyncAzureOpenAI
            
            self._client = AsyncAzureOpenAI(
                api_key=self.api_key,
                api_version=self.api_version,
                azure_endpoint=self.endpoint
            )
        except ImportError:
            raise LLMError(
                "openai ライブラリがインストールされていません。"
                "pip install openai を実行してください。"
            )
        except Exception as e:
            raise LLMConnectionError(f"Azure OpenAI クライアント初期化失敗: {e}")

    async def invoke(
        self,
        system_prompt: str,
        user_prompt: str,
        response_format: Optional[str] = None
    ) -> str:
        """
        Azure OpenAI に非同期でクエリを実行
        
        Args:
            system_prompt: システムプロンプト
            user_prompt: ユーザープロンプト
            response_format: レスポンス形式（"json_object" など）
            
        Returns:
            LLM からのレスポンス
        """
        if not self._client:
            raise LLMConnectionError("Azure OpenAI クライアントが初期化されていません")

        try:
            kwargs = {
                "model": self.deployment_id,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                "temperature": self.temperature,
                "max_tokens": self.max_tokens,
                "timeout": 30.0,
            }

            # JSON レスポンス形式を指定
            if response_format == "json_object":
                kwargs["response_format"] = {"type": "json_object"}

            response = await asyncio.wait_for(
                self._client.chat.completions.create(**kwargs),
                timeout=30.0
            )

            content = response.choices[0].message.content
            return content

        except asyncio.TimeoutError:
            raise LLMTimeoutError("Azure OpenAI API のタイムアウト（30秒）")
        except Exception as e:
            raise LLMResponseError(f"Azure OpenAI API エラー: {e}")

    async def test_connection(self) -> bool:
        """
        Azure OpenAI への接続をテスト
        
        Returns:
            接続成功時 True
        """
        try:
            response = await self.invoke(
                system_prompt="You are a helpful assistant.",
                user_prompt="Respond with: 'Connection OK'"
            )
            return "OK" in response or "ok" in response.lower()
        except Exception as e:
            print(f"⚠️  接続テスト失敗: {e}")
            return False

    def get_provider_name(self) -> str:
        """
        プロバイダ名を取得
        
        Returns:
            "azure-openai"
        """
        return "azure-openai"

    def __repr__(self) -> str:
        """
        プロバイダ情報の文字列表現
        """
        return (
            f"AzureOpenAIProvider("
            f"deployment={self.deployment_id}, "
            f"endpoint={self.endpoint[:30]}...)"
        )
