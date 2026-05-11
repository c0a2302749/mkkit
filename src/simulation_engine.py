"""
シミュレーションエンジンモジュール

ターン管理とシミュレーションの全体的な実行フローをオーケストレートします。
"""

import asyncio
from typing import List, Dict, Tuple, Optional
from datetime import datetime
from src.models import SimulationState, ActionType, TransactionType, PersonaType, BeliefUpdate
from src.ledger import Ledger
from src.timeline import TimelineManager
from src.agent_manager import AgentManager
from src.action_validator import ActionValidator
from src.incentives import IncentiveEngine
from src.config_loader import ConfigLoader


class SimulationEngine:
    """
    シミュレーションエンジン
    
    責務:
    - ターンループの管理
    - state 遷移のオーケストレーション
    - 各コンポーネント（Ledger, Timeline, Agent, Incentive）の連携
    """

    def __init__(self):
        """
        SimulationEngine の初期化
        """
        self.state = SimulationState()
        self.ledger = Ledger(self.state)
        self.timeline = TimelineManager(self.state)
        self.agent_manager = AgentManager(self.state)
        self.action_validator = ActionValidator(self.state, self.timeline)
        self.incentive_engine = IncentiveEngine(self.state, self.ledger, self.timeline)
        self._risky_keywords = ["exploit", "vulnerability", "backdoor", "hack", "phish", "drain"]
        self.previous_actions: Dict[str, ActionType] = {}  # 前ターンのアクション記録

    def _is_risky_text(self, text: Optional[str]) -> bool:
        """簡易キーワードベースでリスク情報を検出"""
        if not text:
            return False
        t = text.lower()
        return any(k in t for k in self._risky_keywords)

    def initialize_simulation(
        self,
        num_turns: int = 50,
        num_agents: int = 5,
        initial_balance: int = 100,
        initial_reputation: int = 50,
        random_seed: Optional[int] = None,
        scenario_config: Optional[Dict] = None
    ) -> None:
        """
        シミュレーションを初期化
        
        Args:
            num_turns: シミュレーション期間（ターン数）
            num_agents: エージェント数
            initial_balance: 初期トークン残高
            initial_reputation: 初期レピュテーション
            random_seed: 乱数シード（再現性確保用）
        """
        if random_seed is not None:
            self.agent_manager.reset_seed(random_seed)

        # 設定をロード
        simulation_config = ConfigLoader.load_simulation_config()
        incentive_config = ConfigLoader.load_incentives_config()

        self.state.current_turn = 0
        self.state.num_turns = num_turns
        self.state.config = {
            "simulation": simulation_config.get("simulation", {}),
            "incentives": incentive_config.get("incentives", {}),
            "scenario": scenario_config or {},
        }

        # エージェントをロードして初期化
        self.agent_manager.load_agents_from_config(limit=num_agents)
        agent_defs = ConfigLoader.get_agents_list(limit=num_agents)
        self.ledger.initialize_agents(agent_defs, initial_balance, initial_reputation)

        # シナリオ定義に initial_seed_posts があれば、ターン開始前に初期投稿として投入する
        if scenario_config:
            for seed_post in scenario_config.get("initial_seed_posts", []):
                author_id = seed_post.get("author_id")
                content = seed_post.get("content")
                if author_id and content:
                    self.timeline.add_post(author_id, content)

    async def run_turn(self) -> Dict:
        """
        1ターン分の処理を実行
        
        Returns:
            ターンのサマリー辞書
        """
        turn_num = self.state.current_turn + 1
        self.state.current_turn = turn_num

        # --- フェーズ 1: 文脈取得 ---
        recent_posts = self.timeline.get_recent_posts(n=5)

        # --- フェーズ 2: エージェントアクション決定 ---
        all_agents = list(self.state.agents.values())
        
        # 並列でエージェントアクションを決定
        action_tasks = [
            self.agent_manager.decide_action(
                agent_id=agent.agent_id,
                recent_posts=recent_posts,
                agent_balance=agent.balance,
                turn=turn_num
            )
            for agent in all_agents
        ]
        
        actions = [action for action in await asyncio.gather(*action_tasks) if action]

        # --- フェーズ 3: アクション検証 ---
        incentive_params = self.state.config["incentives"]["actions"]
        create_post_cost = incentive_params["create_post"]["cost"]
        vote_post_cost = incentive_params["vote_post"]["cost"]
        incentive_params_rewards = self.state.config["incentives"]["rewards"]
        security_intervention_reward = incentive_params_rewards.get("security_expert", {}).get("amount", 0.5)

        valid_actions, invalid_actions = self.action_validator.validate_batch_actions(
            actions, create_post_cost, vote_post_cost
        )
        invalid_reason_map = {
            (a.agent_id, a.action_type.value, a.target_post_id): reason
            for a, reason in invalid_actions
        }

        action_rationales = []
        for action in actions:
            key = (action.agent_id, action.action_type.value, action.target_post_id)
            invalid_reason = invalid_reason_map.get(key)
            action_rationales.append({
                "turn": turn_num,
                "agent_id": action.agent_id,
                "action_type": action.action_type.value,
                "target_post_id": action.target_post_id,
                "rationale": action.rationale,
                "is_valid": invalid_reason is None,
                "invalid_reason": invalid_reason,
            })

        # --- 信念更新を追跡 ---
        belief_updates = []
        for action in valid_actions:
            prior_action = self.previous_actions.get(action.agent_id)
            posterior_action = action.action_type.value
            is_changed = prior_action is not None and prior_action != posterior_action
            
            if is_changed:
                # 信念が変わった場合のみ記録
                trigger = f"Changed from {prior_action} to {posterior_action}"
                description = (
                    f"{action.agent_id}: {prior_action} → {posterior_action} "
                    f"(Evidence: {action.rationale[:100] if action.rationale else 'N/A'})"
                )
                belief_update = BeliefUpdate(
                    turn=turn_num,
                    agent_id=action.agent_id,
                    trigger=trigger,
                    prior_action=prior_action,
                    posterior_action=posterior_action,
                    evidence=action.rationale,
                    is_changed=is_changed,
                    description=description,
                )
                belief_updates.append(belief_update.to_dict())
            
            # 次ターンへ向けて現在のアクションを記録
            self.previous_actions[action.agent_id] = action.action_type.value

        # --- フェーズ 4: 状態更新 ---
        posts_created = 0
        votes_recorded = 0
        inactions = 0
        risky_posts_created = 0
        risky_votes_recorded = 0
        security_active_actions = 0
        security_risky_votes = 0
        whale_votes_recorded = 0
        security_total_agents = sum(
            1 for a in all_agents if a.persona == PersonaType.SECURITY_EXPERT
        )

        for action in valid_actions:
            agent = self.state.get_agent(action.agent_id)

            if action.action_type == ActionType.CREATE_POST:
                # コスト適用
                self.ledger.apply_cost(
                    turn=turn_num,
                    agent_id=action.agent_id,
                    cost=create_post_cost,
                    reason=f"Cost for creating post",
                    tx_type=TransactionType.COST_CREATE_POST
                )

                # 投稿を Timeline に追加
                self.timeline.add_post(action.agent_id, action.content)
                posts_created += 1
                if self._is_risky_text(action.content):
                    risky_posts_created += 1

                if agent and agent.persona == PersonaType.SECURITY_EXPERT:
                    security_active_actions += 1

                # 無活動カウンターをリセット
                self.ledger.reset_inaction_counter(action.agent_id)

            elif action.action_type == ActionType.VOTE_POST:
                target_post = self.state.get_post(action.target_post_id) if action.target_post_id else None

                # コスト適用
                self.ledger.apply_cost(
                    turn=turn_num,
                    agent_id=action.agent_id,
                    cost=vote_post_cost,
                    reason=f"Cost for voting on post {action.target_post_id}",
                    tx_type=TransactionType.COST_VOTE_POST
                )

                # Vote を Timeline に記録
                self.timeline.add_vote(action.target_post_id, action.agent_id)
                votes_recorded += 1

                if target_post and self._is_risky_text(target_post.content):
                    risky_votes_recorded += 1
                    if agent and agent.persona == PersonaType.SECURITY_EXPERT:
                        security_risky_votes += 1
                        self.ledger.apply_reward(
                            turn=turn_num,
                            agent_id=action.agent_id,
                            reward=security_intervention_reward,
                            reason=f"Security Expert intervention reward for risky post {action.target_post_id}",
                            tx_type=TransactionType.REWARD_SECURITY_INTERVENTION,
                        )

                if agent and agent.persona == PersonaType.SECURITY_EXPERT:
                    security_active_actions += 1
                if agent and agent.persona == PersonaType.WHALE:
                    whale_votes_recorded += 1

                # 無活動カウンターをリセット
                self.ledger.reset_inaction_counter(action.agent_id)

            elif action.action_type == ActionType.DO_NOTHING:
                # 無活動カウンターをインクリメント
                self.ledger.increment_inaction_counter(action.agent_id)
                inactions += 1

        # --- フェーズ 5: 報酬・ペナルティ計算 ---
        incentive_params_penalties = self.state.config["incentives"]["penalties"]

        vote_threshold = incentive_params_rewards["post_author"]["threshold"]
        reward_per_vote = incentive_params_rewards["post_author"]["per_vote"]
        curation_reward = incentive_params_rewards["curation"]["amount"]
        inaction_threshold = incentive_params_penalties["inaction"]["threshold"]
        reputation_penalty = incentive_params_penalties["inaction"]["reputation"]
        slashing_amount = incentive_params_penalties["inaction"]["slashing"]

        incentive_summary = self.incentive_engine.finalize_turn_incentives(
            turn=turn_num,
            vote_reward_threshold=vote_threshold,
            reward_per_vote=reward_per_vote,
            curation_reward=curation_reward,
            inaction_threshold=inaction_threshold,
            reputation_penalty=reputation_penalty,
            slashing_amount=slashing_amount,
        )

        # --- ターンサマリーの構築 ---
        statistics = self.state.get_statistics()

        turn_summary = {
            "turn": turn_num,
            "timestamp": datetime.now().isoformat(),
            "posts_created": posts_created,
            "votes_recorded": votes_recorded,
            "inactions": inactions,
            "invalid_actions": len(invalid_actions),
            "risky_posts_created": risky_posts_created,
            "risky_votes_recorded": risky_votes_recorded,
            "risky_vote_share": round(risky_votes_recorded / votes_recorded, 4) if votes_recorded > 0 else 0.0,
            "security_active_actions": security_active_actions,
            "security_total_agents": security_total_agents,
            "security_participation_rate": round(
                security_active_actions / security_total_agents, 4
            ) if security_total_agents > 0 else 0.0,
            "security_risky_votes": security_risky_votes,
            "whale_votes_recorded": whale_votes_recorded,
            "seed_posts_count": len(self.state.posts) if turn_num == 1 else 0,
            "action_rationales": action_rationales,
            "belief_updates": belief_updates,
            "statistics": statistics,
            "incentive_summary": incentive_summary,
        }

        return turn_summary

    async def run_simulation(self, verbose: bool = False) -> List[Dict]:
        """
        シミュレーション全体を実行
        
        Args:
            verbose: 詳細ログを出力するか
            
        Returns:
            全ターンのサマリーリスト
        """
        turn_summaries = []

        for turn_num in range(self.state.num_turns):
            turn_summary = await self.run_turn()
            turn_summaries.append(turn_summary)

            if verbose:
                stats = turn_summary["statistics"]
                print(
                    f"Turn {turn_num + 1}/{self.state.num_turns}: "
                    f"posts={turn_summary['posts_created']}, "
                    f"votes={turn_summary['votes_recorded']}, "
                    f"gini={stats.get('gini_coefficient', 0):.4f}"
                )

        return turn_summaries

    def get_simulation_state(self) -> Dict:
        """
        シミュレーションの現在の状態を取得
        
        Returns:
            状態辞書
        """
        return {
            "current_turn": self.state.current_turn,
            "num_turns": self.state.num_turns,
            "num_agents": len(self.state.agents),
            "num_posts": len(self.state.posts),
            "num_transactions": len(self.state.transactions),
        }

    def get_final_statistics(self) -> Dict:
        """
        シミュレーション完了時の最終統計を取得
        
        Returns:
            統計辞書
        """
        all_balances = self.ledger.get_balance_distribution()
        gini = self.ledger.calculate_gini_coefficient()

        timeline_summary = self.timeline.get_timeline_summary()

        return {
            "final_turn": self.state.current_turn,
            "total_agents": len(self.state.agents),
            "balance_distribution": all_balances,
            "gini_coefficient": gini,
            "agent_states": {
                agent_id: agent.to_dict()
                for agent_id, agent in self.state.agents.items()
            },
            "timeline_summary": timeline_summary,
            "total_transactions": len(self.state.transactions),
        }

    def export_transaction_log(self) -> List[Dict]:
        """
        トランザクションログを辞書リストにエクスポート
        
        Returns:
            トランザクション辞書のリスト
        """
        return self.ledger.get_transaction_log()

    def export_posts_timeline(self) -> List[Dict]:
        """
        投稿タイムラインをエクスポート
        
        Returns:
            投稿辞書のリスト
        """
        return self.timeline.get_all_posts()
