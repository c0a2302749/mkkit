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
from typing import Dict, List, Optional, Any, Set
from datetime import datetime
from enum import Enum
import math


class ActionType(Enum):
    """エージェントが実行可能なアクション"""
    PROPOSE = "propose"
    COMMENT = "comment"
    SUPPORT = "support"
    OPPOSE = "oppose"
    VOTE_PROPOSAL = "vote_proposal"
    CREATE_POST = "create_post"
    VOTE_POST = "vote_post"
    DO_NOTHING = "do_nothing"


class PersonaType(Enum):
    """エージェントのペルソナタイプ（仕様書準拠の6種）"""
    RATIONAL = "A"  # 合理的主体
    CONFORMIST = "C"  # 同調型
    INFORMATION_SEEKER = "D"  # 情報収集型
    RISK_OVERESTIMATOR = "F"  # リスク過大評価型
    SKEPTIC = "G"  # 懐疑型
    AGITATOR = "X"  # 扇動者


@dataclass
class OpinionParams:
    """
    エージェント固有の意見動学パラメータ（ペルソナ定義の一部）
    
    Attributes:
        alpha: 社会的影響の受けやすさ（同調性）
        beta: リスク回避傾向
        gamma: 信念抵抗（初期意見への固執）
        lambda_: リスク情報受容度（0=過去維持, 1=即時反映）
        w_sys: システム警告の重み
        w_sns: SNS情報の重み
        b: 警戒心バイアス
        default_anxiety: Mock時のデフォルト不安度
        default_conformity: Mock時のデフォルト同調度
    """
    alpha: float = 0.3
    beta: float = 0.2
    gamma: float = 0.1
    lambda_: float = 0.5
    w_sys: float = 0.4
    w_sns: float = 0.4
    b: float = 0.1
    default_anxiety: float = 0.3
    default_conformity: float = 0.3

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class OpinionState:
    """
    ある時点のエージェントの意見・リスク状態（特定提案に関する）

    Attributes:
        turn: ターン番号
        agent_id: エージェントID
        proposal_id: 対象提案ID
        opinion: O_i(t): 意見スコア [0, 1]
        risk_perception: R_i(t): リスク認識 [0, 1]
        initial_opinion: O_i(0): 初期スタンス
        anxiety: 不安度（LLM出力 or デフォルト）
        conformity: 同調度（LLM出力 or デフォルト）
        effective_alpha: anxiety/conformity反映後の実効α
        effective_beta: anxiety/conformity反映後の実効β
    """
    turn: int
    agent_id: str
    proposal_id: int
    opinion: float = 0.5
    risk_perception: float = 0.0
    initial_opinion: float = 0.5
    anxiety: float = 0.0
    conformity: float = 0.0
    effective_alpha: Optional[float] = None
    effective_beta: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["effective_alpha"] = round(self.effective_alpha, 4) if self.effective_alpha is not None else None
        d["effective_beta"] = round(self.effective_beta, 4) if self.effective_beta is not None else None
        d["opinion"] = round(self.opinion, 4)
        d["risk_perception"] = round(self.risk_perception, 4)
        d["initial_opinion"] = round(self.initial_opinion, 4)
        d["anxiety"] = round(self.anxiety, 4)
        d["conformity"] = round(self.conformity, 4)
        return d


@dataclass
class FollowAction:
    """フォロー/アンフォローアクション"""
    action: str  # "follow" or "unfollow"
    target_id: str

    def to_dict(self) -> Dict[str, Any]:
        return {"action": self.action, "target_id": self.target_id}


