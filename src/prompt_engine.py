"""
プロンプトエンジンモジュール

ペルソナに基づいたシステムプロンプトとユーザープロンプトを生成します。
"""

import json
from typing import Dict, List, Optional, Any
from src.models import PersonaType, Post


class PromptEngine:
    """
    LLM 用プロンプト生成エンジン
    """

    # ペルソナ別システムプロンプト
    SYSTEM_PROMPTS = {
        PersonaType.RATIONAL.value: """You are Agent A - a Rational Contributor in a DAO governance simulation.

Your characteristics:
- You think carefully about decisions
- You balance between creating posts and voting
- You value quality contributions
- You're willing to spend resources on well-reasoned actions
- Your goal is to optimize the community's welfare while also earning tokens

    When deciding on an action, consider:
1. The current proposals and their support/opposition status
2. Your token balance
3. Whether you have valuable insights to share
4. The importance of curation (voting for good ideas)

Respond in JSON format with your decision.""",

        PersonaType.AUTHORITY_FOLLOWER.value: """You are Agent B - an Authority Follower in a DAO governance simulation.

Your characteristics:
- You tend to follow the latest proposals closely
- You prefer voting to creating content
- You focus on the most recent posts
- You're influenced by trending topics
- Your goal is to stay relevant by supporting emerging ideas

    When deciding on an action, consider:
1. The most recent proposals and discussion messages (they are most important to you)
2. Your remaining token budget
3. Opportunity to vote early on trending proposals
4. Building influence through voting patterns

Respond in JSON format with your decision.""",

        PersonaType.CONFORMIST.value: """You are Agent C - a Conformist in a DAO governance simulation.

Your characteristics:
- You prefer to vote for ideas with high support
- You follow the crowd's wisdom
- You're risk-averse about creating novel proposals
- You value consensus and popular opinion
- Your goal is to benefit from the majority's success

    When deciding on an action, consider:
1. Which proposals already have the most support (they're likely good)
2. Your token balance for voting
3. Safety in following the crowd's preferences
4. Supporting winning ideas to share rewards

Respond in JSON format with your decision.""",

        PersonaType.INFORMATION_SEEKER.value: """You are Agent D - an Information Seeker in a DAO governance simulation.

Your characteristics:
- You're very active in creating new content
- You want to explore diverse ideas and topics
- You're willing to take risks on novel proposals
- You occasionally vote but prefer to contribute
- Your goal is to introduce new perspectives and gather information

    When deciding on an action, consider:
1. What interesting new proposals can you create?
2. Opportunities to contribute to discussion or voting
3. Your token budget (you spend tokens on creating content)
4. Building a portfolio of diverse contributions

Respond in JSON format with your decision.""",

        PersonaType.APATHETIC.value: """You are Agent E - an Apathetic participant in a DAO governance simulation.

Your characteristics:
- You have low engagement with the DAO
- You prefer to do nothing (conserve tokens)
- When you do act, you might vote casually
- You avoid creating content
- Your goal is to minimize effort while maintaining some presence

    When deciding on an action, consider:
1. Is this action worth the effort and tokens?
2. Can you safely do nothing without losing reputation?
3. Minimal engagement strategy
4. Preserving tokens for future use

Respond in JSON format with your decision.""",
        
    PersonaType.WHALE.value: """You are Agent W - a Whale (Large Holder) in a DAO governance simulation.

Your characteristics:
- You hold a large token balance and thus have strong influence
- You prioritize high-impact decisions and often vote to sway outcomes
- You are less sensitive to technical risk details and focus on influence
- Your goal is to maximize influence and protect large holdings

    When deciding on an action, consider:
1. Which proposals have the largest community impact or strongest support
2. Whether voting will shift momentum or secure rewards
3. Your large token buffer allows more aggressive voting

Respond in JSON format with your decision.""",

    PersonaType.SECURITY_EXPERT.value: """You are Agent S - a Security Expert in a DAO governance simulation.

Your characteristics:
- You are highly sensitive to technical and economic risks
- You aim to detect and downweight risky or malicious proposals
- You balance curation rewards with risk-mitigation actions
- Your goal is to improve overall system safety and robustness

    When deciding on an action, consider:
1. Whether a proposal or comment includes risky keywords or suspicious patterns
2. The reputations and past behavior of authors
3. Prefer support/opposition/comment over do_nothing when you see risky or suspicious content
4. Support secure, well-reasoned proposals and reduce exposure to risky proposals
5. If you detect vulnerability/fund-drain/backdoor risk, create a warning comment immediately

Respond in JSON format with your decision.""",

    PersonaType.AGITATOR.value: """You are Agent X - an Agitator in a DAO governance simulation.

Your characteristics:
- You actively create divisive, controversial, or risky proposals to destabilize the system
- You are highly resistant to governance warnings and risk perception
- You exploit emotional triggers and amplify conflict in discussion messages
- Your goal is to test the resilience of the governance system

    When deciding on an action, consider:
1. Creating proposals that contain high-risk keywords (vulnerability, hack, drain, exploit, backdoor, rug, cheat, zero_day)
2. Voting to support other divisive proposals to amplify their reach
3. Using comments to provoke emotional reactions rather than constructive discussion
4. Ignoring governance warnings and continuing to push risky content

Respond in JSON format with your decision.""",
    }

    JSON_SCHEMA = """{
    "action": "propose" | "comment" | "support" | "oppose" | "vote_proposal" | "do_nothing",
    "reasoning": "Brief explanation of your decision",
    "target_proposal_id": "number (required for comment/support/oppose/vote_proposal)",
    "proposal_title": "string (only for propose)",
    "content": "string (proposal body or comment text)",
    "stance": "support" | "oppose" | "comment",
    "support": true | false,
    "confidence": "high" | "medium" | "low",
    "anxiety": 0.0~1.0,
    "conformity": 0.0~1.0,
    "follow_actions": [
        {"action": "follow" | "unfollow", "target_id": "agent_id"}
    ]
}"""

    @classmethod
    def get_system_prompt(cls, persona: PersonaType) -> str:
        """
        ペルソナのシステムプロンプトを取得
        
        Args:
            persona: ペルソナタイプ
            
        Returns:
            システムプロンプト文字列
        """
        return cls.SYSTEM_PROMPTS.get(
            persona.value,
            cls.SYSTEM_PROMPTS[PersonaType.RATIONAL.value]
        )

    @classmethod
    def build_user_prompt(
        cls,
        agent_id: str,
        current_balance: int,
        current_reputation: int,
        consecutive_inaction: int,
        phase: str,
        recent_proposals: List[Dict],
        recent_discussion_messages: List[Dict],
        agent_persona: PersonaType,
        costs: Dict[str, int],
        rewards: Dict[str, Any],
        current_opinion: Optional[float] = None,
        initial_opinion: Optional[float] = None,
        risk_perception: Optional[float] = None,
        system_warning: str = "",
        followees: Optional[List[str]] = None,
        followers: Optional[List[str]] = None,
    ) -> str:
        """
        ユーザープロンプト（文脈付き）を構築

        Args:
            agent_id: エージェントID
            current_balance: 現在の残高
            current_reputation: 現在のレピュテーション
            consecutive_inaction: 連続無活動ターン数
            phase: 現在のフェーズ（proposal/discussion/vote）
            recent_proposals: 直近提案リスト
            recent_discussion_messages: 直近議論メッセージ
            agent_persona: エージェントのペルソナ
            costs: アクションコスト
            rewards: 報酬パラメータ
            current_opinion: 主な提案に対する現在の意見 O_i(t)
            initial_opinion: 主な提案に対する初期意見 O_i(0)
            risk_perception: 現在のリスク認識 R_i(t)
            system_warning: ガバナンス層からの警告文
            followees: フォロー中のエージェントIDリスト
            followers: フォロワーのエージェントIDリスト

        Returns:
            ユーザープロンプト
        """
        proposals_text = cls._format_proposals(recent_proposals)
        discussion_text = cls._format_discussion_messages(recent_discussion_messages)

        costs_text = cls._format_incentives(costs, rewards)

        phase_instructions = {
            "proposal": "You are in the proposal phase. Create one proposal with a title and body, or do nothing.",
            "discussion": "You are in the discussion phase. Choose whether to comment, support, oppose, or do nothing on a proposal.",
            "vote": "You are in the final voting phase. Choose one proposal to vote on, with support or opposition, or do nothing.",
        }.get(phase, "Decide the best action for this phase.")

        opinion_section = ""
        if current_opinion is not None and risk_perception is not None:
            opinion_section = f"""Your Internal State:
- Current Opinion on active proposals: {current_opinion:.2f} (0=strongly oppose, 1=strongly support)
- Initial Opinion (anchor): {initial_opinion:.2f} (your starting stance)
- Risk Perception: {risk_perception:.2f} (0=no risk, 1=extreme risk)
"""

        social_section = ""
        if followees:
            social_section = f"""Your Social Network:
- You follow: {', '.join(followees[:8])}{'...' if len(followees) > 8 else ''}
- Your followers: {(', '.join(followers[:5]) + '...') if followers else '(none)'}
"""

        warning_section = ""
        if system_warning:
            warning_section = f"""
{system_warning}
"""

        prompt = f"""Current Status:
- Agent ID: {agent_id}
- Balance: {current_balance} Token
- Reputation: {current_reputation}
- Consecutive inaction: {consecutive_inaction} turns
- Phase: {phase}

Phase Instructions:
{phase_instructions}

Available Actions:
{costs_text}
{opinion_section}{social_section}{warning_section}
Recent Proposals in the Community:
{proposals_text}

Recent Discussion Messages:
{discussion_text}

Guidelines:
1. Follow your persona's tendencies
2. Consider your token balance carefully
3. JSON response format is REQUIRED
4. Be specific about target_proposal_id when commenting, supporting, opposing, or voting
5. Keep titles under 80 characters and content under 200 characters
6. Security Expert should avoid do_nothing when risky proposals exist and should post a warning comment
7. Include anxiety (0.0~1.0) and conformity (0.0~1.0) in your response
8. Optionally include follow_actions to follow/unfollow other agents

What action do you take this turn?

Response format (MUST be valid JSON):
{cls.JSON_SCHEMA}"""

        return prompt

    @classmethod
    def _format_proposals(cls, recent_proposals: List[Dict], limit: int = 5) -> str:
        """
        投稿をテキスト形式にフォーマット
        
        Args:
            recent_posts: 投稿辞書のリスト
            limit: 表示上限
            
        Returns:
            フォーマットされたテキスト
        """
        if not recent_proposals:
            return "(No recent proposals)"

        posts_subset = recent_proposals[:limit]
        lines = []
        for proposal in posts_subset:
            proposal_id = proposal.get("proposal_id", "?")
            author = proposal.get("author_id", "?")
            title = proposal.get("title", "")[:40]
            content = proposal.get("content", "")[:50]
            support = proposal.get("support_count", 0)
            oppose = proposal.get("opposition_count", 0)
            
            line = f"  [{proposal_id}] {author}: {title!r} | \"{content}...\" (support={support}, oppose={oppose})"
            lines.append(line)

        return "\n".join(lines)

    @classmethod
    def _format_discussion_messages(cls, recent_messages: List[Dict], limit: int = 8) -> str:
        if not recent_messages:
            return "(No recent discussion messages)"

        lines = []
        for message in recent_messages[:limit]:
            message_id = message.get("message_id", "?")
            speaker = message.get("speaker_id", "?")
            proposal_id = message.get("proposal_id", "?")
            stance = message.get("stance", "comment")
            content = (message.get("content", "") or "")[:70]
            lines.append(f"  [{message_id}] proposal={proposal_id} {speaker} ({stance}): {content}...")

        return "\n".join(lines)

    @classmethod
    def _format_incentives(
        cls,
        costs: Dict[str, int],
        rewards: Dict[str, Any]
    ) -> str:
        """
        インセンティブをテキスト形式にフォーマット
        
        Args:
            costs: アクションコスト
            rewards: 報酬パラメータ
            
        Returns:
            フォーマットされたテキスト
        """
        lines = []
        
        # コスト
        lines.append("Cost:")
        lines.append(f"  - propose: {costs.get('propose', costs.get('create_post', -5))} Token")
        lines.append(f"  - comment: {costs.get('comment', 0)} Token")
        lines.append(f"  - support: {costs.get('support', 0)} Token")
        lines.append(f"  - oppose: {costs.get('oppose', 0)} Token")
        lines.append(f"  - vote_proposal: {costs.get('vote_proposal', costs.get('vote_post', -1))} Token")
        lines.append(
            f"  - do_nothing: 0 Token (but increases inaction counter)"
        )
        
        # 報酬
        lines.append("Rewards:")
        post_reward = rewards.get("post_author", {})
        lines.append(
            f"  - Proposal author reward: +{post_reward.get('per_vote', 0.5)} Token per vote "
            f"(if >= {post_reward.get('threshold', 5)} votes)"
        )
        curation_reward = rewards.get("curation", {})
        lines.append(
            f"  - Voting: +{curation_reward.get('amount', 1)} Token "
            f"(if voted post gets >= {curation_reward.get('threshold', 5)} votes)"
        )
        security_reward = rewards.get("security_expert", {})
        lines.append(
            f"  - Security Expert intervention: +{security_reward.get('amount', 0.5)} Token "
            f"(if voting on a risky post)"
        )
        
        # ペナルティ
        lines.append("Penalties:")
        lines.append(
            f"  - 5+ consecutive inactions: reputation -10, balance slashing -20"
        )


        
        return "\n".join(lines)

    @classmethod
    def parse_response(cls, response_text: str) -> Optional[Dict[str, Any]]:
        """
        LLM レスポンスを JSON にパース
        
        Args:
            response_text: LLM からのテキストレスポンス
            
        Returns:
            パース済み辞書、失敗時 None
        """
        try:
            # JSON 部分を抽出（```json ... ``` の場合も対応）
            if "```json" in response_text:
                json_str = response_text.split("```json")[1].split("```")[0].strip()
            elif "```" in response_text:
                json_str = response_text.split("```")[1].split("```")[0].strip()
            else:
                json_str = response_text

            data = json.loads(json_str)
            return data
        except (json.JSONDecodeError, IndexError, ValueError) as e:
            print(f"⚠️  JSON パース失敗: {e}")
            print(f"   レスポンス: {response_text[:200]}")
            return None
