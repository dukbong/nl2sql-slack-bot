#!/usr/bin/env python3
"""
Quick Baseline Measurement - Focus on RAG search quality only
Faster version for immediate insights
"""

import os
import sys
import yaml
import json
from collections import defaultdict

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)


def normalize_sql(sql: str) -> str:
    """Simple SQL normalization for comparison"""
    import re
    sql = sql.lower()
    sql = re.sub(r'\s+', ' ', sql)
    sql = re.sub(r'--.*$', '', sql, flags=re.MULTILINE)
    return sql.strip()


def check_match(rag_query: str, expected_sql: str) -> bool:
    """Check if RAG result matches expected SQL"""
    norm_rag = normalize_sql(rag_query)
    norm_expected = normalize_sql(expected_sql)

    # Exact match
    if norm_rag == norm_expected:
        return True

    # High similarity (Jaccard)
    words_rag = set(norm_rag.split())
    words_expected = set(norm_expected.split())

    if not words_rag or not words_expected:
        return False

    intersection = words_rag & words_expected
    union = words_rag | words_expected

    similarity = len(intersection) / len(union)
    return similarity >= 0.85


def main():
    print("=" * 80)
    print("Quick Baseline Measurement - RAG Search Quality")
    print("=" * 80)
    print()

    # Load golden set
    golden_path = os.path.join(PROJECT_ROOT, 'evaluation/golden_set.yaml')
    with open(golden_path, 'r', encoding='utf-8') as f:
        golden_data = yaml.safe_load(f)

    print(f"Loaded {len(golden_data)} test cases")
    print()

    # Load RAG search function
    try:
        from rag.reranker import search_hybrid_with_rerank
        # Disable auto_category to avoid filtering out correct results
        search_fn = lambda q, k: search_hybrid_with_rerank(q, top_k=k, min_score=0.0, auto_category=False)
        print("Search: Hybrid + Rerank (no category filter)")
    except ImportError:
        print("Error: Cannot import RAG module")
        return

    print()
    print("Evaluating...")
    print()

    results = {
        'total': 0,
        'top1_match': 0,
        'top5_match': 0,
        'rag_failures': 0,
        'by_failure_type': defaultdict(lambda: {'total': 0, 'top5_match': 0})
    }

    for i, item in enumerate(golden_data, 1):
        if not isinstance(item, dict):
            continue

        question = item.get('question', '').strip()
        expected_sql = item.get('expected_sql', '').strip()
        failure_type = item.get('failure_type', '일반')

        if not question or not expected_sql:
            continue

        results['total'] += 1
        results['by_failure_type'][failure_type]['total'] += 1

        # RAG search
        try:
            rag_results = search_fn(question, 5)
        except Exception as e:
            print(f"[{i}] ERROR: {str(e)[:50]}")
            results['rag_failures'] += 1
            continue

        # Check matches
        top1_found = False
        top5_found = False

        for rank, result in enumerate(rag_results, 1):
            result_sql = result.get('query', '')
            if check_match(result_sql, expected_sql):
                if rank == 1:
                    top1_found = True
                top5_found = True
                break

        if top1_found:
            results['top1_match'] += 1
        if top5_found:
            results['top5_match'] += 1
            results['by_failure_type'][failure_type]['top5_match'] += 1
        else:
            results['rag_failures'] += 1

        status = "✓" if top5_found else "✗"
        if i % 10 == 0:
            print(f"[{i}/{len(golden_data)}] {status} {failure_type}: {question[:40]}...")

    # Calculate rates
    total = results['total']
    top1_rate = results['top1_match'] / total * 100 if total > 0 else 0
    top5_rate = results['top5_match'] / total * 100 if total > 0 else 0
    rag_failure_rate = results['rag_failures'] / total * 100 if total > 0 else 0

    # Print summary
    print()
    print("=" * 80)
    print("BASELINE RESULTS")
    print("=" * 80)
    print(f"Total Tests: {total}")
    print()
    print(f"Top-1 Hit Rate: {top1_rate:.1f}% ({results['top1_match']}/{total})")
    print(f"Top-5 Hit Rate: {top5_rate:.1f}% ({results['top5_match']}/{total})")
    print(f"RAG Failures:   {rag_failure_rate:.1f}% ({results['rag_failures']}/{total})")
    print()

    print("By Failure Type:")
    for ftype in sorted(results['by_failure_type'].keys()):
        stats = results['by_failure_type'][ftype]
        rate = stats['top5_match'] / stats['total'] * 100 if stats['total'] > 0 else 0
        print(f"  {ftype:20s}: {rate:5.1f}% ({stats['top5_match']}/{stats['total']})")

    print()
    print("=" * 80)
    print("BOTTLENECK ANALYSIS")
    print("=" * 80)

    if rag_failure_rate > 30:
        print("⚠️  RAG Search is the PRIMARY BOTTLENECK")
        print()
        print("Recommended Week 1 priorities:")
        print("  1. BM25 Korean tokenizer (highest impact)")
        print("  2. Question text cleanup (remove metadata noise)")
        print("  3. Fix feedback collection bug")
    else:
        print("✓  RAG Search quality is acceptable")
        print("    Focus on LLM generation quality improvements")

    print()

    # Save simplified report
    report = {
        'timestamp': str(datetime.now() if 'datetime' in dir() else 'now'),
        'total_tests': total,
        'top1_hit_rate': top1_rate,
        'top5_hit_rate': top5_rate,
        'rag_failure_rate': rag_failure_rate,
        'by_failure_type': dict(results['by_failure_type'])
    }

    output_path = os.path.join(PROJECT_ROOT, 'evaluation/week0_quick_baseline.json')
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"Report saved: {output_path}")
    print()


if __name__ == '__main__':
    from datetime import datetime
    main()
