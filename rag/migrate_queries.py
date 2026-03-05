#!/usr/bin/env python3
"""
YAML 쿼리 파일 → 벡터 DB 마이그레이션

queries.yaml을 파싱하여 벡터 DB로 마이그레이션합니다.
Enriched 형식 지원: [테이블], [컬럼], [키워드], [경고] 태그 포함 가능

사용법:
    python -m rag.migrate_queries
    python -m rag.migrate_queries --dry-run  # 실제 저장 없이 파싱만
    python -m rag.migrate_queries --clear    # 기존 데이터 삭제 후 마이그레이션
    python -m rag.migrate_queries --stats    # 통계만 출력
    python -m rag.migrate_queries --warmup   # 마이그레이션 후 warm-up 실행
"""

import argparse
import os
import re
import sys
import time
from collections import Counter
from typing import List, Dict, Optional

import yaml

# 배치 처리 설정
BATCH_SIZE = 20  # 한 번에 처리할 예제 수


def extract_enriched_info(question: str) -> dict:
    """
    Enriched 형식에서 추가 정보 추출

    Args:
        question: 질문 텍스트 (Enriched 형식 포함 가능)

    Returns:
        {
            "clean_question": 태그 제거된 질문,
            "tables": 테이블 목록,
            "columns": 컬럼 목록,
            "keywords": 키워드 목록,
            "warnings": 경고 목록
        }
    """
    # 태그 패턴
    table_pattern = r'\[테이블:\s*([^\]]+)\]'
    column_pattern = r'\[컬럼:\s*([^\]]+)\]'
    keyword_pattern = r'\[키워드:\s*([^\]]+)\]'
    warning_pattern = r'\[경고:\s*([^\]]+)\]'

    # 태그에서 정보 추출
    tables = []
    columns = []
    keywords = []
    warnings = []

    table_match = re.search(table_pattern, question)
    if table_match:
        tables = [t.strip() for t in table_match.group(1).split(',')]

    column_match = re.search(column_pattern, question)
    if column_match:
        columns = [c.strip() for c in column_match.group(1).split(',')]

    keyword_match = re.search(keyword_pattern, question)
    if keyword_match:
        keywords = [k.strip() for k in keyword_match.group(1).split(',')]

    warning_match = re.search(warning_pattern, question)
    if warning_match:
        warnings = [w.strip() for w in warning_match.group(1).split(';')]

    # 태그 제거한 깨끗한 질문
    clean_question = question
    clean_question = re.sub(table_pattern, '', clean_question)
    clean_question = re.sub(column_pattern, '', clean_question)
    clean_question = re.sub(keyword_pattern, '', clean_question)
    clean_question = re.sub(warning_pattern, '', clean_question)
    clean_question = clean_question.strip()

    return {
        "clean_question": clean_question,
        "tables": tables,
        "columns": columns,
        "keywords": keywords,
        "warnings": warnings
    }


def load_queries_yaml(file_path: str) -> list:
    """
    YAML 쿼리 파일 로드 (Enriched 형식 지원)

    Returns:
        [{"question": ..., "query": ..., "category": ..., "tables": [...], "keywords": [...], "warnings": [...]}, ...]
    """
    if not os.path.exists(file_path):
        return []

    with open(file_path, 'r', encoding='utf-8') as f:
        data = yaml.safe_load(f)

    if not data:
        return []

    examples = []
    for item in data:
        if not isinstance(item, dict):
            continue
        if not item.get('question') or not item.get('query'):
            continue

        # Enriched 형식 파싱
        enriched = extract_enriched_info(item['question'])

        # 테이블 정보: YAML에 명시된 것 + Enriched 태그에서 추출한 것
        tables = item.get('tables', [])
        if enriched['tables']:
            # Enriched 태그의 테이블 추가 (중복 제거)
            tables = list(set(tables + enriched['tables']))

        # 경고 정보: YAML에 명시된 것 + Enriched 태그에서 추출한 것
        warnings = item.get('warnings', [])
        if enriched['warnings']:
            warnings = list(set(warnings + enriched['warnings']))

        # 복잡도 계산 (테이블 수 기반)
        complexity = "simple"
        if len(tables) >= 3:
            complexity = "complex"
        elif len(tables) >= 2:
            complexity = "medium"

        examples.append({
            "question": item['question'],  # 원본 유지 (Enriched 태그 포함)
            "clean_question": enriched['clean_question'],
            "query": item['query'].strip(),
            "category": item.get('category', '기타'),
            "tables": tables,
            "columns": enriched['columns'],
            "keywords": enriched['keywords'],
            "warnings": warnings,
            "complexity": item.get('complexity', complexity)
        })

    return examples


