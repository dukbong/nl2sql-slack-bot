#!/usr/bin/env python3
"""
Week 0 Baseline Evaluation - NL2SQL RAG 시스템 현황 측정

목적:
- 100개 golden set으로 현재 시스템 정확도 측정
- RAG 검색 품질 측정 (Top-1, Top-5 정답 포함률)
- 실패 원인 분류 (RAG 실패 vs LLM 실패)
- failure_type별 성공률 분석

출력:
- baseline_report.json: 상세 측정 결과
- Week 1-2 개선 방향 결정을 위한 병목 파악
"""

import os
import sys
import yaml
import json
import re
import time
import logging
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass, field, asdict
from datetime import datetime
from collections import defaultdict

# 프로젝트 루트 추가
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger('nl2sql.baseline_eval')


@dataclass
class BaselineTestCase:
    """Baseline 테스트 케이스"""
    id: str
    question: str
    expected_sql: str
    category: str
    difficulty: str
    tables: List[str]
    failure_type: str  # "새로운 유형", "복잡한 조인", "애매한 표현", etc.
    is_time_dependent: bool = False


@dataclass
class RAGSearchResult:
    """RAG 검색 결과 분석"""
    test_case_id: str
    question: str
    top_1_match: bool  # Top-1에 정답 포함
    top_3_match: bool  # Top-3에 정답 포함
    top_5_match: bool  # Top-5에 정답 포함
    best_match_rank: Optional[int]  # 정답의 최고 순위 (없으면 None)
    best_match_score: float  # 최고 순위 점수
    avg_score: float  # 평균 검색 점수
    rag_results: List[Dict]  # 검색 결과 리스트


@dataclass
class BaselineResult:
    """개별 테스트 결과"""
    test_case_id: str
    question: str
    expected_sql: str
    category: str
    difficulty: str
    failure_type: str

    # RAG 검색 품질
    rag_top_1_match: bool
    rag_top_5_match: bool
    rag_best_rank: Optional[int]
    rag_best_score: float

    # LLM 생성 결과 (실제로 실행하는 경우에만)
    generated_sql: Optional[str] = None
    sql_match: bool = False

    # 실패 분류
    failure_reason: Optional[str] = None  # "rag_failure", "llm_failure", None (성공)

    # 성능
    latency_ms: float = 0.0


@dataclass
class BaselineReport:
    """전체 Baseline 리포트"""
    timestamp: str
    total_tests: int

    # RAG 검색 품질
    rag_top_1_rate: float  # Top-1 정답 포함률
    rag_top_3_rate: float  # Top-3 정답 포함률
    rag_top_5_rate: float  # Top-5 정답 포함률
    rag_avg_score: float  # 평균 검색 점수

    # 실패 원인 분류 (RAG만 평가 시)
    rag_failures: int  # RAG 검색에서 정답을 못 찾음
    rag_failure_rate: float

    # failure_type별 통계
    by_failure_type: Dict[str, Dict] = field(default_factory=dict)

    # 난이도별 통계
    by_difficulty: Dict[str, Dict] = field(default_factory=dict)

    # 카테고리별 통계
    by_category: Dict[str, Dict] = field(default_factory=dict)

    # 개별 결과
    results: List[BaselineResult] = field(default_factory=list)

    # 성능
    avg_latency_ms: float = 0.0


def load_golden_set(golden_path: str) -> List[BaselineTestCase]:
    """
    Golden Set 로드 (failure_type 포함)

    Args:
        golden_path: golden_set.yaml 경로

    Returns:
        테스트 케이스 리스트
    """
    with open(golden_path, 'r', encoding='utf-8') as f:
        golden_data = yaml.safe_load(f)

    test_cases = []

    for item in golden_data:
        if not isinstance(item, dict):
            continue

        test_id = item.get('id', f'golden_{len(test_cases):03d}')
        question = item.get('question', '').strip()
        expected_sql = item.get('expected_sql', '').strip()
        category = item.get('category', '기타')
        difficulty = item.get('difficulty', 'medium')
        tables = item.get('tables', [])
        failure_type = item.get('failure_type', '일반')
        is_time_dependent = item.get('is_time_dependent', False)

        test_cases.append(BaselineTestCase(
            id=test_id,
            question=question,
            expected_sql=expected_sql,
            category=category,
            difficulty=difficulty,
            tables=tables,
            failure_type=failure_type,
            is_time_dependent=is_time_dependent
        ))

    logger.info(f"Golden Set {len(test_cases)}개 로드")
    return test_cases


