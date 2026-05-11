"""
信念更新ログ分析スクリプト

以下の3つの分析を実行：
1. リスク認識の伝播を追跡
2. 情報源（セキュリティ警告）の効果測定
3. DAO投票の因果推論
"""

import json
import pandas as pd
import sys
from pathlib import Path
from collections import defaultdict
from datetime import datetime


def load_belief_updates(filepath: str) -> pd.DataFrame:
    """信念更新ログをDataFrameとして読み込む"""
    with open(filepath, 'r', encoding='utf-8') as f:
        data = json.load(f)
    return pd.DataFrame(data)


def analyze_risk_propagation(df: pd.DataFrame) -> dict:
    """
    リスク認識の伝播を追跡
    
    Returns:
        {
            'total_risk_updates': int,
            'agents_affected': list,
            'temporal_spread': dict,  # turn: count
            'risk_keywords_distribution': dict,
        }
    """
    print("\n" + "="*70)
    print("📊 分析1: リスク認識の伝播")
    print("="*70)
    
    # リスク関連の信念更新を抽出
    risk_keywords = ['risk', 'suspicious', 'backdoor', 'vulnerability', 'phishing', 'drain', 'exploit', 'hack']
    risk_mask = df['evidence'].fillna('').str.lower().str.contains('|'.join(risk_keywords))
    risk_updates = df[risk_mask]
    
    print(f"\n🔍 リスク認識を持つ信念更新: {len(risk_updates)} 件")
    print(f"📋 総信念更新数: {len(df)} 件")
    print(f"📈 リスク関連の割合: {len(risk_updates)/len(df)*100:.1f}%")
    
    # エージェント別集計
    agents_affected = risk_updates['agent_id'].unique().tolist()
    print(f"\n👥 リスク認識に影響されたエージェント ({len(agents_affected)}名):")
    for agent in sorted(agents_affected):
        count = len(risk_updates[risk_updates['agent_id'] == agent])
        print(f"   - {agent}: {count} 回の更新")
    
    # ターン別時系列
    temporal_spread = risk_updates['turn'].value_counts().sort_index().to_dict()
    print(f"\n⏱️  ターン別の伝播:")
    for turn in sorted(temporal_spread.keys()):
        print(f"   Turn {turn}: {temporal_spread[turn]} 件")
    
    # リスクキーワード分析
    print(f"\n🔑 検出されたリスクキーワード:")
    keyword_count = defaultdict(int)
    for evidence in risk_updates['evidence'].fillna(''):
        evidence_lower = evidence.lower()
        for kw in risk_keywords:
            if kw in evidence_lower:
                keyword_count[kw] += 1
    
    for kw in sorted(keyword_count.items(), key=lambda x: x[1], reverse=True):
        print(f"   '{kw[0]}': {kw[1]} 回")
    
    return {
        'total_risk_updates': len(risk_updates),
        'agents_affected': agents_affected,
        'temporal_spread': temporal_spread,
        'keyword_distribution': dict(keyword_count),
    }


def analyze_security_warning_effect(df: pd.DataFrame) -> dict:
    """
    セキュリティ警告の効果を測定
    
    Returns:
        {
            'sec_warning_triggered_updates': int,
            'agents_influenced': list,
            'action_transitions': dict,
            'influence_rate': float,
        }
    """
    print("\n" + "="*70)
    print("🔐 分析2: セキュリティ警告の効果")
    print("="*70)
    
    # SEC_WARNING に関連する信念更新
    sec_mask = df['evidence'].fillna('').str.contains('SEC_WARNING', case=False)
    sec_updates = df[sec_mask]
    
    print(f"\n⚠️  SEC_WARNING に基づく信念更新: {len(sec_updates)} 件")
    print(f"📊 総信念更新数: {len(df)} 件")
    print(f"💯 影響率: {len(sec_updates)/len(df)*100:.1f}%")
    
    # 影響を受けたエージェント
    agents_influenced = sec_updates['agent_id'].unique().tolist()
    print(f"\n👤 SEC_WARNING に影響されたエージェント ({len(agents_influenced)}名):")
    for agent in sorted(agents_influenced):
        updates = sec_updates[sec_updates['agent_id'] == agent]
        for idx, row in updates.iterrows():
            print(f"   - {agent} (Turn {row['turn']}): {row['prior_action']} → {row['posterior_action']}")
    
    # アクション遷移パターン
    action_transitions = defaultdict(list)
    for idx, row in sec_updates.iterrows():
        transition = f"{row['prior_action']} → {row['posterior_action']}"
        action_transitions[transition].append(row['agent_id'])
    
    print(f"\n🔄 アクション遷移パターン:")
    for transition in sorted(action_transitions.keys()):
        count = len(action_transitions[transition])
        agents = ', '.join(sorted(set(action_transitions[transition])))
        print(f"   {transition}: {count}件 ({agents})")
    
    # 効果の詳細表示
    print(f"\n📝 SEC_WARNING による意見変更の詳細:")
    for idx, row in sec_updates.iterrows():
        evidence_summary = (row['evidence'][:60] + '...') if row['evidence'] and len(row['evidence']) > 60 else row['evidence']
        print(f"   Turn {row['turn']}: {row['agent_id']} が '{row['prior_action']}' から '{row['posterior_action']}' に変更")
        print(f"      理由: {evidence_summary}")
    
    return {
        'sec_warning_triggered_updates': len(sec_updates),
        'agents_influenced': agents_influenced,
        'action_transitions': dict(action_transitions),
        'influence_rate': round(len(sec_updates) / len(df) * 100, 2),
    }


