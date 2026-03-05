#!/usr/bin/env python3
"""
Clean up question text in queries.yaml

Removes metadata tags that pollute embeddings and BM25 search:
- [테이블: ...] (table names)
- [컬럼: ...] (column names)
- [키워드: ...] (keywords)
- [경고: ...] (warnings)
- Extra whitespace and newlines
"""

import os
import sys
import yaml
import re
import shutil
from datetime import datetime

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)


def clean_question(question: str) -> str:
    """
    Remove metadata tags from question text

    Args:
        question: Original question with metadata

    Returns:
        Cleaned question text
    """
    # Remove all metadata tags
    cleaned = re.sub(r'\[테이블:.*?\]', '', question)
    cleaned = re.sub(r'\[컬럼:.*?\]', '', cleaned)
    cleaned = re.sub(r'\[키워드:.*?\]', '', cleaned)
    cleaned = re.sub(r'\[경고:.*?\]', '', cleaned)
    cleaned = re.sub(r'\[.*?:.*?\]', '', cleaned)  # Catch any other tags

    # Clean up whitespace
    # 1. Remove multiple spaces
    cleaned = re.sub(r' +', ' ', cleaned)
    # 2. Remove trailing spaces from lines
    cleaned = '\n'.join(line.rstrip() for line in cleaned.split('\n'))
    # 3. Remove multiple newlines
    cleaned = re.sub(r'\n\n+', '\n', cleaned)
    # 4. Remove leading/trailing whitespace
    cleaned = cleaned.strip()

    return cleaned


def analyze_queries(queries_path: str) -> dict:
    """
    Analyze queries.yaml to see how many need cleanup

    Args:
        queries_path: Path to queries.yaml

    Returns:
        Statistics dict
    """
    print("=" * 80)
    print("Analyzing queries.yaml for metadata noise")
    print("=" * 80)
    print()

    with open(queries_path, 'r', encoding='utf-8') as f:
        queries = yaml.safe_load(f) or []

    stats = {
        'total': len(queries),
        'with_metadata': 0,
        'clean': 0,
        'total_chars_before': 0,
        'total_chars_after': 0
    }

    patterns_found = {
        '테이블': 0,
        '컬럼': 0,
        '키워드': 0,
        '경고': 0
    }

    for query in queries:
        question = query.get('question', '')
        if not isinstance(question, str):
            continue

        stats['total_chars_before'] += len(question)

        # Check for metadata tags
        has_metadata = False
        if '[테이블:' in question:
            patterns_found['테이블'] += 1
            has_metadata = True
        if '[컬럼:' in question:
            patterns_found['컬럼'] += 1
            has_metadata = True
        if '[키워드:' in question:
            patterns_found['키워드'] += 1
            has_metadata = True
        if '[경고:' in question:
            patterns_found['경고'] += 1
            has_metadata = True

        if has_metadata:
            stats['with_metadata'] += 1
        else:
            stats['clean'] += 1

        # Calculate cleaned length
        cleaned = clean_question(question)
        stats['total_chars_after'] += len(cleaned)

    # Print statistics
    print(f"Total queries: {stats['total']}")
    print(f"  With metadata: {stats['with_metadata']} ({stats['with_metadata']/stats['total']*100:.1f}%)")
    print(f"  Clean: {stats['clean']} ({stats['clean']/stats['total']*100:.1f}%)")
    print()

    print("Metadata patterns found:")
    for pattern, count in patterns_found.items():
        if count > 0:
            print(f"  [{pattern}:...]: {count} occurrences")
    print()

    print(f"Character count:")
    print(f"  Before: {stats['total_chars_before']:,} chars")
    print(f"  After:  {stats['total_chars_after']:,} chars")
    reduction = (1 - stats['total_chars_after'] / stats['total_chars_before']) * 100
    print(f"  Reduction: {reduction:.1f}%")
    print()

    return stats