def normalize_sql(sql: str) -> str:
    """
    SQL 정규화 (비교용)

    - 소문자 변환
    - 연속 공백 제거
    - 주석 제거
    - 공백 정규화
    """
    # 주석 제거
    sql = re.sub(r'--.*$', '', sql, flags=re.MULTILINE)
    sql = re.sub(r'/\*.*?\*/', '', sql, flags=re.DOTALL)

    # 소문자 변환
    sql = sql.lower()

    # 연속 공백을 단일 공백으로
    sql = re.sub(r'\s+', ' ', sql)

    # 앨리어스 제거 (AS xxx)
    sql = re.sub(r'\s+as\s+[\'"`]?[\w가-힣]+[\'"`]?', '', sql)

    # 따옴표 통일
    sql = sql.replace('"', "'")

    # 앞뒤 공백 제거
    return sql.strip()


def check_sql_similarity(sql1: str, sql2: str, threshold: float = 0.8) -> bool:
    """
    두 SQL의 유사도 체크

    정규화 후 문자열 비교 또는 Levenshtein 거리 사용
    """
    norm1 = normalize_sql(sql1)
    norm2 = normalize_sql(sql2)

    # 정확히 일치
    if norm1 == norm2:
        return True

    # 간단한 유사도 (Jaccard similarity)
    words1 = set(norm1.split())
    words2 = set(norm2.split())

    if not words1 or not words2:
        return False

    intersection = words1 & words2
    union = words1 | words2

    similarity = len(intersection) / len(union)

    return similarity >= threshold


def check_rag_match(rag_result: Dict, expected_sql: str) -> bool:
    """
    RAG 검색 결과가 정답과 일치하는지 확인

    Args:
        rag_result: RAG 검색 결과 (query 필드 포함)
        expected_sql: 정답 SQL

    Returns:
        일치 여부
    """
    result_sql = rag_result.get('query', '')
    if not result_sql:
        return False

    return check_sql_similarity(result_sql, expected_sql, threshold=0.85)


def evaluate_rag_search(
    test_case: BaselineTestCase,
    search_fn,
    top_k: int = 5
) -> RAGSearchResult:
    """
    RAG 검색 품질 평가

    Args:
        test_case: 테스트 케이스
        search_fn: RAG 검색 함수 (question, top_k) -> results
        top_k: 검색 결과 수

    Returns:
        RAG 검색 결과 분석
    """
    # RAG 검색 실행
    rag_results = search_fn(test_case.question, top_k)

    # 각 순위에서 정답 찾기
    top_1_match = False
    top_3_match = False
    top_5_match = False
    best_match_rank = None
    best_match_score = 0.0

    for i, result in enumerate(rag_results):
        rank = i + 1

        if check_rag_match(result, test_case.expected_sql):
            if rank == 1:
                top_1_match = True
            if rank <= 3:
                top_3_match = True
            if rank <= 5:
                top_5_match = True

            if best_match_rank is None:
                best_match_rank = rank
                best_match_score = result.get('score', 0.0)

    # 평균 점수
    scores = [r.get('score', 0.0) for r in rag_results]
    avg_score = sum(scores) / len(scores) if scores else 0.0

    return RAGSearchResult(
        test_case_id=test_case.id,
        question=test_case.question,
        top_1_match=top_1_match,
        top_3_match=top_3_match,
        top_5_match=top_5_match,
        best_match_rank=best_match_rank,
        best_match_score=best_match_score,
        avg_score=avg_score,
        rag_results=rag_results[:5]  # Top-5만 저장
    )