def analyze_voting_causality(df: pd.DataFrame) -> dict:
    """
    DAO投票の因果推論
    
    特定のトリガーメッセージがどのアクションを促すか分析
    
    Returns:
        {
            'voting_related_updates': int,
            'trigger_to_action_map': dict,
            'most_influential_triggers': list,
        }
    """
    print("\n" + "="*70)
    print("🗳️  分析3: DAO投票の因果推論")
    print("="*70)
    
    # vote_post に関連する信念更新
    vote_mask = (df['posterior_action'] == 'vote_post') | (df['prior_action'] == 'vote_post')
    voting_updates = df[vote_mask]
    
    print(f"\n🗳️  投票に関連する信念更新: {len(voting_updates)} 件")
    print(f"📊 総信念更新数: {len(df)} 件")
    print(f"💯 投票関連の割合: {len(voting_updates)/len(df)*100:.1f}%")
    
    # trigger ごとのアクション遷移
    trigger_to_action = defaultdict(lambda: defaultdict(int))
    for idx, row in voting_updates.iterrows():
        trigger_simplified = row['trigger'][:50]  # 最初の50文字
        from_action = row['prior_action'] or 'START'
        to_action = row['posterior_action']
        key = f"{from_action} → {to_action}"
        trigger_to_action[trigger_simplified][key] += 1
    
    print(f"\n🔍 トリガーとアクション遷移の関係:")
    for trigger in sorted(trigger_to_action.keys()):
        print(f"\n   📌 Trigger: '{trigger}'")
        for action_pair in sorted(trigger_to_action[trigger].items(), key=lambda x: x[1], reverse=True):
            print(f"      - {action_pair[0]}: {action_pair[1]}件")
    
    # vote_post への遷移を促すトリガー
    vote_post_triggers = defaultdict(int)
    for idx, row in df[df['posterior_action'] == 'vote_post'].iterrows():
        # evidence から主要な単語を抽出
        if row['evidence']:
            # 最初の30文字をトリガーの特徴として使用
            trigger_feature = row['trigger'][:40]
            vote_post_triggers[trigger_feature] += 1
    
    print(f"\n⭐ vote_post を促す主要なトリガー Top 5:")
    sorted_triggers = sorted(vote_post_triggers.items(), key=lambda x: x[1], reverse=True)[:5]
    for trigger, count in sorted_triggers:
        print(f"   - '{trigger}': {count}件")
    
    # do_nothing からの離脱パターン
    do_nothing_exits = df[(df['prior_action'] == 'do_nothing') & (df['is_changed'])]
    print(f"\n💤 do_nothing から離脱した更新:")
    print(f"   Total: {len(do_nothing_exits)} 件")
    exit_destinations = do_nothing_exits['posterior_action'].value_counts().to_dict()
    for action, count in sorted(exit_destinations.items(), key=lambda x: x[1], reverse=True):
        print(f"   - do_nothing → {action}: {count}件")
    
    return {
        'voting_related_updates': len(voting_updates),
        'trigger_to_action_map': dict(trigger_to_action),
        'do_nothing_exit_rate': round(len(do_nothing_exits) / len(df[df['prior_action'] == 'do_nothing']) * 100, 2) if len(df[df['prior_action'] == 'do_nothing']) > 0 else 0,
    }


