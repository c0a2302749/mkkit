"""
複数シナリオの信念更新比較分析

RULE_RISK vs LLM_RISK の比較を行い、
意見形成プロセスの違いを可視化します。
"""

import json
import pandas as pd
import sys
from pathlib import Path
from collections import defaultdict
import matplotlib.pyplot as plt
import matplotlib
matplotlib.use('Agg')


def load_belief_updates(filepath: str) -> pd.DataFrame:
    """信念更新ログをDataFrameとして読み込む"""
    with open(filepath, 'r', encoding='utf-8') as f:
        data = json.load(f)
    return pd.DataFrame(data)


def compare_scenarios(rule_file: str, llm_file: str) -> dict:
    """
    RULE_RISK と LLM_RISK を比較分析
    """
    print("\n" + "="*80)
    print("🔄 シナリオ比較分析: RULE_RISK vs LLM_RISK")
    print("="*80)
    
    rule_df = load_belief_updates(rule_file)
    llm_df = load_belief_updates(llm_file)
    
    print(f"\n📊 データ量:")
    print(f"  - RULE_RISK: {len(rule_df)} 件の信念更新")
    print(f"  - LLM_RISK:  {len(llm_df)} 件の信念更新")
    
    # 1. 行動変更率の比較
    rule_change_rate = rule_df['is_changed'].sum() / len(rule_df) * 100
    llm_change_rate = llm_df['is_changed'].sum() / len(llm_df) * 100
    
    print(f"\n📈 行動変更率:")
    print(f"  - RULE_RISK: {rule_change_rate:.1f}%")
    print(f"  - LLM_RISK:  {llm_change_rate:.1f}%")
    print(f"  🎯 差分: {llm_change_rate - rule_change_rate:+.1f}%")
    
    # 2. アクションタイプの分布
    print(f"\n🎭 アクションタイプの分布:")
    print(f"\n  RULE_RISK:")
    for action in ['create_post', 'vote_post', 'do_nothing']:
        count = len(rule_df[rule_df['posterior_action'] == action])
        pct = count / len(rule_df) * 100
        print(f"    - {action}: {count} 件 ({pct:.1f}%)")
    
    print(f"\n  LLM_RISK:")
    for action in ['create_post', 'vote_post', 'do_nothing']:
        count = len(llm_df[llm_df['posterior_action'] == action])
        pct = count / len(llm_df) * 100
        print(f"    - {action}: {count} 件 ({pct:.1f}%)")
    
    # 3. エージェント別の活動量
    print(f"\n👥 エージェント別の信念更新数:")
    print(f"\n  RULE_RISK:")
    rule_by_agent = rule_df['agent_id'].value_counts()
    for agent, count in rule_by_agent.head(5).items():
        print(f"    - {agent}: {count} 件")
    
    print(f"\n  LLM_RISK:")
    llm_by_agent = llm_df['agent_id'].value_counts()
    for agent, count in llm_by_agent.head(5).items():
        print(f"    - {agent}: {count} 件")
    
    # 4. 情報コンテンツの分析
    print(f"\n📝 Evidence（判断根拠）の特徴:")
    
    # RULE: Mock に基づく理由
    rule_mock = rule_df['evidence'].fillna('').str.contains('Mock', case=False).sum()
    rule_context = rule_df['evidence'].fillna('').str.contains('post|proposal|risk', case=False).sum()
    
    print(f"\n  RULE_RISK:")
    print(f"    - Mock ベースの理由: {rule_mock}/{len(rule_df)} ({rule_mock/len(rule_df)*100:.1f}%)")
    print(f"    - コンテキスト依存の理由: {rule_context}/{len(rule_df)} ({rule_context/len(rule_df)*100:.1f}%)")
    
    # LLM: 詳細な根拠
    llm_mock = llm_df['evidence'].fillna('').str.contains('Mock', case=False).sum()
    llm_context = llm_df['evidence'].fillna('').str.contains('post|proposal|risk', case=False).sum()
    
    print(f"\n  LLM_RISK:")
    print(f"    - Mock ベースの理由: {llm_mock}/{len(llm_df)} ({llm_mock/len(llm_df)*100:.1f}%)")
    print(f"    - コンテキスト依存の理由: {llm_context}/{len(llm_df)} ({llm_context/len(llm_df)*100:.1f}%)")
    
    # 5. リスク認識の比較
    risk_keywords = ['risk', 'suspicious', 'backdoor', 'vulnerability']
    
    rule_risk = rule_df['evidence'].fillna('').str.lower().str.contains('|'.join(risk_keywords)).sum()
    llm_risk = llm_df['evidence'].fillna('').str.lower().str.contains('|'.join(risk_keywords)).sum()
    
    print(f"\n🔒 リスク認識の言及:")
    print(f"  - RULE_RISK: {rule_risk}/{len(rule_df)} ({rule_risk/len(rule_df)*100:.1f}%)")
    print(f"  - LLM_RISK:  {llm_risk}/{len(llm_df)} ({llm_risk/len(llm_df)*100:.1f}%)")
    print(f"  🎯 差分: {llm_risk/len(llm_df)*100 - rule_risk/len(rule_df)*100:+.1f}%")
    
    # 6. do_nothing 離脱率
    rule_do_nothing = rule_df[rule_df['prior_action'] == 'do_nothing']
    rule_do_nothing_exit = rule_do_nothing[rule_do_nothing['is_changed']]
    rule_exit_rate = len(rule_do_nothing_exit) / len(rule_do_nothing) * 100 if len(rule_do_nothing) > 0 else 0
    
    llm_do_nothing = llm_df[llm_df['prior_action'] == 'do_nothing']
    llm_do_nothing_exit = llm_do_nothing[llm_do_nothing['is_changed']]
    llm_exit_rate = len(llm_do_nothing_exit) / len(llm_do_nothing) * 100 if len(llm_do_nothing) > 0 else 0
    
    print(f"\n💤 do_nothing からの離脱率:")
    print(f"  - RULE_RISK: {rule_exit_rate:.1f}% ({len(rule_do_nothing_exit)}/{len(rule_do_nothing)} 件)")
    print(f"  - LLM_RISK:  {llm_exit_rate:.1f}% ({len(llm_do_nothing_exit)}/{len(llm_do_nothing)} 件)")
    print(f"  🎯 差分: {llm_exit_rate - rule_exit_rate:+.1f}%")
    
    # 可視化
    create_comparison_visualizations(rule_df, llm_df)
    
    return {
        'rule_metrics': {
            'action_change_rate': rule_change_rate,
            'risk_mention_rate': rule_risk/len(rule_df)*100,
            'do_nothing_exit_rate': rule_exit_rate,
        },
        'llm_metrics': {
            'action_change_rate': llm_change_rate,
            'risk_mention_rate': llm_risk/len(llm_df)*100,
            'do_nothing_exit_rate': llm_exit_rate,
        }
    }