PERSONA_DEFAULT_PARAMS = {
    # 合理的主体: α低(同調しにくい), β中, γ高(初期スタンス固執)
    PersonaType.RATIONAL: OpinionParams(alpha=0.2, beta=0.4, gamma=0.6, lambda_=0.4, w_sys=0.5, w_sns=0.3, b=0.2, default_anxiety=0.3, default_conformity=0.2),
    # 同調型: α高, β中, γ低
    PersonaType.CONFORMIST: OpinionParams(alpha=0.7, beta=0.4, gamma=0.1, lambda_=0.6, w_sys=0.1, w_sns=0.7, b=0.05, default_anxiety=0.5, default_conformity=0.8),
    # 情報収集型: α中, β中, γ中
    PersonaType.INFORMATION_SEEKER: OpinionParams(alpha=0.4, beta=0.35, gamma=0.3, lambda_=0.4, w_sys=0.3, w_sns=0.3, b=0.1, default_anxiety=0.2, default_conformity=0.2),
    # リスク過大評価型: α中, β高(過敏), γ中
    PersonaType.RISK_OVERESTIMATOR: OpinionParams(alpha=0.4, beta=0.7, gamma=0.4, lambda_=0.7, w_sys=0.5, w_sns=0.4, b=0.3, default_anxiety=0.7, default_conformity=0.4),
    # 懐疑型: α低, β低, γ高
    PersonaType.SKEPTIC: OpinionParams(alpha=0.15, beta=0.15, gamma=0.6, lambda_=0.3, w_sys=0.05, w_sns=0.1, b=0.0, default_anxiety=0.1, default_conformity=0.1),
    # 扇動者: α低, β低, γ高
    PersonaType.AGITATOR: OpinionParams(alpha=0.2, beta=0.1, gamma=0.6, lambda_=0.3, w_sys=0.05, w_sns=0.6, b=0.0, default_anxiety=0.1, default_conformity=0.1),
}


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
        opinion_params: 意見動学パラメータ
        opinions: 提案別意見状態 {proposal_id: OpinionState}
        global_risk: R_i(t) グローバルリスク認識
        last_anxiety: 最終ターンの不安度
        last_conformity: 最終ターンの同調度
        followees: フォロー中のエージェントID集合
        followers: フォロワーのエージェントID集合
    """
    agent_id: str
    persona: PersonaType
    balance: int  # Token
    reputation: int  # 0-100
    consecutive_inaction: int = 0
    created_posts: List[int] = field(default_factory=list)
    voted_posts: List[int] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)
    opinion_params: OpinionParams = field(default_factory=lambda: OpinionParams())
    opinions: Dict[int, OpinionState] = field(default_factory=dict)
    global_risk: float = 0.0
    last_anxiety: float = 0.0
    last_conformity: float = 0.0
    followees: Set[str] = field(default_factory=set)
    followers: Set[str] = field(default_factory=set)
    exposure_bias: float = 0.0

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
            "global_risk": round(self.global_risk, 4),
            "last_anxiety": round(self.last_anxiety, 4),
            "last_conformity": round(self.last_conformity, 4),
            "followees_count": len(self.followees),
            "followers_count": len(self.followers),
            "exposure_bias": round(self.exposure_bias, 4),
            "opinion_params": self.opinion_params.to_dict(),
            "num_opinions_tracked": len(self.opinions),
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


@dataclass
class ProposalVote:
    """
    提案への最終投票記録

    Attributes:
        voter_id: 投票者のエージェントID
        proposal_id: 提案ID
        support: 賛成なら True、反対なら False
        timestamp: 投票時刻
    """
    voter_id: str
    proposal_id: int
    support: bool = True
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "voter_id": self.voter_id,
            "proposal_id": self.proposal_id,
            "support": self.support,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class Proposal:
    """
    提案データ

    Attributes:
        proposal_id: 提案の一意識別子
        author_id: 提案者のエージェントID
        title: 提案タイトル
        content: 提案本文
        created_turn: 作成ターン
        votes: 最終投票記録
        discussion_message_ids: 議論メッセージID
        status: open / closed
        reward_distributed_turn: 報酬配布済みターン
        metadata: 追加メタデータ
    """
    proposal_id: int
    author_id: str
    title: str
    content: str
    created_turn: int
    votes: List[ProposalVote] = field(default_factory=list)
    discussion_message_ids: List[int] = field(default_factory=list)
    status: str = "open"
    reward_distributed_turn: Optional[int] = None
    repost_count: int = 0
    reposted_by: Set[str] = field(default_factory=set)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def get_support_count(self) -> int:
        return sum(1 for vote in self.votes if vote.support)

    def get_opposition_count(self) -> int:
        return sum(1 for vote in self.votes if not vote.support)

    def get_vote_count(self) -> int:
        return len(self.votes)

    def get_supporters(self) -> List[str]:
        return [vote.voter_id for vote in self.votes if vote.support]

    def get_opponents(self) -> List[str]:
        return [vote.voter_id for vote in self.votes if not vote.support]

    def has_voted(self, voter_id: str) -> bool:
        return any(vote.voter_id == voter_id for vote in self.votes)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "author_id": self.author_id,
            "title": self.title,
            "content": self.content,
            "created_turn": self.created_turn,
            "status": self.status,
            "support_count": self.get_support_count(),
            "opposition_count": self.get_opposition_count(),
            "vote_count": self.get_vote_count(),
            "supporters": self.get_supporters(),
            "opponents": self.get_opponents(),
            "discussion_message_ids": list(self.discussion_message_ids),
            "repost_count": self.repost_count,
            "metadata": self.metadata,
        }


@dataclass
class DiscussionMessage:
    """
    提案に対する議論メッセージ

    Attributes:
        message_id: メッセージID
        proposal_id: 対象提案ID
        speaker_id: 発言者ID
        turn: ターン番号
        round_index: 議論ラウンド
        stance: support / oppose / comment
        content: 発言内容
        rationale: 発言理由
        confidence: 発言確信度
        influenced_by: 影響元メッセージの要約
    """
    message_id: int
    proposal_id: int
    speaker_id: str
    turn: int
    round_index: int
    stance: str
    content: str
    rationale: Optional[str] = None
    confidence: Optional[str] = None
    influenced_by: List[Dict[str, Any]] = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "message_id": self.message_id,
            "proposal_id": self.proposal_id,
            "speaker_id": self.speaker_id,
            "turn": self.turn,
            "round_index": self.round_index,
            "stance": self.stance,
            "content": self.content,
            "rationale": self.rationale,
            "confidence": self.confidence,
            "influenced_by": self.influenced_by,
            "timestamp": self.timestamp.isoformat(),
        }


class TransactionType(Enum):
    """トランザクションタイプ"""
    REWARD_PROPOSAL_AUTHOR = "reward_proposal_author"
    REWARD_PROPOSAL_SUPPORTER = "reward_proposal_supporter"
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
    proposals: Dict[int, Proposal] = field(default_factory=dict)
    posts: Dict[int, Post] = field(default_factory=dict)
    discussion_messages: List[DiscussionMessage] = field(default_factory=list)
    transactions: List[Transaction] = field(default_factory=list)
    last_proposal_id: int = 0
    last_message_id: int = 0
    last_post_id: int = 0
    config: Dict[str, Any] = field(default_factory=dict)

    def get_next_post_id(self) -> int:
        """次の投稿IDを生成"""
        self.last_post_id += 1
        return self.last_post_id

    def get_next_proposal_id(self) -> int:
        """次の提案IDを生成"""
        self.last_proposal_id += 1
        return self.last_proposal_id

    def get_next_message_id(self) -> int:
        """次の議論メッセージIDを生成"""
        self.last_message_id += 1
        return self.last_message_id

    def add_agent(self, agent: Agent) -> None:
        """エージェントを状態に追加"""
        self.agents[agent.agent_id] = agent

    def add_post(self, post: Post) -> None:
        """投稿を状態に追加"""
        self.posts[post.post_id] = post

    def add_proposal(self, proposal: Proposal) -> None:
        """提案を状態に追加"""
        self.proposals[proposal.proposal_id] = proposal

    def add_discussion_message(self, message: DiscussionMessage) -> None:
        """議論メッセージをログに追加"""
        self.discussion_messages.append(message)

    def add_transaction(self, tx: Transaction) -> None:
        """トランザクションをログに記録"""
        self.transactions.append(tx)

    def get_agent(self, agent_id: str) -> Optional[Agent]:
        """エージェント状態を取得"""
        return self.agents.get(agent_id)

    def get_post(self, post_id: int) -> Optional[Post]:
        """投稿を取得"""
        return self.posts.get(post_id)

    def get_proposal(self, proposal_id: int) -> Optional[Proposal]:
        """提案を取得"""
        return self.proposals.get(proposal_id)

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

    def get_recent_proposals(self, n: int) -> List[Proposal]:
        """直近 n 件の提案を取得（作成順）"""
        if not self.proposals:
            return []

        sorted_proposals = sorted(
            self.proposals.values(),
            key=lambda proposal: (proposal.created_turn, proposal.proposal_id),
            reverse=True,
        )
        return sorted_proposals[:n]

    def get_recent_discussion_messages(self, proposal_id: Optional[int] = None, n: int = 10) -> List[DiscussionMessage]:
        """直近 n 件の議論メッセージを取得"""
        messages = self.discussion_messages
        if proposal_id is not None:
            messages = [message for message in messages if message.proposal_id == proposal_id]
        return sorted(messages, key=lambda message: (message.turn, message.round_index, message.message_id), reverse=True)[:n]

    def get_all_balances(self) -> Dict[str, int]:
        """全エージェントの残高を取得"""
        return {agent_id: agent.balance for agent_id, agent in self.agents.items()}

    def get_statistics(self) -> Dict[str, Any]:
        """現在のシミュレーション統計を計算"""
        if not self.agents:
            return {}

        balances = list(self.get_all_balances().values())
        avg_balance = sum(balances) / len(balances) if balances else 0
        
        # ジニ係数は StatisticsCalculator に委譲
        from src.statistics import StatisticsCalculator
        gini = StatisticsCalculator.calculate_gini_coefficient(balances)

        total_posts = len(self.posts)
        total_proposals = len(self.proposals)
        total_votes = sum(p.get_vote_count() for p in self.posts.values())
        total_proposal_votes = sum(p.get_vote_count() for p in self.proposals.values())
        total_discussion_messages = len(self.discussion_messages)
        active_agents = sum(1 for agent in self.agents.values() if agent.consecutive_inaction < 5)

        return {
            "turn": self.current_turn,
            "avg_balance": round(avg_balance, 2),
            "gini_coefficient": round(gini, 4),
            "min_balance": min(balances) if balances else 0,
            "max_balance": max(balances) if balances else 0,
            "total_posts": total_posts,
            "total_proposals": total_proposals,
            "total_votes": total_votes,
            "total_proposal_votes": total_proposal_votes,
            "total_discussion_messages": total_discussion_messages,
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
        target_post_id: 対象投稿ID（互換用）
        target_proposal_id: 対象提案ID
        content: 投稿・提案・コメント本文
        proposal_title: 提案タイトル
        stance: support / oppose / comment
        support: 最終投票や賛否表明の真偽値
        rationale: アクション理由（LLM または モック）
        anxiety: LLM出力の不安度（0.0〜1.0）
        conformity: LLM出力の同調度（0.0〜1.0）
        follow_actions: フォロー/アンフォローアクションリスト
    """
    agent_id: str
    action_type: ActionType
    target_post_id: Optional[int] = None
    target_proposal_id: Optional[int] = None
    content: Optional[str] = None
    proposal_title: Optional[str] = None
    stance: Optional[str] = None
    support: Optional[bool] = None
    rationale: Optional[str] = None
    anxiety: Optional[float] = None
    conformity: Optional[float] = None
    follow_actions: List[FollowAction] = field(default_factory=list)
    repost_of: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        """アクションを辞書に変換"""
        return {
            "agent_id": self.agent_id,
            "action_type": self.action_type.value,
            "target_post_id": self.target_post_id,
            "target_proposal_id": self.target_proposal_id,
            "content": self.content,
            "proposal_title": self.proposal_title,
            "stance": self.stance,
            "support": self.support,
            "rationale": self.rationale,
            "anxiety": self.anxiety,
            "conformity": self.conformity,
            "follow_actions": [f.to_dict() for f in self.follow_actions] if self.follow_actions else [],
            "repost_of": self.repost_of,
        }


