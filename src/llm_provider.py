"""
LLM プロバイダの抽象化モジュール

Azure OpenAI、ローカル LLM などの複数プロバイダをサポートするため、
抽象基クラスを定義します。
"""

from abc import ABC, abstractmethod
from typing import Optional, Dict, Any
import asyncio


class LLMProvider(ABC):
    """
    LLM プロバイダの抽象基クラス
    
    すべての LLM プロバイダがこのインターフェースを実装する必要があります。
    """

    def __init__(self, config: Dict[str, Any]):
        """
        LLMProvider の初期化
        
        Args:
            config: プロバイダ設定辞書
        """
        self.config = config
        self.model = config.get("model", "default")
        self.temperature = config.get("temperature", 0.7)
        self.max_tokens = config.get("max_tokens", 500)

    @abstractmethod
    async def invoke(
        self,
        system_prompt: str,
        user_prompt: str,
        response_format: Optional[str] = None
    ) -> str:
        """
        LLM に非同期でクエリを実行
        
        Args:
            system_prompt: システムプロンプト（ペルソナ定義等）
            user_prompt: ユーザープロンプト（質問・文脈）
            response_format: レスポンス形式指定（例："json_object"）
            
        Returns:
            LLM からのテキストレスポンス
            
        Raises:
            LLMError: API 呼び出し失敗時
        """
        pass

    @abstractmethod
    async def test_connection(self) -> bool:
        """
        LLM への接続をテスト
        
        Returns:
            接続成功時 True、失敗時 False
        """
        pass

    @abstractmethod
    def get_provider_name(self) -> str:
        """
        プロバイダ名を取得
        
        Returns:
            プロバイダ名（例："azure-openai", "local-ollama"）
        """
        pass

    def get_config(self) -> Dict[str, Any]:
        """
        プロバイダ設定を取得
        
        Returns:
            設定辞書
        """
        return self.config


class LLMError(Exception):
    """
    LLM 関連のエラー基本クラス
    """
    pass


class LLMConnectionError(LLMError):
    """
    LLM 接続エラー
    """
    pass


class LLMResponseError(LLMError):
    """
    LLM レスポンスパースエラー
    """
    pass


class LLMTimeoutError(LLMError):
    """
    LLM リクエストタイムアウト
    """
    pass
