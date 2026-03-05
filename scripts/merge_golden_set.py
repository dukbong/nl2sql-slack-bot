#!/usr/bin/env python3
"""
Merge golden_set.yaml into queries.yaml

Converts golden set format to queries.yaml format and merges without duplicates.
"""

import os
import sys
import yaml
import shutil
from datetime import datetime

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)


def normalize_sql(sql: str) -> str:
    """Normalize SQL for comparison"""
    import re
    sql = sql.lower()
    sql = re.sub(r'\s+', ' ', sql)
    sql = re.sub(r'--.*$', '', sql, flags=re.MULTILINE)
    return sql.strip()


def convert_golden_to_queries_format(golden_entry: dict) -> dict:
    """
    Convert golden set entry to queries.yaml format

    golden_set format:
      - id: golden_001
        question: "..."
        expected_sql: |
          [SQL]
        category: ...
        tables: [...]
        difficulty: ...
        is_time_dependent: ...
        failure_type: "..."

    queries.yaml format:
      - question: |
          [question text]
        category: "..."
        tables: [...]
        query: |
          [SQL]
    """
    return {
        'question': golden_entry.get('question', '').strip(),
        'category': golden_entry.get('category', '기타'),
        'tables': golden_entry.get('tables', []),
        'query': golden_entry.get('expected_sql', '').strip()
    }


def is_duplicate(new_entry: dict, existing_entries: list) -> bool:
    """
    Check if entry is duplicate based on SQL similarity

    Returns True if a similar query already exists
    """
    new_sql = normalize_sql(new_entry.get('query', ''))

    for existing in existing_entries:
        existing_sql = normalize_sql(existing.get('query', ''))

        # Exact match
        if new_sql == existing_sql:
            return True

        # High similarity (Jaccard)
        words_new = set(new_sql.split())
        words_existing = set(existing_sql.split())

        if not words_new or not words_existing:
            continue

        intersection = words_new & words_existing
        union = words_new | words_existing

        similarity = len(intersection) / len(union)
        if similarity >= 0.95:  # 95% similar = duplicate
            return True

    return False


def merge_golden_set(
    queries_path: str,
    golden_path: str,
    output_path: str,
    backup: bool = True
) -> dict:
    """
    Merge golden set into queries.yaml

    Args:
        queries_path: Path to queries.yaml
        golden_path: Path to golden_set.yaml
        output_path: Path to output merged file
        backup: Whether to create backup

    Returns:
        Statistics dict
    """
    print("=" * 80)
    print("Golden Set → queries.yaml Merger")
    print("=" * 80)
    print()

    # Load existing queries
    print(f"Loading queries: {queries_path}")
    with open(queries_path, 'r', encoding='utf-8') as f:
        existing_queries = yaml.safe_load(f) or []
    print(f"  Found: {len(existing_queries)} queries")
    print()

    # Load golden set
    print(f"Loading golden set: {golden_path}")
    with open(golden_path, 'r', encoding='utf-8') as f:
        golden_entries = yaml.safe_load(f) or []
    print(f"  Found: {len(golden_entries)} entries")
    print()

    # Create backup
    if backup:
        backup_path = queries_path + '.backup.' + datetime.now().strftime('%Y%m%d_%H%M%S')
        shutil.copy2(queries_path, backup_path)
        print(f"Backup created: {backup_path}")
        print()

    # Convert and merge
    print("Converting golden set to queries format...")
    stats = {
        'total_golden': len(golden_entries),
        'converted': 0,
        'duplicates': 0,
        'added': 0,
        'final_count': len(existing_queries)
    }

    new_queries = []

    for i, golden_entry in enumerate(golden_entries, 1):
        if not isinstance(golden_entry, dict):
            continue

        # Convert format
        converted = convert_golden_to_queries_format(golden_entry)
        stats['converted'] += 1

        # Check for duplicates
        if is_duplicate(converted, existing_queries):
            stats['duplicates'] += 1
            print(f"  [{i}/{len(golden_entries)}] SKIP (duplicate): {golden_entry.get('id', 'unknown')}")
            continue

        # Add to new queries
        new_queries.append(converted)
        stats['added'] += 1

        if i % 10 == 0:
            print(f"  [{i}/{len(golden_entries)}] Processed... ({stats['added']} added, {stats['duplicates']} duplicates)")

    print()
    print(f"Conversion complete:")
    print(f"  Converted: {stats['converted']}")
    print(f"  Duplicates: {stats['duplicates']}")
    print(f"  New queries: {stats['added']}")
    print()

    # Merge
    merged_queries = existing_queries + new_queries
    stats['final_count'] = len(merged_queries)

    print(f"Merging: {len(existing_queries)} existing + {len(new_queries)} new = {len(merged_queries)} total")
    print()

    # Save merged file
    print(f"Saving to: {output_path}")
    with open(output_path, 'w', encoding='utf-8') as f:
        yaml.dump(merged_queries, f, allow_unicode=True, default_flow_style=False, sort_keys=False)

    print()
    print("=" * 80)
    print("MERGE COMPLETE")
    print("=" * 80)
    print(f"Before: {len(existing_queries)} queries")
    print(f"After:  {len(merged_queries)} queries (+{len(new_queries)})")
    print()
    print("Next steps:")
    print("  1. Review merged file: .claude/skills/mariadb-cli/queries.yaml")
    print("  2. Rebuild vector DB: python -m rag.migrate_queries --clear")
    print("  3. Test: python -m evaluation.quick_baseline")
    print()

    return stats


def main():
    queries_path = os.path.join(PROJECT_ROOT, '.claude/skills/mariadb-cli/queries.yaml')
    golden_path = os.path.join(PROJECT_ROOT, 'evaluation/golden_set.yaml')
    output_path = queries_path  # Overwrite original

    stats = merge_golden_set(queries_path, golden_path, output_path, backup=True)

    # Save stats
    stats_path = os.path.join(PROJECT_ROOT, 'evaluation/golden_merge_stats.json')
    import json
    with open(stats_path, 'w', encoding='utf-8') as f:
        json.dump(stats, f, indent=2)
    print(f"Stats saved: {stats_path}")
    print()


if __name__ == '__main__':
    main()
