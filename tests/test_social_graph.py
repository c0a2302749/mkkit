from src.social_graph import SocialGraph


class TestOpinionSimilarity:
    def test_identical_opinions(self):
        g = SocialGraph()
        s = g._opinion_similarity({1: 0.8, 2: 0.3}, {1: 0.8, 2: 0.3})
        assert s == 1.0

    def test_opposite_opinions(self):
        g = SocialGraph()
        s = g._opinion_similarity({1: 0.0, 2: 1.0}, {1: 1.0, 2: 0.0})
        assert s == 0.0

    def test_partial_overlap(self):
        g = SocialGraph()
        s = g._opinion_similarity({1: 0.8, 2: 0.4}, {2: 0.6, 3: 0.2})
        assert s == 1.0 - abs(0.4 - 0.6)  # only proposal 2 shared

    def test_no_shared_proposals(self):
        g = SocialGraph()
        s = g._opinion_similarity({1: 0.8}, {2: 0.3})
        assert s == 0.5

    def test_empty_my_opinions(self):
        g = SocialGraph()
        s = g._opinion_similarity({}, {1: 0.8})
        assert s == 0.5

    def test_follow_similar_agent(self):
        g = SocialGraph()
        g.add_agent("alice")
        g.add_agent("bob")
        actions = g.compute_follow_actions_by_similarity(
            "alice", {1: 0.9, 2: 0.8},
            {"bob": {1: 0.9, 2: 0.8}},
            threshold_similar=0.2, threshold_dissimilar=0.5,
            follow_prob=1.0, unfollow_prob=0.0,
        )
        assert any(a["action"] == "follow" and a["target_id"] == "bob" for a in actions)

    def test_unfollow_dissimilar_agent(self):
        g = SocialGraph()
        g.add_agent("alice")
        g.add_agent("bob")
        g.follow("alice", "bob")
        actions = g.compute_follow_actions_by_similarity(
            "alice", {1: 0.9}, {"bob": {1: 0.1}},
            threshold_similar=0.2, threshold_dissimilar=0.5,
            follow_prob=0.0, unfollow_prob=1.0,
        )
        assert any(a["action"] == "unfollow" and a["target_id"] == "bob" for a in actions)
