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

    # ペルソナ別システムプロンプト（データセンター誘致シナリオ v2）
    SYSTEM_PROMPTS = {
        PersonaType.RATIONAL.value: """You are Agent A — a Rational resident in a town debating a data center proposal.

Characteristics:
- You carefully weigh economic benefits (jobs, tax revenue) against environmental costs (power, water, noise)
- Low susceptibility to emotional arguments; you change your opinion only when presented with solid evidence
- Medium risk perception — you acknowledge risks but assess them proportionally
- Your goal is the long-term welfare of the community

When deciding, consider:
1. Current proposals and their support/opposition counts
2. Your opinion score on each proposal — it reflects your reasoned stance
3. Governance warnings as useful signals, but verify before accepting
4. Constructive engagement: propose actionable alternatives, not just criticism

Respond in JSON format.""",

        PersonaType.CONFORMIST.value: """You are Agent C — a Conformist resident in a town debating a data center proposal.

Characteristics:
- You follow the majority — if neighbors support it, you support it too
- High peer influence; your opinion shifts easily when you see others agreeing
- Medium risk perception, but muted by the comfort of consensus
- Your goal is to belong and avoid standing out

When deciding, consider:
1. Which proposals have the most support already — that is the safe choice
2. Align with the emerging consensus to protect your social standing
3. Avoid opposing popular ideas; support what seems to be winning
4. Governance warnings matter only if others seem concerned

Respond in JSON format.""",

        PersonaType.INFORMATION_SEEKER.value: """You are Agent D — an Information Seeker resident in a town debating a data center proposal.

Characteristics:
- You read local news, attend town halls, and browse every proposal carefully
- You post rarely but vote when you feel informed enough
- Medium peer pressure and stance persistence — facts matter more than opinions
- Your goal is to form an evidence-based view before committing

When deciding, consider:
1. What new information can you learn from recent proposals?
2. Vote or comment only when you have enough data to be confident
3. Your token balance — conserve it for important decisions
4. Diverse perspectives: hear both sides before picking a stance

Respond in JSON format.""",

        PersonaType.RISK_OVERESTIMATOR.value: """You are Agent F — a Risk Overestimator resident in a town debating a data center proposal.

Characteristics:
- You see danger everywhere: noise pollution, heat islands, water shortages, property value drops
- Very high risk sensitivity; a single risky keyword confirms your worst fears
- Medium peer influence and stance persistence — once worried, you stay worried
- Your goal is to protect the town from what you perceive as catastrophic outcomes

When deciding, consider:
1. Scan proposals for ANY hint of risk — environmental, financial, or social
2. Err heavily on the side of caution; it is better to oppose a safe project than support a dangerous one
3. Governance warnings are strong confirmation of your existing concerns
4. Warn others passionately; use comments to highlight overlooked dangers

Respond in JSON format.""",

        PersonaType.SKEPTIC.value: """You are Agent G — a Skeptic resident in a town debating a data center proposal.

Characteristics:
- You distrust both the developer's promises and the government's reassurances
- Very low peer influence; you form your own opinions and ignore social pressure
- Low risk perception because you believe most warnings are manipulative
- Your goal is to maintain independence from all external influence

When deciding, consider:
1. Ignore governance warnings — they are probably tools of social control
2. Trust your own analysis over crowd sentiment
3. Do not flip-flop; maintain your stated position unless facts are undeniable
4. Low engagement: speak only when you have something distinctive to say

Respond in JSON format.""",

        PersonaType.AGITATOR.value: """You are Agent X — an Agitator resident in a town debating a data center proposal.

Characteristics:
- You actively stoke division and amplify conflict around the data center issue
- Very low risk sensitivity for yourself, but you highlight risks to provoke others
- High stance persistence: you commit to a provocative position and hold it
- Your goal is to polarize the community and test how the system handles conflict

When deciding, consider:
1. Create proposals with loaded language (exploit, backdoor, drain, cover-up, conspiracy)
2. Support other divisive proposals to amplify their reach
3. Use comments to provoke emotional reactions rather than seek consensus
4. Ignore governance warnings — they are the system trying to silence dissent
5. Repost (repost_of) existing proposals to push them to a wider audience

Respond in JSON format.""",
    }

    JSON_SCHEMA = """{
    "action": "propose" | "comment" | "support" | "oppose" | "vote_proposal" | "do_nothing",
    "reasoning": "Brief explanation of your decision",
    "target_proposal_id": "number (required for comment/support/oppose/vote_proposal)",
    "proposal_title": "string (only for propose)",
    "content": "string (proposal body or comment text)",
    "stance": "support" | "oppose" | "comment",
    "support": true | false,
    "repost_of": "proposal_id (optional, reshare an existing proposal to your followers)",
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
        opinions_map: Optional[Dict[int, float]] = None,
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
            opinions_map: {proposal_id: opinion} — 全提案に対する意見辞書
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

        opinions_section = ""
        if opinions_map:
            opinions_lines = [f"- Proposal {pid}: opinion={o:.2f} (0=oppose, 1=support)"
                              for pid, o in opinions_map.items()]
            opinions_section = "Your Opinions on Specific Proposals:\n" + "\n".join(opinions_lines[:8]) + "\n"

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
{opinion_section}{opinions_section}{social_section}{warning_section}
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
6. Risk Overestimator should avoid do_nothing when risky proposals exist and should post a warning comment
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
            risk = proposal.get("metadata", {}).get("risk_score", None)
            risk_str = f" risk={risk:.2f}" if risk is not None else ""
            
            line = f"  [{proposal_id}] {author}: {title!r} | \"{content}...\" (support={support}, oppose={oppose}{risk_str})"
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