def run_baseline_evaluation(
    test_cases: List[BaselineTestCase],
    search_fn,
    verbose: bool = True
) -> BaselineReport:
    """
    Baseline 평가 실행

    Args:
        test_cases: 테스트 케이스 리스트
        search_fn: RAG 검색 함수
        verbose: 상세 출력 여부

    Returns:
        Baseline 리포트
    """
    results = []
    latencies = []

    for i, test_case in enumerate(test_cases):
        if verbose:
            print(f"[{i+1}/{len(test_cases)}] {test_case.failure_type}: {test_case.question[:50]}...")

        start_time = time.time()

        # RAG 검색 평가
        rag_result = evaluate_rag_search(test_case, search_fn, top_k=5)

        latency_ms = (time.time() - start_time) * 1000
        latencies.append(latency_ms)

        # 실패 원인 분류
        failure_reason = None
        if not rag_result.top_5_match:
            failure_reason = "rag_failure"  # RAG 검색에서 정답을 못 찾음

        result = BaselineResult(
            test_case_id=test_case.id,
            question=test_case.question,
            expected_sql=test_case.expected_sql,
            category=test_case.category,
            difficulty=test_case.difficulty,
            failure_type=test_case.failure_type,
            rag_top_1_match=rag_result.top_1_match,
            rag_top_5_match=rag_result.top_5_match,
            rag_best_rank=rag_result.best_match_rank,
            rag_best_score=rag_result.best_match_score,
            failure_reason=failure_reason,
            latency_ms=latency_ms
        )

        results.append(result)

        if verbose:
            status = "✓" if rag_result.top_5_match else "✗"
            rank_info = f"rank={rag_result.best_match_rank}" if rag_result.best_match_rank else "NOT_FOUND"
            print(f"  [{status}] Top-1={rag_result.top_1_match}, Top-5={rag_result.top_5_match}, {rank_info}, {latency_ms:.0f}ms")

    # 전체 집계
    total = len(results)
    rag_top_1_count = sum(1 for r in results if r.rag_top_1_match)
    rag_top_3_count = sum(1 for r in results if r.rag_top_5_match and r.rag_best_rank and r.rag_best_rank <= 3)
    rag_top_5_count = sum(1 for r in results if r.rag_top_5_match)
    rag_failure_count = sum(1 for r in results if r.failure_reason == "rag_failure")

    avg_scores = [r.rag_best_score for r in results if r.rag_best_score > 0]
    rag_avg_score = sum(avg_scores) / len(avg_scores) if avg_scores else 0.0

    # failure_type별 집계
    by_failure_type = {}
    failure_types = set(r.failure_type for r in results)
    for ftype in failure_types:
        ftype_results = [r for r in results if r.failure_type == ftype]
        if ftype_results:
            by_failure_type[ftype] = {
                'total': len(ftype_results),
                'rag_top_1_rate': sum(1 for r in ftype_results if r.rag_top_1_match) / len(ftype_results) * 100,
                'rag_top_5_rate': sum(1 for r in ftype_results if r.rag_top_5_match) / len(ftype_results) * 100,
                'rag_failure_count': sum(1 for r in ftype_results if r.failure_reason == "rag_failure"),
                'rag_failure_rate': sum(1 for r in ftype_results if r.failure_reason == "rag_failure") / len(ftype_results) * 100,
            }

    # 난이도별 집계
    by_difficulty = {}
    for difficulty in ['easy', 'medium', 'hard']:
        diff_results = [r for r in results if r.difficulty == difficulty]
        if diff_results:
            by_difficulty[difficulty] = {
                'total': len(diff_results),
                'rag_top_1_rate': sum(1 for r in diff_results if r.rag_top_1_match) / len(diff_results) * 100,
                'rag_top_5_rate': sum(1 for r in diff_results if r.rag_top_5_match) / len(diff_results) * 100,
                'rag_failure_count': sum(1 for r in diff_results if r.failure_reason == "rag_failure"),
            }

    # 카테고리별 집계
    by_category = {}
    categories = set(r.category for r in results)
    for category in categories:
        cat_results = [r for r in results if r.category == category]
        if cat_results:
            by_category[category] = {
                'total': len(cat_results),
                'rag_top_1_rate': sum(1 for r in cat_results if r.rag_top_1_match) / len(cat_results) * 100,
                'rag_top_5_rate': sum(1 for r in cat_results if r.rag_top_5_match) / len(cat_results) * 100,
            }

    return BaselineReport(
        timestamp=datetime.now().isoformat(),
        total_tests=total,
        rag_top_1_rate=rag_top_1_count / total * 100 if total > 0 else 0,
        rag_top_3_rate=rag_top_3_count / total * 100 if total > 0 else 0,
        rag_top_5_rate=rag_top_5_count / total * 100 if total > 0 else 0,
        rag_avg_score=rag_avg_score,
        rag_failures=rag_failure_count,
        rag_failure_rate=rag_failure_count / total * 100 if total > 0 else 0,
        by_failure_type=by_failure_type,
        by_difficulty=by_difficulty,
        by_category=by_category,
        results=results,
        avg_latency_ms=sum(latencies) / len(latencies) if latencies else 0
    )