def print_stats(examples: list):
    """통계 출력"""
    print(f"\n=== 통계 ===")
    print(f"총 쿼리 수: {len(examples)}개")

    # 카테고리별 통계
    categories = Counter(ex['category'] for ex in examples)
    print(f"\n카테고리별 분포:")
    for cat, count in categories.most_common():
        print(f"  - {cat}: {count}개")

    # 테이블 사용 통계 (상위 10개)
    all_tables = []
    for ex in examples:
        all_tables.extend(ex['tables'])
    table_counts = Counter(all_tables)
    print(f"\n테이블 사용 빈도 (상위 10개):")
    for table, count in table_counts.most_common(10):
        print(f"  - {table}: {count}회")

    # Enriched 형식 사용 통계
    enriched_count = sum(1 for ex in examples if ex['keywords'])
    print(f"\nEnriched 형식 사용: {enriched_count}/{len(examples)}개 ({enriched_count*100/len(examples):.1f}%)")


def migrate(dry_run: bool = False, clear: bool = False, stats_only: bool = False, warmup: bool = False):
    """마이그레이션 실행"""
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    skill_dir = os.path.join(project_root, ".claude/skills/mariadb-cli")

    # 쿼리 파일 경로
    queries_path = os.path.join(skill_dir, "queries.yaml")

    all_examples = []

    # queries.yaml 로드
    if os.path.exists(queries_path):
        print(f"로드 중: {queries_path}")
        examples = load_queries_yaml(queries_path)
        print(f"  → {len(examples)}개 쿼리")
        all_examples.extend(examples)
    else:
        print(f"파일 없음: {queries_path}")

    print(f"\n총 {len(all_examples)}개 쿼리 발견")

    if not all_examples:
        print("마이그레이션할 쿼리가 없습니다.")
        return

    # 통계 출력
    print_stats(all_examples)

    if stats_only:
        return

    # 파싱 결과 출력 (처음 5개만)
    print(f"\n=== 샘플 쿼리 (처음 5개) ===")
    for i, ex in enumerate(all_examples[:5], 1):
        print(f"\n[{i}] {ex['category']} ({ex['complexity']}) - {ex['clean_question'][:50]}...")
        print(f"    테이블: {', '.join(ex['tables']) if ex['tables'] else '없음'}")
        if ex['keywords']:
            print(f"    키워드: {', '.join(ex['keywords'])}")
        if ex.get('warnings'):
            print(f"    경고: {'; '.join(ex['warnings'])}")
        if dry_run:
            print(f"    쿼리: {ex['query'][:80]}...")

    if dry_run:
        print(f"\n[DRY RUN] 실제 저장되지 않았습니다.")
        return

    # 지연 임포트
    from rag.vector_store import add_example, delete_all_examples, get_collection_stats, get_categories

    # 기존 데이터 삭제
    if clear:
        deleted = delete_all_examples()
        print(f"\n기존 데이터 {deleted}개 삭제됨")

    # 예제 추가 (배치 처리)
    start_time = time.time()
    print(f"\n벡터 DB에 저장 중... (배치 크기: {BATCH_SIZE})")
    for i, ex in enumerate(all_examples, 1):
        example_id = f"query_{i:03d}"
        add_example(
            question=ex['question'],  # 원본 질문 (Enriched 태그 포함) 저장
            query=ex['query'],
            category=ex['category'],
            tables=ex['tables'],
            example_id=example_id
        )
        if i % BATCH_SIZE == 0 or i == len(all_examples):
            elapsed = time.time() - start_time
            rate = i / elapsed if elapsed > 0 else 0
            print(f"  [{i}/{len(all_examples)}] {elapsed:.1f}초 ({rate:.1f}개/초)")

    stats = get_collection_stats()
    categories = get_categories()
    total_time = time.time() - start_time

    print(f"\n마이그레이션 완료!")
    print(f"  소요 시간: {total_time:.1f}초")
    print(f"  총 데이터셋 수: {stats['total_examples']}개")
    print(f"  카테고리: {', '.join(categories)}")
    print(f"  DB 경로: {stats['db_path']}")
    print(f"  임베딩 모델: {stats['embedding_model']}")

    # Warm-up 실행
    if warmup:
        print(f"\nWarm-up 실행 중...")
        from rag.vector_store import warmup as do_warmup
        warmup_result = do_warmup()
        print(f"  Warm-up 완료: {warmup_result['elapsed_seconds']}초")
        print(f"  캐시 크기: {warmup_result['cache_size']}개")
        if warmup_result.get('reranker_loaded'):
            print(f"  리랭커 로드됨: O")
        if warmup_result.get('bm25_loaded'):
            print(f"  BM25 인덱스: {warmup_result['bm25_count']}개 문서")


def main():
    parser = argparse.ArgumentParser(
        description="YAML 쿼리 파일을 벡터 DB로 마이그레이션"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="실제 저장 없이 파싱만 테스트"
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="기존 데이터 삭제 후 마이그레이션"
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="통계만 출력 (마이그레이션 안 함)"
    )
    parser.add_argument(
        "--warmup",
        action="store_true",
        help="마이그레이션 후 warm-up 실행"
    )

    args = parser.parse_args()
    migrate(dry_run=args.dry_run, clear=args.clear, stats_only=args.stats, warmup=args.warmup)


if __name__ == "__main__":
    main()