def cleanup_queries(
    queries_path: str,
    output_path: str,
    backup: bool = True,
    dry_run: bool = False
) -> dict:
    """
    Clean up queries.yaml

    Args:
        queries_path: Path to queries.yaml
        output_path: Path to output cleaned file
        backup: Whether to create backup
        dry_run: If True, don't write changes

    Returns:
        Statistics dict
    """
    print("=" * 80)
    print("Cleaning up queries.yaml")
    print("=" * 80)
    print()

    # Load queries
    print(f"Loading: {queries_path}")
    with open(queries_path, 'r', encoding='utf-8') as f:
        queries = yaml.safe_load(f) or []
    print(f"  Found: {len(queries)} queries")
    print()

    # Create backup
    if backup and not dry_run:
        backup_path = queries_path + '.backup.' + datetime.now().strftime('%Y%m%d_%H%M%S')
        shutil.copy2(queries_path, backup_path)
        print(f"Backup created: {backup_path}")
        print()

    # Clean up queries
    print("Cleaning up questions...")
    stats = {
        'total': len(queries),
        'cleaned': 0,
        'unchanged': 0
    }

    cleaned_queries = []
    sample_changes = []

    for i, query in enumerate(queries, 1):
        question = query.get('question', '')

        if not isinstance(question, str):
            cleaned_queries.append(query)
            stats['unchanged'] += 1
            continue

        # Clean question
        cleaned_question = clean_question(question)

        # Check if changed
        if cleaned_question != question:
            stats['cleaned'] += 1

            # Collect sample changes (first 3)
            if len(sample_changes) < 3:
                sample_changes.append({
                    'before': question[:100] + ('...' if len(question) > 100 else ''),
                    'after': cleaned_question[:100] + ('...' if len(cleaned_question) > 100 else '')
                })

        # Update query
        query['question'] = cleaned_question
        cleaned_queries.append(query)

        if i % 50 == 0:
            print(f"  [{i}/{len(queries)}] Processed... ({stats['cleaned']} cleaned)")

    print()
    print(f"Cleanup complete:")
    print(f"  Total: {stats['total']}")
    print(f"  Cleaned: {stats['cleaned']} ({stats['cleaned']/stats['total']*100:.1f}%)")
    print(f"  Unchanged: {stats['unchanged']} ({stats['unchanged']/stats['total']*100:.1f}%)")
    print()

    # Show sample changes
    if sample_changes:
        print("Sample changes:")
        for i, change in enumerate(sample_changes, 1):
            print(f"\n[{i}] Before: {change['before']}")
            print(f"    After:  {change['after']}")
        print()

    # Save cleaned file
    if not dry_run:
        print(f"Saving to: {output_path}")
        with open(output_path, 'w', encoding='utf-8') as f:
            yaml.dump(cleaned_queries, f, allow_unicode=True, default_flow_style=False, sort_keys=False)

        print()
        print("=" * 80)
        print("CLEANUP COMPLETE")
        print("=" * 80)
        print(f"Before: {stats['unchanged'] + stats['cleaned']} queries")
        print(f"After:  {len(cleaned_queries)} queries ({stats['cleaned']} cleaned)")
        print()
        print("Next steps:")
        print("  1. Review cleaned file: .claude/skills/mariadb-cli/queries.yaml")
        print("  2. Rebuild vector DB: python -m rag.migrate_queries --clear")
        print("  3. Test: python -m evaluation.quick_baseline")
        print()
    else:
        print()
        print("=" * 80)
        print("DRY RUN - No changes written")
        print("=" * 80)
        print(f"Would clean: {stats['cleaned']} queries")
        print()

    return stats


def main():
    queries_path = os.path.join(PROJECT_ROOT, '.claude/skills/mariadb-cli/queries.yaml')

    # Parse arguments
    dry_run = '--dry-run' in sys.argv
    analyze_only = '--analyze' in sys.argv

    if analyze_only:
        # Just analyze
        analyze_queries(queries_path)
    else:
        # Cleanup
        output_path = queries_path  # Overwrite original
        stats = cleanup_queries(queries_path, output_path, backup=True, dry_run=dry_run)

        # Save stats
        if not dry_run:
            stats_path = os.path.join(PROJECT_ROOT, 'evaluation/question_cleanup_stats.json')
            import json
            with open(stats_path, 'w', encoding='utf-8') as f:
                json.dump(stats, f, indent=2)
            print(f"Stats saved: {stats_path}")
            print()


if __name__ == '__main__':
    main()