def print_baseline_report(report: BaselineReport):
    """Baseline 리포트 출력"""
    print("\n" + "=" * 80)
    print("NL2SQL RAG 시스템 Baseline 평가 결과 (Week 0)")
    print("=" * 80)
    print(f"평가 시간: {report.timestamp}")
    print(f"총 테스트: {report.total_tests}개")
    print(f"평균 검색 시간: {report.avg_latency_ms:.0f}ms")
    print()

    print("=== RAG 검색 품질 ===")
    print(f"Top-1 정답 포함률: {report.rag_top_1_rate:.1f}% ({int(report.rag_top_1_rate * report.total_tests / 100)}/{report.total_tests})")
    print(f"Top-3 정답 포함률: {report.rag_top_3_rate:.1f}% ({int(report.rag_top_3_rate * report.total_tests / 100)}/{report.total_tests})")
    print(f"Top-5 정답 포함률: {report.rag_top_5_rate:.1f}% ({int(report.rag_top_5_rate * report.total_tests / 100)}/{report.total_tests})")
    print(f"평균 검색 점수: {report.rag_avg_score:.3f}")
    print()

    print("=== 실패 원인 분석 ===")
    print(f"RAG 검색 실패 (정답이 Top-5에 없음): {report.rag_failures}건 ({report.rag_failure_rate:.1f}%)")
    print()

    print("=== failure_type별 분석 ===")
    for ftype, stats in sorted(report.by_failure_type.items()):
        print(f"{ftype}:")
        print(f"  총 {stats['total']}건")
        print(f"  Top-1 정답률: {stats['rag_top_1_rate']:.1f}%")
        print(f"  Top-5 정답률: {stats['rag_top_5_rate']:.1f}%")
        print(f"  RAG 실패: {stats['rag_failure_count']}건 ({stats['rag_failure_rate']:.1f}%)")
        print()

    print("=== 난이도별 ===")
    for difficulty, stats in sorted(report.by_difficulty.items()):
        print(f"{difficulty.capitalize()}: Top-5={stats['rag_top_5_rate']:.1f}%, RAG실패={stats['rag_failure_count']}건 (n={stats['total']})")
    print()

    print("=== 카테고리별 Top-5 정답률 ===")
    for category, stats in sorted(report.by_category.items(), key=lambda x: x[1]['rag_top_5_rate']):
        print(f"  {category}: {stats['rag_top_5_rate']:.1f}% (n={stats['total']})")
    print()

    print("=== 핵심 병목 (RAG Top-5 실패 케이스) ===")
    failed_cases = [r for r in report.results if not r.rag_top_5_match]
    print(f"총 {len(failed_cases)}건 분석:")

    # failure_type별 분포
    ftype_dist = defaultdict(int)
    for case in failed_cases:
        ftype_dist[case.failure_type] += 1

    for ftype, count in sorted(ftype_dist.items(), key=lambda x: -x[1]):
        print(f"  - {ftype}: {count}건")

    print()
    print("상위 10개 실패 케이스 (참고):")
    for i, case in enumerate(failed_cases[:10], 1):
        print(f"{i}. [{case.failure_type}] {case.question[:60]}...")

    print()
    print("=" * 80)
    print("Week 1-2 개선 방향:")
    print("=" * 80)

    if report.rag_failure_rate > 30:
        print("⚠️  RAG 검색 품질이 주요 병목입니다.")
        print("    → 우선순위 1: BM25 한국어 토크나이저 교체")
        print("    → 우선순위 2: question 텍스트 정제")
    else:
        print("✓  RAG 검색 품질은 양호합니다.")
        print("    → LLM 생성 품질 개선에 집중")

    print()


