"""
タイムライン管理モジュール

投稿（Post）と投票（Vote）をタイムスタンプ順に管理します。
これはブロックチェーンのトランザクションログに相当し、不変性を保持します。
"""

from typing import List, Dict, Optional, Tuple, Set
from datetime import datetime
import logging
import uuid
from src.models import Post, Vote, Proposal, ProposalVote, DiscussionMessage, SimulationState
from src.extension_points import run_risk_detectors
from src.streams import get_event_producer


logger = logging.getLogger("mkkit_simulation")


class TimelineManager:
    """
    タイムライン管理
    
    責務:
    - 投稿の追加・管理
    - 投票の記録・集計
    - エージェント決定用の文脈（直近投稿）提供
    - ソーシャルネットワークに基づく情報フィルタリング
    """

    def __init__(self, state: SimulationState, social_graph=None):
        """
        TimelineManager の初期化
        
        Args:
            state: SimulationState インスタンス
            social_graph: SocialGraph インスタンス（オプション）
        """
        self.state = state
        self.social_graph = social_graph

    def add_post(
        self,
        author_id: str,
        content: str
    ) -> int:
        """
        新規投稿をタイムラインに追加
        
        Args:
            author_id: 投稿者のエージェントID
            content: 投稿内容
            
        Returns:
            割り当てられた投稿ID
        """
        post_id = self.state.get_next_post_id()
        post = Post(
            post_id=post_id,
            author_id=author_id,
            content=content,
            timestamp=datetime.now()
        )
        self.state.add_post(post)

        # エージェント側の投稿履歴も更新
        agent = self.state.get_agent(author_id)
        if agent:
            agent.created_posts.append(post_id)

        return post_id

    def add_proposal(
        self,
        author_id: str,
        title: str,
        content: str,
        created_turn: int,
        metadata: Optional[Dict] = None,
        risk_score: Optional[float] = None,
    ) -> int:
        """新規提案をタイムラインに追加"""
        proposal_id = self.state.get_next_proposal_id()
        proposal = Proposal(
            proposal_id=proposal_id,
            author_id=author_id,
            title=title,
            content=content,
            created_turn=created_turn,
            metadata=metadata or {},
        )

        if risk_score is not None:
            proposal.metadata["risk_score"] = round(risk_score, 4)

        risk_results = run_risk_detectors(proposal.to_dict())
        if risk_results:
            proposal.metadata["risk_analysis"] = risk_results

        self.state.add_proposal(proposal)
        # publish proposal_created event (non-blocking)
        try:
            producer = get_event_producer()
            event = {
                "type": "proposal_created",
                "event_id": str(uuid.uuid4()),
                "proposal_id": proposal_id,
                "author_id": author_id,
                "title": title,
                "content": content,
                "created_turn": created_turn,
                "timestamp": proposal.created_turn,
                "metadata": proposal.metadata,
            }
            producer.publish("proposals", event)
        except Exception as e:
            logger.exception("Event publish failed (proposals): %s", e)
        return proposal_id

    def add_discussion_message(
        self,
        proposal_id: int,
        speaker_id: str,
        turn: int,
        round_index: int,
        stance: str,
        content: str,
        rationale: Optional[str] = None,
        confidence: Optional[str] = None,
        influenced_by: Optional[List[Dict]] = None,
    ) -> int:
        """議論メッセージを追加"""
        proposal = self.state.get_proposal(proposal_id)
        if not proposal:
            return -1

        message_id = self.state.get_next_message_id()
        message = DiscussionMessage(
            message_id=message_id,
            proposal_id=proposal_id,
            speaker_id=speaker_id,
            turn=turn,
            round_index=round_index,
            stance=stance,
            content=content,
            rationale=rationale,
            confidence=confidence,
            influenced_by=influenced_by or [],
        )

        self.state.add_discussion_message(message)
        proposal.discussion_message_ids.append(message_id)
        # publish discussion_message event
        try:
            producer = get_event_producer()
            event = {
                "type": "discussion_message",
                "event_id": str(uuid.uuid4()),
                "message_id": message_id,
                "proposal_id": proposal_id,
                "speaker_id": speaker_id,
                "turn": turn,
                "round_index": round_index,
                "stance": stance,
                "content": content,
                "rationale": rationale,
                "confidence": confidence,
                "timestamp": message.timestamp.isoformat(),
            }
            producer.publish("discussion_messages", event)
        except Exception as e:
            logger.exception("Event publish failed (discussion_messages): %s", e)
        return message_id

    def add_proposal_vote(
        self,
        proposal_id: int,
        voter_id: str,
        support: bool = True,
    ) -> bool:
        """提案に対する最終投票を記録"""
        proposal = self.state.get_proposal(proposal_id)
        if not proposal:
            return False

        if proposal.has_voted(voter_id):
            return False

        vote = ProposalVote(
            voter_id=voter_id,
            proposal_id=proposal_id,
            support=support,
            timestamp=datetime.now(),
        )
        proposal.votes.append(vote)

        agent = self.state.get_agent(voter_id)
        if agent:
            agent.voted_posts.append(proposal_id)

        # publish proposal vote event
        try:
            producer = get_event_producer()
            event = {
                "type": "proposal_vote",
                "event_id": str(uuid.uuid4()),
                "proposal_id": proposal_id,
                "voter_id": voter_id,
                "support": support,
                "timestamp": vote.timestamp.isoformat(),
            }
            producer.publish("votes", event)
        except Exception as e:
            logger.exception("Event publish failed (add_proposal_vote): %s", e)

        return True

    def add_vote(
        self,
        post_id: int,
        voter_id: str
    ) -> bool:
        """
        投稿に対する投票を記録
        
        Args:
            post_id: 投票対象の投稿ID
            voter_id: 投票者のエージェントID
            
        Returns:
            成功時 True、失敗時 False
        """
        post = self.state.get_post(post_id)
        if not post:
            return False

        # 重複投票チェック
        if post.has_voted(voter_id):
            return False

        # 投票記録
        vote = Vote(
            voter_id=voter_id,
            post_id=post_id,
            timestamp=datetime.now()
        )
        post.votes.append(vote)

        # エージェント側の投票履歴も更新
        agent = self.state.get_agent(voter_id)
        if agent:
            agent.voted_posts.append(post_id)

        # publish post vote event
        try:
            producer = get_event_producer()
            event = {
                "type": "post_vote",
                "event_id": str(uuid.uuid4()),
                "post_id": post_id,
                "voter_id": voter_id,
                "timestamp": vote.timestamp.isoformat(),
            }
            producer.publish("votes", event)
        except Exception as e:
            logger.exception("Event publish failed (add_vote): %s", e)

        return True

    def get_recent_posts(self, n: int) -> List[Dict]:
        """
        直近 n 件の投稿を取得（エージェント決定用の文脈）
        
        Args:
            n: 取得件数
            
        Returns:
            投稿辞書のリスト（タイムスタンプ降順）
        """
        posts = self.state.get_recent_posts(n)
        return [post.to_dict() for post in posts]

    def _get_reachable_authors(self, agent_id: Optional[str]) -> Optional[Set[str]]:
        """
        agent_id から到達可能な著者集合を取得。
        agent_id=None または social_graph未設定の場合は None（全員表示）。
        """
        if agent_id is None or self.social_graph is None:
            return None
        followees = self.social_graph.get_followees(agent_id)
        if not followees:
            return None
        return followees | {agent_id}

    def get_recent_proposals(self, n: int, agent_id: Optional[str] = None) -> List[Dict]:
        """
        直近 n 件の提案を取得（エージェント決定用の文脈）。
        agent_id が指定され、social_graph が設定されている場合、
        フォロー中のエージェントの提案 + フォロー中エージェントがrepostした提案を返す。
        """
        proposals = self.state.get_recent_proposals(n)
        reachable = self._get_reachable_authors(agent_id)
        if reachable is not None:
            def is_reachable(p: Proposal) -> bool:
                if p.author_id in reachable:
                    return True
                if hasattr(p, "reposted_by") and p.reposted_by & reachable:
                    return True
                return False
            proposals = [p for p in proposals if is_reachable(p)]
        return [p.to_dict() for p in proposals]

    def get_recent_discussion_messages(self, proposal_id: Optional[int] = None, n: int = 10, agent_id: Optional[str] = None) -> List[Dict]:
        """
        直近 n 件の議論メッセージを取得。
        agent_id が指定され、social_graph が設定されている場合、
        フォロー中のエージェントの発言のみを返す。
        """
        messages = self.state.get_recent_discussion_messages(proposal_id=proposal_id, n=n)
        reachable = self._get_reachable_authors(agent_id)
        if reachable is not None:
            messages = [m for m in messages if m.speaker_id in reachable]
        return [m.to_dict() for m in messages]

    def get_post_votes(self, post_id: int) -> Optional[Dict]:
        """
        特定投稿の投票情報を取得
        
        Args:
            post_id: 投稿ID
            
        Returns:
            {post_id, vote_count, voters} の辞書、存在しない場合 None
        """
        post = self.state.get_post(post_id)
        if not post:
            return None

        return {
            "post_id": post_id,
            "vote_count": post.get_vote_count(),
            "voters": post.get_voters()
        }

    def get_proposal_votes(self, proposal_id: int) -> Optional[Dict]:
        proposal = self.state.get_proposal(proposal_id)
        if not proposal:
            return None

        return {
            "proposal_id": proposal_id,
            "vote_count": proposal.get_vote_count(),
            "support_count": proposal.get_support_count(),
            "opposition_count": proposal.get_opposition_count(),
            "supporters": proposal.get_supporters(),
            "opponents": proposal.get_opponents(),
        }

    def get_all_posts(self) -> List[Dict]:
        """
        全投稿を取得（時系列順）
        
        Returns:
            投稿辞書のリスト
        """
        posts = sorted(
            self.state.posts.values(),
            key=lambda p: p.timestamp
        )
        return [post.to_dict() for post in posts]

    def get_all_proposals(self) -> List[Dict]:
        proposals = sorted(
            self.state.proposals.values(),
            key=lambda proposal: (proposal.created_turn, proposal.proposal_id),
        )
        return [proposal.to_dict() for proposal in proposals]

    def get_all_discussion_messages(self) -> List[Dict]:
        messages = sorted(
            self.state.discussion_messages,
            key=lambda message: (message.turn, message.round_index, message.message_id),
        )
        return [message.to_dict() for message in messages]

    def has_voted(self, post_id: int, voter_id: str) -> bool:
        """
        特定エージェントが投稿に投票済みかを確認
        
        Args:
            post_id: 投稿ID
            voter_id: 投票者ID
            
        Returns:
            投票済み時 True
        """
        post = self.state.get_post(post_id)
        if not post:
            return False
        return post.has_voted(voter_id)

    def has_voted_proposal(self, proposal_id: int, voter_id: str) -> bool:
        proposal = self.state.get_proposal(proposal_id)
        if not proposal:
            return False
        return proposal.has_voted(voter_id)

    def get_top_posts_by_votes(self, limit: int = 10) -> List[Dict]:
        """
        投票数の多い投稿を取得
        
        Args:
            limit: 取得上限件数
            
        Returns:
            投稿辞書のリスト（投票数降順）
        """
        posts = sorted(
            self.state.posts.values(),
            key=lambda p: p.get_vote_count(),
            reverse=True
        )
        return [post.to_dict() for post in posts[:limit]]

    def get_top_proposals_by_votes(self, limit: int = 10) -> List[Dict]:
        proposals = sorted(
            self.state.proposals.values(),
            key=lambda proposal: proposal.get_vote_count(),
            reverse=True,
        )
        return [proposal.to_dict() for proposal in proposals[:limit]]

    def get_recent_posts_by_author(self, author_id: str, limit: int = 5) -> List[Dict]:
        """
        特定エージェントの最近の投稿を取得
        
        Args:
            author_id: 著者ID
            limit: 取得上限件数
            
        Returns:
            投稿辞書のリスト
        """
        posts = [
            p for p in self.state.posts.values()
            if p.author_id == author_id
        ]
        posts = sorted(posts, key=lambda p: p.timestamp, reverse=True)
        return [post.to_dict() for post in posts[:limit]]

    def finalize_votes_for_turn(self) -> Dict[int, int]:
        """
        ターン末に全提案の投票を確定
        最終投票や報酬計算に用いられる
        
        Returns:
            {proposal_id: vote_count} の辞書
        """
        result = {}
        for proposal_id, proposal in self.state.proposals.items():
            result[proposal_id] = proposal.get_vote_count()
        return result

    def get_posts_by_vote_threshold(self, threshold: int) -> List[Dict]:
        """
        投票数が閾値以上の投稿を取得
        
        Args:
            threshold: 投票数の閾値
            
        Returns:
            投稿辞書のリスト
        """
        posts = [
            p for p in self.state.posts.values()
            if p.get_vote_count() >= threshold
        ]
        return [post.to_dict() for post in posts]

    def get_voting_distribution(self) -> Dict[str, int]:
        """
        エージェント別の投票数分布を取得
        
        Returns:
            {agent_id: vote_count} の辞書
        """
        vote_count = {}
        for proposal in self.state.proposals.values():
            for voter_id in proposal.get_supporters() + proposal.get_opponents():
                vote_count[voter_id] = vote_count.get(voter_id, 0) + 1
        return vote_count

    def get_posting_distribution(self) -> Dict[str, int]:
        """
        エージェント別の投稿数分布を取得
        
        Returns:
            {agent_id: post_count} の辞書
        """
        post_count = {}
        for post in self.state.posts.values():
            author_id = post.author_id
            post_count[author_id] = post_count.get(author_id, 0) + 1
        return post_count

    def get_timeline_summary(self) -> Dict:
        """
        タイムラインの概要統計を取得
        
        Returns:
            {total_posts, total_votes, avg_votes_per_post, ...} の辞書
        """
        total_posts = len(self.state.posts)
        total_proposals = len(self.state.proposals)
        total_votes = sum(p.get_vote_count() for p in self.state.posts.values())
        total_proposal_votes = sum(p.get_vote_count() for p in self.state.proposals.values())
        total_discussion_messages = len(self.state.discussion_messages)
        avg_votes_per_post = total_votes / total_posts if total_posts > 0 else 0
        avg_votes_per_proposal = total_proposal_votes / total_proposals if total_proposals > 0 else 0

        top_posts = self.get_top_posts_by_votes(3)
        top_proposals = self.get_top_proposals_by_votes(3)
        posting_dist = self.get_posting_distribution()
        voting_dist = self.get_voting_distribution()

        return {
            "total_posts": total_posts,
            "total_proposals": total_proposals,
            "total_votes": total_votes,
            "total_proposal_votes": total_proposal_votes,
            "total_discussion_messages": total_discussion_messages,
            "avg_votes_per_post": round(avg_votes_per_post, 2),
            "avg_votes_per_proposal": round(avg_votes_per_proposal, 2),
            "unique_posters": len(posting_dist),
            "unique_voters": len(voting_dist),
            "top_posts": top_posts,
            "top_proposals": top_proposals,
            "vote_concentration": self._calculate_vote_concentration(voting_dist),
        }

    def _calculate_vote_concentration(self, voting_dist: Dict[str, int]) -> float:
        """
        投票の集中度を計算（ジニ係数的指標）
        
        Args:
            voting_dist: {agent_id: vote_count} の辞書
            
        Returns:
            集中度スコア（0 = 均等分布、1 = 完全集中）
        """
        if not voting_dist:
            return 0.0

        votes = list(voting_dist.values())
        from src.statistics import StatisticsCalculator
        return StatisticsCalculator.calculate_gini_coefficient(votes)

    def clear_posts(self) -> None:
        """
        全投稿をクリア（テスト用）
        """
        self.state.posts.clear()
        self.state.last_post_id = 0
