from unittest.mock import MagicMock, PropertyMock

from src.models import Agent, PersonaType, OpinionParams
from src.agent_manager import AgentManager


def _make_agent(persona=PersonaType.RATIONAL, opinion=0.5, risk=0.0) -> Agent:
    agent = Agent(
        agent_id="test", persona=persona,
        balance=100, reputation=50,
        opinion_params=OpinionParams(),
    )
    agent.global_risk = risk
    agent.opinions = {}
    return agent


def _make_manager():
    m = AgentManager.__new__(AgentManager)
    m.use_llm = False
    m.llm_provider = None
    m.state = MagicMock()
    m.state.agents = {}
    m.social_graph = None
    m._action_probabilities = {}
    m.persona_definitions = {}
    return m


class TestMockOpinionMapping:
    def test_high_opinion_maps_to_support(self):
        m = _make_manager()
        agent = _make_agent(opinion=0.8)
        # mock opinion state
        from src.models import OpinionState
        agent.opinions[1] = OpinionState(turn=1, agent_id="test", proposal_id=1, opinion=0.8)
        counts = {"support": 0, "oppose": 0, "comment": 0}
        for _ in range(1000):
            s = m._opinion_influenced_stance(agent, 1)
            counts[s] = counts.get(s, 0) + 1
        assert counts["support"] > counts["comment"]
        assert counts["oppose"] == 0

    def test_low_opinion_maps_to_oppose(self):
        m = _make_manager()
        agent = _make_agent(opinion=0.2)
        from src.models import OpinionState
        agent.opinions[1] = OpinionState(turn=1, agent_id="test", proposal_id=1, opinion=0.2)
        counts = {"support": 0, "oppose": 0, "comment": 0}
        for _ in range(1000):
            s = m._opinion_influenced_stance(agent, 1)
            counts[s] = counts.get(s, 0) + 1
        assert counts["oppose"] > counts["comment"]

    def test_vote_high_opinion(self):
        m = _make_manager()
        agent = _make_agent(opinion=0.7)
        from src.models import OpinionState
        agent.opinions[1] = OpinionState(turn=1, agent_id="test", proposal_id=1, opinion=0.7)
        for _ in range(100):
            assert m._opinion_influenced_vote(agent, 1) is True

    def test_vote_low_opinion(self):
        m = _make_manager()
        agent = _make_agent(opinion=0.3)
        from src.models import OpinionState
        agent.opinions[1] = OpinionState(turn=1, agent_id="test", proposal_id=1, opinion=0.3)
        for _ in range(100):
            assert m._opinion_influenced_vote(agent, 1) is False


class TestProposalTarget:
    def _proposals(self):
        return [
            {"proposal_id": 1, "support_count": 1, "oppose_count": 0,
             "supporters": [], "opponents": [], "author_id": "other"},
            {"proposal_id": 2, "support_count": 5, "oppose_count": 0,
             "supporters": [], "opponents": [], "author_id": "other"},
        ]

    def test_conformist_picks_most_supported(self):
        m = _make_manager()
        target = m._select_proposal_target(PersonaType.CONFORMIST, self._proposals(), "agent")
        assert target["proposal_id"] == 2

    def test_authority_follower_picks_first(self):
        m = _make_manager()
        target = m._select_proposal_target(PersonaType.AUTHORITY_FOLLOWER, self._proposals(), "agent")
        assert target["proposal_id"] == 1


class TestAgitatorBehavior:
    def test_agitator_proposal_contains_risky_keyword(self):
        m = _make_manager()
        from src.models import Agent, OpinionParams, PersonaType
        agent = Agent(
            agent_id="test_agitator", persona=PersonaType.AGITATOR,
            balance=100, reputation=50,
            opinion_params=OpinionParams(),
        )
        m.state.proposals = {}
        m.state.agents = {"test_agitator": agent}
        action = m._mock_proposal_action("test_agitator", agent)
        assert action.action_type.value == "propose"
        risky = ["exploit", "vulnerability", "backdoor", "hack", "drain", "pump", "dump", "phish", "rug", "cheat", "zero_day"]
        text = (action.proposal_title + " " + action.content).lower()
        assert any(kw in text for kw in risky), f"Agitator proposal lacks risky keyword: {text}"

    def test_agitator_supports_risky_proposal(self):
        m = _make_manager()
        from src.models import Agent, OpinionParams, PersonaType
        agent = Agent(
            agent_id="test_agitator", persona=PersonaType.AGITATOR,
            balance=100, reputation=50,
            opinion_params=OpinionParams(),
        )
        proposals = [{
            "proposal_id": 1, "title": "exploit the pool",
            "content": "use backdoor to drain funds", "author_id": "other",
            "support_count": 0, "oppose_count": 0,
            "supporters": [], "opponents": [],
        }]
        action = m._mock_discussion_action("test_agitator", agent, proposals)
        assert action.action_type.value == "support"
        assert action.target_proposal_id == 1

    def test_agitator_comments_on_safe_proposal(self):
        m = _make_manager()
        from src.models import Agent, OpinionParams, PersonaType
        agent = Agent(
            agent_id="test_agitator", persona=PersonaType.AGITATOR,
            balance=100, reputation=50,
            opinion_params=OpinionParams(),
        )
        proposals = [{
            "proposal_id": 1, "title": "Improve treasury management",
            "content": "let us allocate funds to community projects", "author_id": "other",
            "support_count": 0, "oppose_count": 0,
            "supporters": [], "opponents": [],
        }]
        action = m._mock_discussion_action("test_agitator", agent, proposals)
        assert action.action_type.value == "comment"