def save_baseline_report(report: BaselineReport, output_path: str):
    """Baseline 리포트 JSON 저장"""
    def to_dict(obj):
        if hasattr(obj, '__dataclass_fields__'):
            return {k: to_dict(v) for k, v in asdict(obj).items()}
        elif isinstance(obj, list):
            return [to_dict(item) for item in obj]
        elif isinstance(obj, dict):
            return {k: to_dict(v) for k, v in obj.items()}
        return obj

    report_dict = to_dict(report)

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(report_dict, f, ensure_ascii=False, indent=2)

    print(f"\n리포트 저장: {output_path}")


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description='NL2SQL RAG 시스템 Baseline 평가 (Week 0)',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
예시:
  python -m evaluation.baseline_eval                     # Hybrid + Rerank 사용
  python -m evaluation.baseline_eval --search hybrid     # Hybrid만
  python -m evaluation.baseline_eval --search vector     # Vector만
        """
    )

    parser.add_argument('--golden-path', type=str,
                       default='evaluation/golden_set.yaml',
                       help='Golden Set 파일 경로')
    parser.add_argument('--output', '-o', type=str,
                       default='evaluation/baseline_report.json',
                       help='리포트 출력 경로')
    parser.add_argument('--search', choices=['vector', 'hybrid', 'hybrid_rerank'],
                       default='hybrid_rerank',
                       help='RAG 검색 방식')

    args = parser.parse_args()

    # 프로젝트 루트 기준 경로
    golden_path = os.path.join(PROJECT_ROOT, args.golden_path)
    output_path = os.path.join(PROJECT_ROOT, args.output)

    print("=" * 80)
    print("NL2SQL RAG 시스템 Baseline 평가 (Week 0)")
    print("=" * 80)
    print(f"Golden Set: {golden_path}")
    print(f"검색 방식: {args.search}")
    print()

    # Golden Set 로드
    test_cases = load_golden_set(golden_path)

    # failure_type 분포
    ftype_counts = defaultdict(int)
    for tc in test_cases:
        ftype_counts[tc.failure_type] += 1

    print("failure_type 분포:")
    for ftype, count in sorted(ftype_counts.items()):
        print(f"  - {ftype}: {count}개")
    print()

    # RAG 검색 함수 선택
    try:
        if args.search == 'vector':
            from rag.vector_store import search_similar
            search_fn = lambda q, k: search_similar(q, top_k=k, min_score=0.0)
            print("검색 함수: Vector Search (코사인 유사도)")
        elif args.search == 'hybrid':
            from rag.vector_store import search_hybrid
            search_fn = lambda q, k: search_hybrid(q, top_k=k, min_score=0.0)
            print("검색 함수: Hybrid Search (BM25 0.3 + Vector 0.7)")
        else:
            from rag.reranker import search_hybrid_with_rerank
            search_fn = lambda q, k: search_hybrid_with_rerank(q, top_k=k, min_score=0.0)
            print("검색 함수: Hybrid + Rerank (Cross-Encoder)")
    except ImportError as e:
        print(f"RAG 모듈 로드 실패: {e}")
        print("Mock 검색 함수 사용")
        def mock_search(q, k):
            return [{'question': 'mock', 'query': 'SELECT 1', 'score': 0.5}] * k
        search_fn = mock_search

    print()

    # 평가 실행
    report = run_baseline_evaluation(test_cases, search_fn, verbose=True)

    # 결과 출력
    print_baseline_report(report)

    # 결과 저장
    save_baseline_report(report, output_path)


if __name__ == '__main__':
    main()
