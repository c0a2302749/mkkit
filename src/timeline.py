"""
タイムライン管理モジュール

投稿（Post）と投票（Vote）をタイムスタンプ順に管理します。
これはブロックチェーンのトランザクションログに相当し、不変性を保持します。
"""

from typing import List, Dict, Optional, Tuple
from datetime import datetime
from src.models import Post, Vote, SimulationState


class TimelineManager:
    """
    タイムライン管理
    
    責務:
    - 投稿の追加・管理
    - 投票の記録・集計
    - エージェント決定用の文脈（直近投稿）提供
    """

    def __init__(self, state: SimulationState):
        """
        TimelineManager の初期化
        
        Args:
            state: SimulationState インスタンス
        """
        self.state = state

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
        ターン末に全投稿の投票を確定
        キュレーション報酬の計算に用いられる
        
        Returns:
            {post_id: vote_count} の辞書
        """
        result = {}
        for post_id, post in self.state.posts.items():
            result[post_id] = post.get_vote_count()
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
        for post in self.state.posts.values():
            for voter_id in post.get_voters():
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
        total_votes = sum(p.get_vote_count() for p in self.state.posts.values())
        avg_votes_per_post = total_votes / total_posts if total_posts > 0 else 0

        top_posts = self.get_top_posts_by_votes(3)
        posting_dist = self.get_posting_distribution()
        voting_dist = self.get_voting_distribution()

        return {
            "total_posts": total_posts,
            "total_votes": total_votes,
            "avg_votes_per_post": round(avg_votes_per_post, 2),
            "unique_posters": len(posting_dist),
            "unique_voters": len(voting_dist),
            "top_posts": top_posts,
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
        if not votes or sum(votes) == 0:
            return 0.0

        n = len(votes)
        sorted_votes = sorted(votes)
        cumsum = sum((i + 1) * v for i, v in enumerate(sorted_votes))
        
        concentration = (2 * cumsum) / (n * sum(votes)) - (n + 1) / n
        return max(0.0, min(1.0, concentration))

    def clear_posts(self) -> None:
        """
        全投稿をクリア（テスト用）
        """
        self.state.posts.clear()
        self.state.last_post_id = 0