def create_comparison_visualizations(rule_df: pd.DataFrame, llm_df: pd.DataFrame):
    """比較チャートを作成"""
    
    output_dir = Path("logs/051116")
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # チャート1: アクション遷移の比較
    fig, axes = plt.subplots(1, 2, figsize=(14, 6))
    fig.suptitle('シナリオ比較: アクション遷移の比較', fontsize=14, fontweight='bold')
    
    # RULE のアクション分布
    rule_actions = rule_df['posterior_action'].value_counts()
    axes[0].pie(rule_actions.values, labels=rule_actions.index, autopct='%1.1f%%', startangle=90)
    axes[0].set_title('RULE_RISK のアクション分布')
    
    # LLM のアクション分布
    llm_actions = llm_df['posterior_action'].value_counts()
    axes[1].pie(llm_actions.values, labels=llm_actions.index, autopct='%1.1f%%', startangle=90)
    axes[1].set_title('LLM_RISK のアクション分布')
    
    plt.tight_layout()
    plt.savefig(output_dir / 'comparison_action_distribution.png', dpi=100, bbox_inches='tight')
    print(f"\n✓ グラフ保存: comparison_action_distribution.png")
    plt.close()
    
    # チャート2: 時系列での信念更新
    fig, axes = plt.subplots(1, 2, figsize=(14, 5))
    fig.suptitle('シナリオ比較: 時系列での信念更新', fontsize=14, fontweight='bold')
    
    rule_by_turn = rule_df['turn'].value_counts().sort_index()
    llm_by_turn = llm_df['turn'].value_counts().sort_index()
    
    axes[0].bar(rule_by_turn.index, rule_by_turn.values, color='skyblue', alpha=0.7)
    axes[0].set_xlabel('Turn')
    axes[0].set_ylabel('信念更新数')
    axes[0].set_title('RULE_RISK - ターン別信念更新数')
    axes[0].grid(axis='y', alpha=0.3)
    
    axes[1].bar(llm_by_turn.index, llm_by_turn.values, color='coral', alpha=0.7)
    axes[1].set_xlabel('Turn')
    axes[1].set_ylabel('信念更新数')
    axes[1].set_title('LLM_RISK - ターン別信念更新数')
    axes[1].grid(axis='y', alpha=0.3)
    
    plt.tight_layout()
    plt.savefig(output_dir / 'comparison_timeline.png', dpi=100, bbox_inches='tight')
    print(f"✓ グラフ保存: comparison_timeline.png")
    plt.close()
    
    # チャート3: メトリクス比較
    fig, ax = plt.subplots(figsize=(10, 6))
    
    metrics = ['行動変更率(%)', 'リスク言及率(%)', 'do_nothing離脱率(%)']
    rule_vals = [
        rule_df['is_changed'].sum() / len(rule_df) * 100,
        rule_df['evidence'].fillna('').str.lower().str.contains('risk|suspicious').sum() / len(rule_df) * 100,
        len(rule_df[(rule_df['prior_action'] == 'do_nothing') & (rule_df['is_changed'])]) / len(rule_df[rule_df['prior_action'] == 'do_nothing']) * 100 if len(rule_df[rule_df['prior_action'] == 'do_nothing']) > 0 else 0,
    ]
    llm_vals = [
        llm_df['is_changed'].sum() / len(llm_df) * 100,
        llm_df['evidence'].fillna('').str.lower().str.contains('risk|suspicious').sum() / len(llm_df) * 100,
        len(llm_df[(llm_df['prior_action'] == 'do_nothing') & (llm_df['is_changed'])]) / len(llm_df[llm_df['prior_action'] == 'do_nothing']) * 100 if len(llm_df[llm_df['prior_action'] == 'do_nothing']) > 0 else 0,
    ]
    
    x = range(len(metrics))
    width = 0.35
    
    ax.bar([i - width/2 for i in x], rule_vals, width, label='RULE_RISK', color='skyblue', alpha=0.7)
    ax.bar([i + width/2 for i in x], llm_vals, width, label='LLM_RISK', color='coral', alpha=0.7)
    
    ax.set_ylabel('パーセンテージ (%)')
    ax.set_title('シナリオ比較: 主要メトリクス')
    ax.set_xticks(x)
    ax.set_xticklabels(metrics)
    ax.legend()
    ax.grid(axis='y', alpha=0.3)
    
    plt.tight_layout()
    plt.savefig(output_dir / 'comparison_metrics.png', dpi=100, bbox_inches='tight')
    print(f"✓ グラフ保存: comparison_metrics.png")
    plt.close()


def main():
    """メイン実行"""
    
    logs_dir = Path("logs/051116")
    
    if not logs_dir.exists():
        print("❌ ログディレクトリが見つかりません")
        sys.exit(1)
    
    rule_file = logs_dir / "belief_updates_RULE_RISK.json"
    llm_file = logs_dir / "belief_updates_LLM_RISK.json"
    
    if not rule_file.exists() or not llm_file.exists():
        print("❌ 必要なファイルが見つかりません")
        print(f"   RULE_RISK: {rule_file.exists()}")
        print(f"   LLM_RISK: {llm_file.exists()}")
        sys.exit(1)
    
    # 比較分析実行
    comparison = compare_scenarios(str(rule_file), str(llm_file))
    
    # 結果を JSON に保存
    output_file = logs_dir / "belief_scenario_comparison.json"
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(comparison, f, indent=2, ensure_ascii=False)
    
    print(f"\n✓ 比較結果を保存: {output_file}")
    print("\n✅ 比較分析完了\n")


if __name__ == "__main__":
    main()