@dataclass
class BeliefUpdate:
    """
    エージェントの信念更新記録
    
    Turn-to-turn で エージェントの意思決定の変化を追跡
    
    Attributes:
        turn: ターン番号
        agent_id: エージェントID
        target_proposal_id: 対象提案ID
        trigger: 信念変化のトリガー（例："Saw SEC_WARNING post 4"）
        prior_action: 前のターンのアクション
        posterior_action: 現在のターンのアクション
        evidence: 判断根拠（rationale から抽出）
        is_changed: 実際に行動が変わったか
        description: 人間が読める説明
        influenced_by: 影響を与えた発言の候補
        primary_influencer: 最も影響した発言者
    """
    turn: int
    agent_id: str
    target_proposal_id: Optional[int]
    trigger: str
    prior_action: Optional[str]  # 前ターンのアクションタイプ（値）
    posterior_action: str  # 現在のアクションタイプ（値）
    evidence: Optional[str]  # 根拠となった情報
    is_changed: bool  # prior_action != posterior_action
    description: str  # 説明テキスト
    influenced_by: List[Dict[str, Any]] = field(default_factory=list)
    primary_influencer: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """信念更新をJSON形式に変換"""
        return {
            "turn": self.turn,
            "agent_id": self.agent_id,
            "target_proposal_id": self.target_proposal_id,
            "trigger": self.trigger,
            "prior_action": self.prior_action,
            "posterior_action": self.posterior_action,
            "evidence": self.evidence,
            "is_changed": self.is_changed,
            "description": self.description,
            "influenced_by": self.influenced_by,
            "primary_influencer": self.primary_influencer,
        }
