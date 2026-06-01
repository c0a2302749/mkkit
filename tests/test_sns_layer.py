import random
import math
from src.models import SimulationState, Proposal, Agent, PersonaType, OpinionState
from src.social_graph import SocialGraph
from src.timeline import TimelineManager


# ====================================================================
# B. 情報伝播 — TimelineManager フォローベースフィルタリング
# ====================================================================

class TestInformationPropagation:

    @staticmethod
    def _state_with_proposals(authors):
        state = SimulationState()
        for a in authors:
            pid = state.get_next_proposal_id()
            state.add_proposal(Proposal(
                proposal_id=pid, author_id=a,
                title=f"prop by {a}", content=f"content from {a}",
                created_turn=1,
            ))
        return state

    def test_followee_proposals_visible(self):
        state = self._state_with_proposals(["alice", "bob"])
        g = SocialGraph()
        g.add_agent("alice"); g.add_agent("bob")
        g.follow("alice", "bob")
        tm = TimelineManager(state, social_graph=g)
        ids = [p["proposal_id"] for p in tm.get_recent_proposals(10, "alice")]
        assert all(p.proposal_id in ids for p in state.proposals.values() if p.author_id == "bob")

    def test_non_followee_proposals_hidden(self):
        state = self._state_with_proposals(["alice", "bob", "charlie"])
        g = SocialGraph()
        for a in ["alice", "bob", "charlie"]:
            g.add_agent(a)
        g.follow("alice", "bob")
        tm = TimelineManager(state, social_graph=g)
        ids = [p["proposal_id"] for p in tm.get_recent_proposals(10, "alice")]
        assert all(p.proposal_id not in ids for p in state.proposals.values() if p.author_id == "charlie")

    def test_own_proposals_always_visible(self):
        state = self._state_with_proposals(["alice", "bob"])
        g = SocialGraph()
        g.add_agent("alice"); g.add_agent("bob")
        g.follow("alice", "bob")
        tm = TimelineManager(state, social_graph=g)
        ids = [p["proposal_id"] for p in tm.get_recent_proposals(10, "alice")]
        assert any(p.proposal_id in ids for p in state.proposals.values() if p.author_id == "alice")

    def test_no_graph_shows_all(self):
        state = self._state_with_proposals(["alice", "bob"])
        tm = TimelineManager(state, social_graph=None)
        ids = [p["proposal_id"] for p in tm.get_recent_proposals(10, "alice")]
        assert len(ids) == len(state.proposals)

    def test_repost_propagation(self):
        state = self._state_with_proposals(["alice", "bob", "charlie"])
        g = SocialGraph()
        for a in ["alice", "bob", "charlie"]:
            g.add_agent(a)
        g.follow("alice", "bob")
        cp = next(p for p in state.proposals.values() if p.author_id == "charlie")
        cp.reposted_by.add("bob")
        tm = TimelineManager(state, social_graph=g)
        ids = [p["proposal_id"] for p in tm.get_recent_proposals(10, "alice")]
        assert cp.proposal_id in ids


# ====================================================================
# A. トポロジー特性
# ====================================================================

