"""
Web3 シミュレーション基盤のデータモデル

以下のコアデータクラスを定義：
- Agent: エージェントの状態（残高、レピュテーション等）
- Post: 投稿データ（著者、コンテンツ、投票情報）
- Vote: 投票記録
- Transaction: トークン台帳のトランザクション
- SimulationState: シミュレーション全体の状態
"""

from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Any
from datetime import datetime
from enum import Enum


class ActionType(Enum):
    """エージェントが実行可能なアクション"""
    CREATE_POST = "create_post"
    VOTE_POST = "vote_post"
    DO_NOTHING = "do_nothing"


class PersonaType(Enum):
    """エージェントのペルソナタイプ"""
    RATIONAL = "A"  # 合理的貢献者
    AUTHORITY_FOLLOWER = "B"  # 権威盲従型
    CONFORMIST = "C"  # 同調圧力型
    INFORMATION_SEEKER = "D"  # 情報探索型
    APATHETIC = "E"  # 無関心型
    WHALE = "W"  # クジラ（大口保有者）
    SECURITY_EXPERT = "S"  # セキュリティ専門家


@dataclass
class Agent:
    """
    エージェント（シミュレーション参加者）
    
    Attributes:
        agent_id: エージェントの一意識別子
        persona: ペルソナタイプ（A-E）
        balance: 保持するトークン残高
        reputation: レピュテーションスコア（0-100）
        consecutive_inaction: 連続無活動ターン数
        created_posts: 作成した投稿ID のリスト
        voted_posts: 投票した投稿ID のリスト
        created_at: エージェント作成時刻
    """
    agent_id: str
    persona: PersonaType
    balance: int  # Token
    reputation: int  # 0-100
    consecutive_inaction: int = 0
    created_posts: List[int] = field(default_factory=list)
    voted_posts: List[int] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict[str, Any]:
        """エージェント状態を辞書に変換"""
        return {
            "agent_id": self.agent_id,
            "persona": self.persona.value,
            "balance": self.balance,
            "reputation": self.reputation,
            "consecutive_inaction": self.consecutive_inaction,
            "created_posts_count": len(self.created_posts),
            "voted_posts_count": len(self.voted_posts),
        }


@dataclass
class Vote:
    """
    投票記録
    
    Attributes:
        voter_id: 投票者のエージェントID
        post_id: 投票対象の投稿ID
        timestamp: 投票時刻
    """
    voter_id: str
    post_id: int
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class Post:
    """
    投稿データ
    
    Attributes:
        post_id: 投稿の一意識別子
        author_id: 著者のエージェントID
        content: 投稿内容（テキスト）
        timestamp: 投稿時刻
        votes: 投票情報のリスト
        reward_distributed_turn: 報酬を配布したターン番号（None = 未配布）
    """
    post_id: int
    author_id: str
    content: str
    timestamp: datetime = field(default_factory=datetime.now)
    votes: List[Vote] = field(default_factory=list)
    reward_distributed_turn: Optional[int] = None

    def get_vote_count(self) -> int:
        """投票数を取得"""
        return len(self.votes)

    def get_voters(self) -> List[str]:
        """投票者IDのリストを取得"""
        return [vote.voter_id for vote in self.votes]

    def has_voted(self, voter_id: str) -> bool:
        """指定したエージェントが投票済みかを確認"""
        return voter_id in self.get_voters()

    def to_dict(self) -> Dict[str, Any]:
        """投稿をJSON形式に変換"""
        return {
            "post_id": self.post_id,
            "author_id": self.author_id,
            "content": self.content,
            "timestamp": self.timestamp.isoformat(),
            "vote_count": self.get_vote_count(),
            "voters": self.get_voters(),
        }


class TransactionType(Enum):
    """トランザクションタイプ"""
    COST_CREATE_POST = "cost_create_post"
    COST_VOTE_POST = "cost_vote_post"
    REWARD_POST_AUTHOR = "reward_post_author"
    REWARD_CURATION = "reward_curation"
    REWARD_SECURITY_INTERVENTION = "reward_security_intervention"
    PENALTY_INACTION = "penalty_inaction"
    PENALTY_SLASHING = "penalty_slashing"


