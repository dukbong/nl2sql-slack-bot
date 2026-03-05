#!/usr/bin/env python3
"""
Query Log Analysis - Week 0.3

Analyze production logs to:
1. Understand real-world success/failure patterns
2. Correlate RAG scores with user reactions
3. Identify common failure modes
4. Validate baseline findings
"""

import os
import sys
import json
import re
from datetime import datetime
from collections import defaultdict, Counter
from typing import List, Dict, Optional

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)


def load_jsonl(filepath: str) -> List[Dict]:
    """Load JSONL file"""
    entries = []
    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError as e:
                    print(f"Warning: Failed to parse line: {e}")
    return entries


def extract_sql_from_response(response: str) -> Optional[str]:
    """Extract SQL from response"""
    # Look for SQL in code blocks
    match = re.search(r'```sql\n(.*?)\n```', response, re.DOTALL)
    if match:
        return match.group(1).strip()

    # Look for SELECT statements
    match = re.search(r'(SELECT.*?;)', response, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()

    return None


def classify_query_type(question: str) -> str:
    """Classify query type based on keywords"""
    question_lower = question.lower()

    if any(word in question_lower for word in ['매출', '결제', '금액', '총']):
        return '매출'
    elif any(word in question_lower for word in ['상품', 'idx', 'good']):
        return '상품'
    elif any(word in question_lower for word in ['주문', '예약', 'order']):
        return '주문'
    elif any(word in question_lower for word in ['회원', 'member', '가입']):
        return '회원'
    elif any(word in question_lower for word in ['티켓', 'ticket']):
        return '티켓'
    elif any(word in question_lower for word in ['쿠폰', 'coupon']):
        return '쿠폰'
    elif any(word in question_lower for word in ['셀러', 'seller', '판매자']):
        return '셀러'
    elif any(word in question_lower for word in ['리뷰', 'review', '평점']):
        return '리뷰'
    else:
        return '기타'


def analyze_query_logs(log_path: str, recent_n: int = 100) -> Dict:
    """Analyze query logs"""
    print("=" * 80)
    print("Query Log Analysis - Week 0.3")
    print("=" * 80)
    print()

    entries = load_jsonl(log_path)
    print(f"Total log entries: {len(entries)}")

    # Filter recent entries
    recent_entries = entries[-recent_n:] if len(entries) > recent_n else entries
    print(f"Analyzing recent: {len(recent_entries)} entries")
    print()

    # Analysis containers
    stats = {
        'total': len(recent_entries),
        'with_rag_score': 0,
        'with_sql': 0,
        'avg_elapsed_time': 0,
        'rag_scores': [],
        'by_type': defaultdict(int),
        'by_response_type': defaultdict(int),
        'common_patterns': Counter(),
        'long_queries': [],
        'short_queries': [],
    }

    for entry in recent_entries:
        question = entry.get('question', '')
        response = entry.get('response', '')
        elapsed = entry.get('elapsed_time', 0)

        # RAG metrics
        if 'rag_top_score' in entry and entry['rag_top_score'] is not None:
            stats['with_rag_score'] += 1
            stats['rag_scores'].append(entry['rag_top_score'])

        # SQL extraction
        sql = extract_sql_from_response(response)
        if sql:
            stats['with_sql'] += 1

        # Response type
        response_type = entry.get('response_type', 'unknown')
        stats['by_response_type'][response_type] += 1

        # Query type
        query_type = classify_query_type(question)
        stats['by_type'][query_type] += 1

        # Elapsed time
        stats['avg_elapsed_time'] += elapsed

        # Query length
        if len(question) > 100:
            stats['long_queries'].append((question[:100] + '...', elapsed))
        elif len(question) < 20:
            stats['short_queries'].append((question, elapsed))

        # Common patterns (first 3 words)
        words = question.split()[:3]
        if words:
            stats['common_patterns'][' '.join(words)] += 1

    # Calculate averages
    if stats['total'] > 0:
        stats['avg_elapsed_time'] /= stats['total']

    if stats['rag_scores']:
        stats['avg_rag_score'] = sum(stats['rag_scores']) / len(stats['rag_scores'])
        stats['min_rag_score'] = min(stats['rag_scores'])
        stats['max_rag_score'] = max(stats['rag_scores'])
    else:
        stats['avg_rag_score'] = 0
        stats['min_rag_score'] = 0
        stats['max_rag_score'] = 0

    return stats


def analyze_feedback_logs(log_path: str) -> Dict:
    """Analyze feedback logs"""
    if not os.path.exists(log_path):
        return {'error': 'Feedback log not found'}

    entries = load_jsonl(log_path)

    stats = {
        'total': len(entries),
        'by_reaction': defaultdict(int),
        'positive_reactions': 0,
        'negative_reactions': 0,
    }

    positive_emojis = ['thumbsup', 'white_check_mark', 'heavy_check_mark', '+1']
    negative_emojis = ['x', 'thumbsdown', 'warning', 'no_entry', 'exclamation']

    for entry in entries:
        reactions = entry.get('reactions', [])
        for reaction in reactions:
            name = reaction.get('name', '')
            stats['by_reaction'][name] += 1

            if name in positive_emojis:
                stats['positive_reactions'] += 1
            elif name in negative_emojis:
                stats['negative_reactions'] += 1

    return stats


def print_analysis_report(query_stats: Dict, feedback_stats: Dict):
    """Print analysis report"""
    print("=" * 80)
    print("ANALYSIS RESULTS")
    print("=" * 80)
    print()

    # Overall stats
    print("=== Overall Statistics ===")
    print(f"Total queries analyzed: {query_stats['total']}")
    print(f"Queries with SQL response: {query_stats['with_sql']} ({query_stats['with_sql']/query_stats['total']*100:.1f}%)")
    print(f"Queries with RAG score: {query_stats['with_rag_score']} ({query_stats['with_rag_score']/query_stats['total']*100:.1f}%)")
    print(f"Average response time: {query_stats['avg_elapsed_time']:.2f}s")
    print()

    # RAG scores
    if query_stats['with_rag_score'] > 0:
        print("=== RAG Search Quality ===")
        print(f"Average RAG score: {query_stats['avg_rag_score']:.3f}")
        print(f"Min RAG score: {query_stats['min_rag_score']:.3f}")
        print(f"Max RAG score: {query_stats['max_rag_score']:.3f}")
        print()

        # Score distribution
        score_ranges = {
            '0.9-1.0': 0,
            '0.8-0.9': 0,
            '0.7-0.8': 0,
            '0.6-0.7': 0,
            '<0.6': 0
        }
        for score in query_stats['rag_scores']:
            if score >= 0.9:
                score_ranges['0.9-1.0'] += 1
            elif score >= 0.8:
                score_ranges['0.8-0.9'] += 1
            elif score >= 0.7:
                score_ranges['0.7-0.8'] += 1
            elif score >= 0.6:
                score_ranges['0.6-0.7'] += 1
            else:
                score_ranges['<0.6'] += 1

        print("RAG Score Distribution:")
        for range_name, count in score_ranges.items():
            pct = count / len(query_stats['rag_scores']) * 100
            print(f"  {range_name}: {count} ({pct:.1f}%)")
        print()

    # Response types
    print("=== Response Types ===")
    for resp_type, count in sorted(query_stats['by_response_type'].items()):
        pct = count / query_stats['total'] * 100
        print(f"  {resp_type}: {count} ({pct:.1f}%)")
    print()

    # Query types
    print("=== Query Types ===")
    for qtype, count in sorted(query_stats['by_type'].items(), key=lambda x: -x[1]):
        pct = count / query_stats['total'] * 100
        print(f"  {qtype}: {count} ({pct:.1f}%)")
    print()

    # Common patterns
    print("=== Top 10 Common Query Patterns ===")
    for pattern, count in query_stats['common_patterns'].most_common(10):
        print(f"  '{pattern}...': {count} times")
    print()

    # Feedback analysis
    if 'error' not in feedback_stats and feedback_stats['total'] > 0:
        print("=== Feedback Analysis ===")
        print(f"Total feedback entries: {feedback_stats['total']}")
        print(f"Positive reactions: {feedback_stats['positive_reactions']}")
        print(f"Negative reactions: {feedback_stats['negative_reactions']}")
        print()

        if feedback_stats['by_reaction']:
            print("Top reactions:")
            for reaction, count in sorted(feedback_stats['by_reaction'].items(), key=lambda x: -x[1])[:5]:
                print(f"  :{reaction}: {count}")
        print()

    # Performance insights
    print("=== Performance Insights ===")
    if query_stats['long_queries']:
        avg_long = sum(t for _, t in query_stats['long_queries']) / len(query_stats['long_queries'])
        print(f"Long queries (>100 chars): {len(query_stats['long_queries'])}")
        print(f"  Avg response time: {avg_long:.2f}s")

    if query_stats['short_queries']:
        avg_short = sum(t for _, t in query_stats['short_queries']) / len(query_stats['short_queries'])
        print(f"Short queries (<20 chars): {len(query_stats['short_queries'])}")
        print(f"  Avg response time: {avg_short:.2f}s")
    print()

    # Key findings
    print("=" * 80)
    print("KEY FINDINGS")
    print("=" * 80)
    print()

    # Compare with baseline
    if query_stats['avg_rag_score'] > 0:
        if query_stats['avg_rag_score'] >= 0.8:
            print("✓ RAG scores in production are GOOD (avg >= 0.8)")
            print("  → Production queries match existing examples well")
        elif query_stats['avg_rag_score'] >= 0.6:
            print("⚠️  RAG scores are MODERATE (avg 0.6-0.8)")
            print("  → Some queries match, but quality can improve")
        else:
            print("❌ RAG scores are LOW (avg < 0.6)")
            print("  → Poor match between production and training data")
    else:
        print("⚠️  No RAG score data in logs")
        print("  → Cannot assess production RAG quality")

    print()

    # Mismatch with baseline
    print("Comparison with Week 0 Baseline:")
    print(f"  Baseline golden set: 0% Top-5 hit rate")
    if query_stats['avg_rag_score'] >= 0.7:
        print(f"  Production logs: {query_stats['avg_rag_score']:.1%} avg RAG score")
        print()
        print("  → MISMATCH DETECTED!")
        print("     Production queries seem to work better than golden set")
        print("     Possible reasons:")
        print("     1. Production queries are simpler/more common")
        print("     2. Golden set tests harder edge cases")
        print("     3. Users adapted to system limitations")
    else:
        print(f"  Production logs: {query_stats['avg_rag_score']:.1%} avg RAG score")
        print()
        print("  → CONSISTENT with baseline")
        print("     Both show poor RAG quality")

    print()


def main():
    query_log_path = os.path.join(PROJECT_ROOT, 'logs/query_log.jsonl')
    feedback_log_path = os.path.join(PROJECT_ROOT, 'logs/feedback_log.jsonl')

    # Analyze query logs
    query_stats = analyze_query_logs(query_log_path, recent_n=100)

    # Analyze feedback logs
    feedback_stats = analyze_feedback_logs(feedback_log_path)

    # Print report
    print_analysis_report(query_stats, feedback_stats)

    # Save report
    report = {
        'timestamp': datetime.now().isoformat(),
        'query_stats': {
            k: v for k, v in query_stats.items()
            if k not in ['long_queries', 'short_queries', 'common_patterns', 'rag_scores']
        },
        'query_stats_details': {
            'top_patterns': dict(query_stats['common_patterns'].most_common(20)),
            'rag_score_count': len(query_stats['rag_scores']),
        },
        'feedback_stats': feedback_stats,
    }

    output_path = os.path.join(PROJECT_ROOT, 'evaluation/week0_log_analysis.json')
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"Report saved: {output_path}")
    print()


if __name__ == '__main__':
    main()