def generate_causal_narrative(df: pd.DataFrame, scenario_name: str = "LLM_RISK") -> str:
    """
    信念更新の因果ストーリーを生成
    """
    print("\n" + "="*70)
    print(f"📖 因果ストーリー: {scenario_name}")
    print("="*70)
    
    narrative = f"\n### {scenario_name} シナリオにおける意見形成プロセス\n"
    
    # ターン別に信念更新をグループ化
    by_turn = df.groupby('turn')
    
    for turn, group in sorted(by_turn):
        narrative += f"\n**Turn {turn}:**\n"
        
        for idx, row in group.iterrows():
            narrative += f"- {row['agent_id']}: {row['prior_action'] or 'INIT'} → {row['posterior_action']}\n"
            
            # evidence の要約
            if row['evidence']:
                evidence_short = (row['evidence'][:80] + '...') if len(row['evidence']) > 80 else row['evidence']
                narrative += f"  理由: *{evidence_short}*\n"
        
        narrative += "\n"
    
    return narrative


def main():
    """メイン分析実行"""
    
    # ファイルパスの取得
    if len(sys.argv) > 1:
        belief_file = sys.argv[1]
    else:
        # デフォルト: 最新の logs ディレクトリを検索
        logs_dir = Path("logs")
        if not logs_dir.exists():
            print("❌ logs ディレクトリが見つかりません")
            sys.exit(1)
        
        # 最新の run_id を取得
        run_dirs = sorted(logs_dir.glob("*"), reverse=True)
        if not run_dirs:
            print("❌ ログが見つかりません")
            sys.exit(1)
        
        latest_run = run_dirs[0]
        belief_file = latest_run / "belief_updates_LLM_RISK.json"
        
        if not belief_file.exists():
            # LLM ファイルがなければ RULE_RISK を試す
            belief_file = latest_run / "belief_updates_RULE_RISK.json"
        
        if not belief_file.exists():
            print(f"❌ belief_updates ファイルが見つかりません: {latest_run}")
            sys.exit(1)
    
    belief_file = Path(belief_file)
    
    print(f"\n📂 分析ファイル: {belief_file}")
    
    if not belief_file.exists():
        print(f"❌ ファイルが見つかりません: {belief_file}")
        sys.exit(1)
    
    # データ読み込み
    try:
        df = load_belief_updates(str(belief_file))
        print(f"✓ {len(df)} 件の信念更新を読み込みました")
    except Exception as e:
        print(f"❌ ファイル読み込みエラー: {e}")
        sys.exit(1)
    
    # 3つの分析実行
    risk_analysis = analyze_risk_propagation(df)
    sec_analysis = analyze_security_warning_effect(df)
    voting_analysis = analyze_voting_causality(df)
    
    # 因果ストーリー生成
    scenario_name = belief_file.stem.replace("belief_updates_", "")
    narrative = generate_causal_narrative(df, scenario_name)
    print(narrative)
    
    # サマリー
    print("\n" + "="*70)
    print("📊 分析サマリー")
    print("="*70)
    
    print(f"\n📈 全体統計:")
    print(f"  - 総信念更新数: {len(df)}")
    print(f"  - 実際に行動が変わった: {df['is_changed'].sum()} 件")
    print(f"  - 行動変更率: {df['is_changed'].sum()/len(df)*100:.1f}%")
    
    print(f"\n🔒 セキュリティ関連:")
    print(f"  - リスク認識の更新: {risk_analysis['total_risk_updates']} 件")
    print(f"  - SEC_WARNING の影響: {sec_analysis['sec_warning_triggered_updates']} 件")
    print(f"  - 影響率: {sec_analysis['influence_rate']}%")
    
    print(f"\n🗳️  投票関連:")
    print(f"  - 投票に関連した更新: {voting_analysis['voting_related_updates']} 件")
    print(f"  - do_nothing 離脱率: {voting_analysis['do_nothing_exit_rate']}%")
    
    # JSON 出力
    output_file = belief_file.parent / f"belief_analysis_{scenario_name}.json"
    analysis_result = {
        "analysis_date": datetime.now().isoformat(),
        "scenario": scenario_name,
        "source_file": str(belief_file),
        "total_records": len(df),
        "action_change_rate": round(df['is_changed'].sum() / len(df) * 100, 2),
        "risk_propagation": risk_analysis,
        "security_warning_effect": sec_analysis,
        "voting_causality": voting_analysis,
    }
    
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(analysis_result, f, indent=2, ensure_ascii=False)
    
    print(f"\n✓ 分析結果を保存: {output_file}")
    print("\n✅ 分析完了\n")


if __name__ == "__main__":
    main()