@dataclass
class Transaction:
    """
    トランザクション（台帳記録）
    
    Attributes:
        turn: 発生したターン番号
        agent_id: 影響を受けたエージェントID
        tx_type: トランザクションタイプ
        amount: トークン変動額（負数 = 消費、正数 = 獲得）
        reason: 実行理由（詳細情報）
        timestamp: トランザクション発生時刻
    """
    turn: int
    agent_id: str
    tx_type: TransactionType
    amount: int  # 負：消費、正：獲得
    reason: str
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict[str, Any]:
        """トランザクションを辞書に変換"""
        return {
            "turn": self.turn,
            "agent_id": self.agent_id,
            "tx_type": self.tx_type.value,
            "amount": self.amount,
            "reason": self.reason,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class SimulationState:
    """
    シミュレーション全体の状態管理
    
    Attributes:
        current_turn: 現在のターン番号
        num_turns: 予定されたターン総数
        agents: エージェント辞書 {agent_id: Agent}
        posts: 投稿辞書 {post_id: Post}
        transactions: トランザクションログ
        last_post_id: 次に採番する投稿ID
        config: シミュレーション設定パラメータ
    """
    current_turn: int = 0
    num_turns: int = 50
    agents: Dict[str, Agent] = field(default_factory=dict)
    posts: Dict[int, Post] = field(default_factory=dict)
    transactions: List[Transaction] = field(default_factory=list)
    last_post_id: int = 0
    config: Dict[str, Any] = field(default_factory=dict)

    def get_next_post_id(self) -> int:
        """次の投稿IDを生成"""
        self.last_post_id += 1
        return self.last_post_id

    def add_agent(self, agent: Agent) -> None:
        """エージェントを状態に追加"""
        self.agents[agent.agent_id] = agent

    def add_post(self, post: Post) -> None:
        """投稿を状態に追加"""
        self.posts[post.post_id] = post

    def add_transaction(self, tx: Transaction) -> None:
        """トランザクションをログに記録"""
        self.transactions.append(tx)

    def get_agent(self, agent_id: str) -> Optional[Agent]:
        """エージェント状態を取得"""
        return self.agents.get(agent_id)

    def get_post(self, post_id: int) -> Optional[Post]:
        """投稿を取得"""
        return self.posts.get(post_id)

    def get_recent_posts(self, n: int) -> List[Post]:
        """直近 n 件の投稿を取得（時系列順）"""
        if not self.posts:
            return []
        sorted_posts = sorted(
            self.posts.values(),
            key=lambda p: p.timestamp,
            reverse=True
        )
        return sorted_posts[:n]

    def get_all_balances(self) -> Dict[str, int]:
        """全エージェントの残高を取得"""
        return {agent_id: agent.balance for agent_id, agent in self.agents.items()}

    def get_statistics(self) -> Dict[str, Any]:
        """現在のシミュレーション統計を計算"""
        if not self.agents:
            return {}

        balances = list(self.get_all_balances().values())
        avg_balance = sum(balances) / len(balances) if balances else 0
        
        # ジニ係数計算（簡易版）
        sorted_balances = sorted(balances)
        n = len(sorted_balances)
        cumsum = sum((i + 1) * b for i, b in enumerate(sorted_balances))
        gini = (2 * cumsum) / (n * sum(sorted_balances)) - (n + 1) / n if sum(sorted_balances) > 0 else 0

        total_posts = len(self.posts)
        total_votes = sum(p.get_vote_count() for p in self.posts.values())
        active_agents = sum(1 for agent in self.agents.values() if agent.consecutive_inaction < 5)

        return {
            "turn": self.current_turn,
            "avg_balance": round(avg_balance, 2),
            "gini_coefficient": round(gini, 4),
            "min_balance": min(balances) if balances else 0,
            "max_balance": max(balances) if balances else 0,
            "total_posts": total_posts,
            "total_votes": total_votes,
            "active_agents": active_agents,
            "inactive_agents": len(self.agents) - active_agents,
        }


@dataclass
class Action:
    """
    エージェントアクション（決定結果）
    
    Attributes:
        agent_id: 実行するエージェントID
        action_type: アクションタイプ
        target_post_id: 対象投稿ID（vote_post時のみ）
        content: 投稿内容（create_post時のみ）
        rationale: アクション理由（LLM または モック）
    """
    agent_id: str
    action_type: ActionType
    target_post_id: Optional[int] = None
    content: Optional[str] = None
    rationale: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """アクションを辞書に変換"""
        return {
            "agent_id": self.agent_id,
            "action_type": self.action_type.value,
            "target_post_id": self.target_post_id,
            "content": self.content,
            "rationale": self.rationale,
        }


@dataclass
class BeliefUpdate:
    """
    エージェントの信念更新記録
    
    Turn-to-turn で エージェントの意思決定の変化を追跡
    
    Attributes:
        turn: ターン番号
        agent_id: エージェントID
        trigger: 信念変化のトリガー（例："Saw SEC_WARNING post 4"）
        prior_action: 前のターンのアクション
        posterior_action: 現在のターンのアクション
        evidence: 判断根拠（rationale から抽出）
        is_changed: 実際に行動が変わったか
        description: 人間が読める説明
    """
    turn: int
    agent_id: str
    trigger: str
    prior_action: Optional[str]  # 前ターンのアクションタイプ（値）
    posterior_action: str  # 現在のアクションタイプ（値）
    evidence: Optional[str]  # 根拠となった情報
    is_changed: bool  # prior_action != posterior_action
    description: str  # 説明テキスト

    def to_dict(self) -> Dict[str, Any]:
        """信念更新をJSON形式に変換"""
        return {
            "turn": self.turn,
            "agent_id": self.agent_id,
            "trigger": self.trigger,
            "prior_action": self.prior_action,
            "posterior_action": self.posterior_action,
            "evidence": self.evidence,
            "is_changed": self.is_changed,
            "description": self.description,
        }