class TestTopologyProperties:

    N = 30

    @staticmethod
    def _clustering(g: SocialGraph) -> float:
        cs = []
        for node in g.get_all_agents():
            nbrs = g.get_followees(node) | g.get_followers(node)
            k = len(nbrs)
            if k < 2:
                cs.append(0.0)
                continue
            nl = list(nbrs)
            e = 0
            for i in range(len(nl)):
                for j in range(i + 1, len(nl)):
                    if nl[j] in g.get_followees(nl[i]) or nl[i] in g.get_followees(nl[j]):
                        e += 1
            cs.append(2.0 * e / (k * (k - 1)))
        return sum(cs) / len(cs) if cs else 0.0

    @staticmethod
    def _follower_counts(g: SocialGraph):
        return [len(g.get_followers(a)) for a in g.get_all_agents()]

    def test_random_network_uniform_degree(self):
        random.seed(42)
        agents = [f"a{i}" for i in range(self.N)]
        g = SocialGraph.generate("random", agents, {"edge_prob": 0.3})
        counts = self._follower_counts(g)
        m = sum(counts) / len(counts)
        s = math.sqrt(sum((c - m) ** 2 for c in counts) / len(counts))
        assert s < m * 0.9

    def test_scale_free_has_hubs(self):
        random.seed(42)
        agents = [f"a{i}" for i in range(self.N)]
        g = SocialGraph.generate("scale_free", agents, {"m": 2})
        counts = self._follower_counts(g)
        max_c = max(counts)
        mean_c = sum(counts) / len(counts)
        assert max_c > mean_c * 3

    def test_scale_free_degree_inequality(self):
        random.seed(42)
        agents = [f"a{i}" for i in range(self.N)]
        g_sf = SocialGraph.generate("scale_free", agents, {"m": 2})
        g_rd = SocialGraph.generate("random", agents, {"edge_prob": 0.3})
        sf_counts = sorted(self._follower_counts(g_sf))
        rd_counts = sorted(self._follower_counts(g_rd))
        sf_ratio = sf_counts[-1] / max(sf_counts[len(sf_counts) // 4], 1)
        rd_ratio = rd_counts[-1] / max(rd_counts[len(rd_counts) // 4], 1)
        assert sf_ratio > rd_ratio * 2

    def test_small_world_higher_clustering_than_random(self):
        random.seed(42)
        agents = [f"a{i}" for i in range(50)]
        n = len(agents)
        k = 4
        sw = SocialGraph.generate("small_world", agents, {"k": k, "p": 0.1})
        rg = SocialGraph.generate("random", agents, {"edge_prob": k / (n - 1)})
        c_sw = self._clustering(sw)
        c_rg = self._clustering(rg)
        assert c_sw > c_rg * 1.5


# ====================================================================
# D. 個人曝露バイアス
# ====================================================================

class TestExposureBias:

    def _setup(self, opinions: list):
        state = SimulationState()
        agents = {}
        g = SocialGraph()
        for i, (aid, op) in enumerate(opinions):
            pid = state.get_next_proposal_id()
            state.add_proposal(Proposal(
                proposal_id=pid, author_id=aid,
                title=f"by {aid}", content="",
                created_turn=1,
            ))
            agent = Agent(agent_id=aid, persona=PersonaType.RATIONAL, balance=100, reputation=50)
            agent.opinions[pid] = OpinionState(turn=1, agent_id=aid, proposal_id=pid, opinion=op)
            state.add_agent(agent)
            g.add_agent(aid)
            agents[aid] = agent
        return state, g, agents

    def test_echo_chamber_high_bias(self):
        state, g, agents = self._setup([
            ("alice", 0.5), ("bob", 0.9), ("charlie", 0.9), ("dave", 0.9),
        ])
        for aid in ["bob", "charlie", "dave"]:
            g.follow("alice", aid)
        tm = TimelineManager(state, social_graph=g)
        proposals = tm.get_recent_proposals(10, "alice")
        opinions = []
        for p in proposals:
            pid = p["proposal_id"]
            if pid in agents["alice"].opinions:
                opinions.append(agents["alice"].opinions[pid].opinion)
            else:
                for aid in ["bob", "charlie", "dave"]:
                    if pid in agents[aid].opinions:
                        opinions.append(agents[aid].opinions[pid].opinion)
        avg = sum(opinions) / len(opinions) if opinions else 0.5
        bias = abs(avg - 0.5) * 2
        assert bias > 0.6

    def test_diverse_low_bias(self):
        state, g, agents = self._setup([
            ("alice", 0.5), ("bob", 0.48), ("charlie", 0.52),
        ])
        g.follow("alice", "bob"); g.follow("alice", "charlie")
        tm = TimelineManager(state, social_graph=g)
        proposals = tm.get_recent_proposals(10, "alice")
        opinions = []
        for p in proposals:
            pid = p["proposal_id"]
            for aid in ["bob", "charlie"]:
                if pid in agents[aid].opinions:
                    opinions.append(agents[aid].opinions[pid].opinion)
        avg = sum(opinions) / len(opinions) if opinions else 0.5
        bias = abs(avg - 0.5) * 2
        assert bias < 0.1


# ====================================================================
# C. 情報カスケード
# ====================================================================

class TestInformationCascade:

    N = 30

    @staticmethod
    def _reach_count(g: SocialGraph, state: SimulationState, proposal_id: int):
        tm = TimelineManager(state, social_graph=g)
        count = 0
        for a in g.get_all_agents():
            ids = [p["proposal_id"] for p in tm.get_recent_proposals(100, a)]
            if proposal_id in ids:
                count += 1
        return count

    def _scale_free_with_proposals(self):
        agents = [f"a{i}" for i in range(self.N)]
        g = SocialGraph.generate("scale_free", agents, {"m": 2})
        state = SimulationState()
        hub = g.get_hub_agents(1)[0][0]
        counts = [(a, len(g.get_followers(a))) for a in agents]
        nontrivial = [(a, c) for a, c in counts if c > 0 and a != hub]
        leaf = min(nontrivial, key=lambda x: x[1])[0]

        for label, author in [("hub", hub), ("leaf", leaf)]:
            for _ in range(3):
                pid = state.get_next_proposal_id()
                state.add_proposal(Proposal(
                    proposal_id=pid, author_id=author, title=f"by {label}", content="", created_turn=1,
                ))
        return g, state, hub, leaf

    def test_hub_repost_reaches_more_agents(self):
        random.seed(42)
        g, state, hub, leaf = self._scale_free_with_proposals()
        hub_pid = next(pid for pid, p in state.proposals.items() if p.author_id == hub)
        leaf_pid = next(pid for pid, p in state.proposals.items() if p.author_id == leaf)
        state.get_proposal(hub_pid).reposted_by.add(hub)
        state.get_proposal(leaf_pid).reposted_by.add(leaf)
        hub_reach = self._reach_count(g, state, hub_pid)
        leaf_reach = self._reach_count(g, state, leaf_pid)
        assert hub_reach > leaf_reach

    def test_scale_free_reach_exceeds_random(self):
        random.seed(42)
        agents = [f"a{i}" for i in range(self.N)]
        sf = SocialGraph.generate("scale_free", agents, {"m": 2})
        n = len(agents)
        rd = SocialGraph.generate("random", agents, {"edge_prob": sf.num_edges / (n * (n - 1))})
        hub_sf = sf.get_hub_agents(1)[0][0]
        hub_rd = rd.get_hub_agents(1)[0][0]

        state_sf = SimulationState()
        state_rd = SimulationState()
        pid_sf = state_sf.get_next_proposal_id()
        state_sf.add_proposal(Proposal(proposal_id=pid_sf, author_id="creator", title="p", content="", created_turn=1))
        state_sf.get_proposal(pid_sf).reposted_by.add(hub_sf)
        pid_rd = state_rd.get_next_proposal_id()
        state_rd.add_proposal(Proposal(proposal_id=pid_rd, author_id="creator", title="p", content="", created_turn=1))
        state_rd.get_proposal(pid_rd).reposted_by.add(hub_rd)

        sf_reach = self._reach_count(sf, state_sf, pid_sf)
        rd_reach = self._reach_count(rd, state_rd, pid_rd)
        assert sf_reach > rd_reach

    def test_scale_free_cv_exceeds_random(self):
        random.seed(42)
        agents = [f"a{i}" for i in range(self.N)]
        sf = SocialGraph.generate("scale_free", agents, {"m": 2})
        rd = SocialGraph.generate("random", agents, {"edge_prob": 0.3})
        sf_c = [len(sf.get_followers(a)) for a in agents]
        rd_c = [len(rd.get_followers(a)) for a in agents]
        def cv(vals):
            m = sum(vals) / len(vals)
            if m == 0: return 0.0
            return math.sqrt(sum((v - m) ** 2 for v in vals) / len(vals)) / m
        assert cv(sf_c) > cv(rd_c) * 2
