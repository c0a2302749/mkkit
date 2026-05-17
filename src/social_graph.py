"""
ソーシャルネットワーク管理モジュール

エージェント間のフォロー関係を管理。
動的ネットワーク: エージェントは毎ターンフォロー/アンフォロー可能。
"""

import random
import math
from typing import Dict, List, Set, Optional, Tuple, Any


class SocialGraph:
    """
    エージェント間のフォロー関係を管理する有向グラフ。

    followees: 自分がフォローしている人々（情報の入手先）
    followers: 自分をフォローしている人々（影響の及ぼす先）
    """

    def __init__(self):
        self.adjacency: Dict[str, Set[str]] = {}
        self.reverse: Dict[str, Set[str]] = {}

    def add_agent(self, agent_id: str) -> None:
        if agent_id not in self.adjacency:
            self.adjacency[agent_id] = set()
        if agent_id not in self.reverse:
            self.reverse[agent_id] = set()

    def follow(self, follower: str, followee: str) -> bool:
        if follower == followee:
            return False
        self.add_agent(follower)
        self.add_agent(followee)
        if followee not in self.adjacency[follower]:
            self.adjacency[follower].add(followee)
            self.reverse[followee].add(follower)
            return True
        return False

    def unfollow(self, follower: str, followee: str) -> bool:
        if followee in self.adjacency.get(follower, set()):
            self.adjacency[follower].discard(followee)
            self.reverse[followee].discard(follower)
            return True
        return False

    def get_followees(self, agent_id: str) -> Set[str]:
        return self.adjacency.get(agent_id, set())

    def get_followers(self, agent_id: str) -> Set[str]:
        return self.reverse.get(agent_id, set())

    def get_all_agents(self) -> List[str]:
        return list(self.adjacency.keys())

    @property
    def num_edges(self) -> int:
        return sum(len(fs) for fs in self.adjacency.values())

    @property
    def density(self) -> float:
        n = len(self.adjacency)
        if n <= 1:
            return 0.0
        return self.num_edges / (n * (n - 1))

    def get_hub_agents(self, top_n: int = 3) -> List[Tuple[str, int]]:
        sorted_agents = sorted(
            self.reverse.items(),
            key=lambda item: len(item[1]),
            reverse=True,
        )
        return [(aid, len(flwrs)) for aid, flwrs in sorted_agents[:top_n]]

    def process_follow_actions(self, actions: List[Dict]) -> Dict[str, int]:
        follows = 0
        unfollows = 0
        for action in actions:
            follower = action.get("agent_id")
            for fa in action.get("follow_actions", []):
                if fa.get("action") == "follow":
                    if self.follow(follower, fa.get("target_id")):
                        follows += 1
                elif fa.get("action") == "unfollow":
                    if self.unfollow(follower, fa.get("target_id")):
                        unfollows += 1
        return {"follows": follows, "unfollows": unfollows}

    def compute_follow_actions_by_similarity(
        self,
        agent_id: str,
        opinions: Dict[int, float],
        all_agent_opinions: Dict[str, Dict[int, float]],
        threshold_similar: float = 0.2,
        threshold_dissimilar: float = 0.5,
        follow_prob: float = 0.05,
        unfollow_prob: float = 0.3,
    ) -> List[Dict]:
        """
        意見の類似度に基づく自動フォロー/アンフォロー。

        類似しているエージェントを確率的にフォロー、
        乖離しているエージェントを確率的にアンフォロー。
        """
        actions = []
        my_opinions = opinions

        for other_id, other_opinions in all_agent_opinions.items():
            if other_id == agent_id:
                continue

            similarity = self._opinion_similarity(my_opinions, other_opinions)
            is_following = other_id in self.get_followees(agent_id)

            if not is_following and similarity > (1.0 - threshold_similar):
                if random.random() < follow_prob:
                    actions.append({"action": "follow", "target_id": other_id})

            elif is_following and similarity < (1.0 - threshold_dissimilar):
                if random.random() < unfollow_prob:
                    actions.append({"action": "unfollow", "target_id": other_id})

        return actions

    def _opinion_similarity(
        self,
        my_opinions: Dict[int, float],
        other_opinions: Dict[int, float],
    ) -> float:
        """
        共通提案に対する意見の平均絶対差に基づく類似度。
        1.0 = 完全一致, 0.0 = 真逆。
        共通提案がない場合は 0.5 を返す。
        """
        shared = set(my_opinions.keys()) & set(other_opinions.keys())
        if not shared:
            return 0.5
        diffs = [abs(my_opinions[k] - other_opinions[k]) for k in shared]
        return 1.0 - (sum(diffs) / len(diffs))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "num_agents": len(self.adjacency),
            "num_edges": self.num_edges,
            "density": round(self.density, 4),
            "adjacency": {
                aid: sorted(list(followees))
                for aid, followees in self.adjacency.items()
            },
            "reverse": {
                aid: sorted(list(followers))
                for aid, followers in self.reverse.items()
            },
            "hub_agents": self.get_hub_agents(),
        }

    @classmethod
    def generate(
        cls,
        topology: str,
        agents: List[str],
        params: Optional[Dict] = None,
    ) -> "SocialGraph":
        if params is None:
            params = {}

        methods = {
            "random": cls._generate_random,
            "small_world": cls._generate_small_world,
            "scale_free": cls._generate_scale_free,
            "community": cls._generate_community,
            "complete": cls._generate_complete,
        }

        generator = methods.get(topology, cls._generate_small_world)
        return generator(agents, params)

    @classmethod
    def _generate_random(
        cls, agents: List[str], params: Dict
    ) -> "SocialGraph":
        g = cls()
        edge_prob = params.get("edge_prob", 0.3)
        for aid in agents:
            g.add_agent(aid)
        for i, a in enumerate(agents):
            for j, b in enumerate(agents):
                if i != j and random.random() < edge_prob:
                    g.follow(a, b)
        return g

    @classmethod
    def _generate_small_world(
        cls, agents: List[str], params: Dict
    ) -> "SocialGraph":
        g = cls()
        n = len(agents)
        k = min(params.get("k", 4), n - 1)
        p = params.get("p", 0.1)

        for aid in agents:
            g.add_agent(aid)

        for i, aid in enumerate(agents):
            for d in range(1, k // 2 + 1):
                j = (i + d) % n
                if random.random() < p:
                    j = random.randrange(0, n)
                    while j == i:
                        j = random.randrange(0, n)
                g.follow(aid, agents[j])
                g.follow(agents[j], aid)

        return g

    @classmethod
    def _generate_scale_free(
        cls, agents: List[str], params: Dict
    ) -> "SocialGraph":
        g = cls()
        m = params.get("m", 2)

        for i, aid in enumerate(agents):
            g.add_agent(aid)
            if i == 0:
                continue

            targets = []
            existing = agents[:i]
            if len(existing) <= m:
                targets = existing[:]
            else:
                degrees = [len(g.get_followers(e)) + len(g.get_followees(e)) + 1 for e in existing]
                total = sum(degrees)
                for _ in range(m):
                    r = random.random() * total
                    cum = 0
                    for idx, e in enumerate(existing):
                        cum += degrees[idx]
                        if r <= cum:
                            targets.append(e)
                            degrees[idx] = 0
                            total = sum(degrees)
                            break

            for t in targets:
                g.follow(aid, t)
                g.follow(t, aid)

        return g

    @classmethod
    def _generate_community(
        cls, agents: List[str], params: Dict
    ) -> "SocialGraph":
        g = cls()
        n = len(agents)
        num_communities = min(params.get("num_communities", 3), n)
        intra_prob = params.get("intra_prob", 0.6)
        inter_prob = params.get("inter_prob", 0.05)

        for aid in agents:
            g.add_agent(aid)

        communities = [[] for _ in range(num_communities)]
        for i, aid in enumerate(agents):
            communities[i % num_communities].append(aid)

        for ci in range(num_communities):
            for a in communities[ci]:
                for b in communities[ci]:
                    if a != b and random.random() < intra_prob:
                        g.follow(a, b)

        for ci in range(num_communities):
            for cj in range(num_communities):
                if ci >= cj:
                    continue
                for a in communities[ci]:
                    for b in communities[cj]:
                        if random.random() < inter_prob:
                            g.follow(a, b)
                            g.follow(b, a)

        return g

    @classmethod
    def _generate_complete(
        cls, agents: List[str], params: Dict
    ) -> "SocialGraph":
        g = cls()
        for aid in agents:
            g.add_agent(aid)
        for a in agents:
            for b in agents:
                if a != b:
                    g.follow(a, b)
        return g
