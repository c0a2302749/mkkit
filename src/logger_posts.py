"""
投稿タイムラインログモジュール

全投稿をその投票情報とともに JSON に記録します。
事後分析用です。
"""

from typing import List, Dict, Any
from pathlib import Path
import json
from src.utils import ensure_logs_dir


class PostTimelineLogger:
    """
    投稿タイムラインを JSON に記録
    """

    @staticmethod
    def save_posts_timeline(
        posts: List[Dict],
        filename: str = "posts_timeline.json"
    ) -> Path:
        """
        投稿タイムラインを JSON に保存
        
        Args:
            posts: 投稿辞書のリスト
            filename: 出力ファイル名
            
        Returns:
            保存されたファイルのパス
        """
        logs_dir = ensure_logs_dir()
        file_path = logs_dir / filename
        file_path.parent.mkdir(parents=True, exist_ok=True)

        data = {
            "total_posts": len(posts),
            "posts": posts
        }

        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        return file_path

    @staticmethod
    def build_posts_summary(posts: List[Dict]) -> Dict[str, Any]:
        """
        投稿のサマリーを構築
        
        Args:
            posts: 投稿辞書のリスト
            
        Returns:
            サマリー辞書
        """
        total_posts = len(posts)
        total_votes = sum(p.get("vote_count", 0) for p in posts)

        if posts:
            vote_counts = [p.get("vote_count", 0) for p in posts]
            avg_votes = total_votes / total_posts
            max_votes = max(vote_counts)
            min_votes = min(vote_counts)
        else:
            avg_votes = max_votes = min_votes = 0

        # 投稿者別集計
        posting_dist = {}
        for post in posts:
            author_id = post.get("author_id", "UNKNOWN")
            posting_dist[author_id] = posting_dist.get(author_id, 0) + 1

        # 投票者別集計
        voting_dist = {}
        for post in posts:
            for voter_id in post.get("voters", []):
                voting_dist[voter_id] = voting_dist.get(voter_id, 0) + 1

        return {
            "total_posts": total_posts,
            "total_votes": total_votes,
            "avg_votes_per_post": round(avg_votes, 2),
            "max_votes_per_post": max_votes,
            "min_votes_per_post": min_votes,
            "unique_authors": len(posting_dist),
            "unique_voters": len(voting_dist),
            "top_posts": sorted(posts, key=lambda p: p.get("vote_count", 0), reverse=True)[:5],
        }
