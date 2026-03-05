#!/usr/bin/env python3
"""
RAG 검색 품질 평가 모듈

평가 지표:
- Recall@3: 상위 3개 중 관련 예제 포함 (목표: >= 80%)
- MRR: 첫 관련 결과 평균 역순위 (목표: >= 0.7)
- Latency: 검색 응답 시간 (목표: < 500ms)

개선 실험:
- BM25 토크나이저: 단순 공백 분리 vs MeCab 형태소 분석
- 가중치 조정: BM25 0.2~0.5 범위 실험
"""

import os
import sys
import json
import time
import logging
from typing import Dict, List, Tuple, Optional, Callable
from dataclasses import dataclass, field, asdict
from datetime import datetime

# 프로젝트 루트 추가
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logger = logging.getLogger('nl2sql.evaluation')


@dataclass
class RAGTestCase:
    """RAG 검색 테스트 케이스"""
    id: str
    query: str
    expected_category: str
    expected_keywords: List[str]
    expected_tables: List[str]


@dataclass
class RAGSearchResult:
    """개별 검색 결과"""
    test_case_id: str
    query: str
    expected_category: str
    results: List[Dict]
    recall_at_3: float  # 0 or 1
    mrr: float  # Mean Reciprocal Rank
    latency_ms: float
    hit_rank: Optional[int]  # 첫 히트 순위 (없으면 None)


@dataclass
class RAGEvaluationReport:
    """RAG 평가 리포트"""
    timestamp: str
    total_queries: int
    recall_at_3: float  # 평균
    mrr: float  # 평균
    avg_latency_ms: float
    p50_latency_ms: float
    p95_latency_ms: float
    by_category: Dict[str, Dict[str, float]] = field(default_factory=dict)
    results: List[RAGSearchResult] = field(default_factory=list)
    config: Dict[str, any] = field(default_factory=dict)


# =============================================================================
# 테스트 데이터셋
# =============================================================================

# 테스트 데이터셋
TEST_QUERIES = [
    # 매출 카테고리 (5개)
    {
        "query": "오늘 매출 얼마나 됐어?",
        "expected_category": "매출",
        "expected_keywords": ["CURDATE()", "total_amount", "status"],
        "expected_tables": ["orders"]
    },
    {
        "query": "이번 달 환불이 얼마나 났는지 궁금해",
        "expected_category": "매출",
        "expected_keywords": ["refund", "환불", "MONTH"],
        "expected_tables": ["orders"]
    },
    {
        "query": "카드랑 계좌이체 각각 얼마씩 결제됐어?",
        "expected_category": "매출",
        "expected_keywords": ["payment_method", "GROUP BY", "결제수단"],
        "expected_tables": ["payments"]
    },
    {
        "query": "어떤 판매자가 제일 많이 팔았어?",
        "expected_category": "매출",
        "expected_keywords": ["seller", "LIMIT", "ORDER BY", "판매자"],
        "expected_tables": ["order_items", "orders", "sellers"]
    },
    {
        "query": "저번 달이랑 이번 달 매출 비교해줘",
        "expected_category": "매출",
        "expected_keywords": ["INTERVAL", "MONTH", "비교"],
        "expected_tables": ["orders"]
    },

    # 상품 카테고리 (5개)
    {
        "query": "상품번호 12345 정보 알려줘",
        "expected_category": "상품",
        "expected_keywords": ["product_id", "name", "상품"],
        "expected_tables": ["products"]
    },
    {
        "query": "재고 거의 없는 상품 뭐야?",
        "expected_category": "상품",
        "expected_keywords": ["stock_quantity", "재고"],
        "expected_tables": ["products", "product_options"]
    },
    {
        "query": "전자기기 카테고리에서 잘 팔리는 상품 뭐야?",
        "expected_category": "상품",
        "expected_keywords": ["category_id", "전자기기"],
        "expected_tables": ["products", "categories"]
    },
    {
        "query": "카테고리마다 상품이 몇 개씩 있어?",
        "expected_category": "상품",
        "expected_keywords": ["category", "COUNT", "카테고리"],
        "expected_tables": ["products", "categories"]
    },
    {
        "query": "최근 등록된 신상품 목록",
        "expected_category": "상품",
        "expected_keywords": ["created_at", "ORDER BY", "DESC", "최근"],
        "expected_tables": ["products"]
    },

    # 주문 카테고리 (5개)
    {
        "query": "주문번호로 주문 상세 내역 조회",
        "expected_category": "주문",
        "expected_keywords": ["order_number", "주문번호"],
        "expected_tables": ["orders", "order_items"]
    },
    {
        "query": "오늘 배송 예정인 주문 건",
        "expected_category": "주문",
        "expected_keywords": ["shipping_date", "CURDATE()"],
        "expected_tables": ["order_items", "orders"]
    },
    {
        "query": "환불 요청 들어온 건",
        "expected_category": "주문",
        "expected_keywords": ["refund", "환불"],
        "expected_tables": ["orders"]
    },
    {
        "query": "주문 ID로 주문 찾아줘",
        "expected_category": "주문",
        "expected_keywords": ["order_id"],
        "expected_tables": ["orders", "order_items"]
    },
    {
        "query": "최근 주문 목록 20건",
        "expected_category": "주문",
        "expected_keywords": ["LIMIT", "ORDER BY", "DESC", "최근"],
        "expected_tables": ["orders", "order_items"]
    },

    # 배송 카테고리 (3개)
    {
        "query": "배송 추적번호로 주문 찾아줘",
        "expected_category": "배송",
        "expected_keywords": ["tracking_number", "shipment"],
        "expected_tables": ["shipments"]
    },
    {
        "query": "배송 상태 확인해줘",
        "expected_category": "배송",
        "expected_keywords": ["shipping", "status", "배송"],
        "expected_tables": ["shipments"]
    },
    {
        "query": "배송 지연 건 조회",
        "expected_category": "배송",
        "expected_keywords": ["delayed", "shipping", "지연"],
        "expected_tables": ["shipments"]
    },

    # 쿠폰 카테고리 (2개)
    {
        "query": "쿠폰 사용 현황 확인",
        "expected_category": "쿠폰",
        "expected_keywords": ["coupon", "쿠폰", "사용"],
        "expected_tables": ["coupons", "coupon_usage"]
    },
    {
        "query": "만료된 쿠폰 목록 조회",
        "expected_category": "쿠폰",
        "expected_keywords": ["coupon", "expired", "만료"],
        "expected_tables": ["coupons"]
    },

    # 리뷰 카테고리 (2개)
    {
        "query": "상품별 리뷰 후기 목록 조회해줘",
        "expected_category": "리뷰",
        "expected_keywords": ["reviews", "rating", "리뷰"],
        "expected_tables": ["reviews"]
    },
    {
        "query": "리뷰 평점 높은 상품 순위 보여줘",
        "expected_category": "리뷰",
        "expected_keywords": ["rating", "AVG", "평점"],
        "expected_tables": ["reviews"]
    },

    # 회원 카테고리 (2개)
    {
        "query": "회원 정보 조회",
        "expected_category": "회원",
        "expected_keywords": ["user_id", "users", "회원"],
        "expected_tables": ["users"]
    },
    {
        "query": "신규 가입자 수 통계",
        "expected_category": "회원",
        "expected_keywords": ["created_at", "COUNT", "신규"],
        "expected_tables": ["users"]
    },
]


def create_test_cases() -> List[RAGTestCase]:
    """테스트 케이스 생성"""
    return [
        RAGTestCase(
            id=f"rag_{i:03d}",
            query=t["query"],
            expected_category=t["expected_category"],
            expected_keywords=t["expected_keywords"],
            expected_tables=t["expected_tables"]
        )
        for i, t in enumerate(TEST_QUERIES)
    ]


# =============================================================================
# 평가 함수
# =============================================================================

def is_relevant_result(result: Dict, test_case: RAGTestCase) -> bool:
    """
    검색 결과가 관련성 있는지 판단

    기준:
    1. 카테고리 일치
    2. 키워드 매칭 (2개 이상)
    3. 테이블 매칭 (1개 이상)
    """
    # 카테고리 체크
    result_category = result.get('category', '')
    if result_category == test_case.expected_category:
        return True

    # 키워드 체크
    result_question = result.get('question', '').lower()
    result_query = result.get('query', '').lower()
    combined_text = f"{result_question} {result_query}"

    keyword_matches = sum(
        1 for kw in test_case.expected_keywords
        if kw.lower() in combined_text
    )
    if keyword_matches >= 2:
        return True

    # 테이블 체크
    result_tables = result.get('tables', [])
    if isinstance(result_tables, str):
        result_tables = result_tables.split(',')

    table_matches = sum(
        1 for t in test_case.expected_tables
        if t in result_tables
    )
    if table_matches >= 1:
        return True

    return False


def evaluate_single_query(
    test_case: RAGTestCase,
    search_fn: Callable[[str, int], List[Dict]],
    top_k: int = 3
) -> RAGSearchResult:
    """
    단일 쿼리 평가

    Args:
        test_case: 테스트 케이스
        search_fn: 검색 함수 (query, top_k) -> results
        top_k: 검색 결과 수

    Returns:
        검색 결과 평가
    """
    start_time = time.time()

    # 검색 실행
    results = search_fn(test_case.query, top_k)
    latency_ms = (time.time() - start_time) * 1000

    # Recall@3 계산
    recall_at_3 = 0.0
    hit_rank = None

    for i, result in enumerate(results[:3]):
        if is_relevant_result(result, test_case):
            recall_at_3 = 1.0
            if hit_rank is None:
                hit_rank = i + 1
            break

    # MRR 계산
    mrr = 1.0 / hit_rank if hit_rank else 0.0

    return RAGSearchResult(
        test_case_id=test_case.id,
        query=test_case.query,
        expected_category=test_case.expected_category,
        results=[
            {
                'question': r.get('question', '')[:50],
                'category': r.get('category', ''),
                'score': r.get('score', 0),
                'relevant': is_relevant_result(r, test_case)
            }
            for r in results[:3]
        ],
        recall_at_3=recall_at_3,
        mrr=mrr,
        latency_ms=latency_ms,
        hit_rank=hit_rank
    )


def run_rag_evaluation(
    test_cases: List[RAGTestCase],
    search_fn: Callable[[str, int], List[Dict]],
    config: Dict = None,
    verbose: bool = True
) -> RAGEvaluationReport:
    """
    RAG 평가 실행

    Args:
        test_cases: 테스트 케이스 리스트
        search_fn: 검색 함수
        config: 설정 정보
        verbose: 상세 출력 여부

    Returns:
        평가 리포트
    """
    results = []
    latencies = []

    for i, test_case in enumerate(test_cases):
        if verbose:
            print(f"[{i+1}/{len(test_cases)}] {test_case.expected_category}: {test_case.query[:40]}...")

        result = evaluate_single_query(test_case, search_fn)
        results.append(result)
        latencies.append(result.latency_ms)

        if verbose:
            status = "O" if result.recall_at_3 > 0 else "X"
            print(f"  [{status}] Recall@3={result.recall_at_3:.0f}, MRR={result.mrr:.2f}, {result.latency_ms:.0f}ms")
            if result.results:
                print(f"      Top1: {result.results[0].get('question', '')[:40]}... ({result.results[0].get('category', '')})")

    # 집계
    total = len(results)
    avg_recall = sum(r.recall_at_3 for r in results) / total if total > 0 else 0
    avg_mrr = sum(r.mrr for r in results) / total if total > 0 else 0
    avg_latency = sum(latencies) / total if total > 0 else 0

    # 지연 시간 백분위수
    sorted_latencies = sorted(latencies)
    p50_idx = int(len(sorted_latencies) * 0.5)
    p95_idx = int(len(sorted_latencies) * 0.95)
    p50_latency = sorted_latencies[p50_idx] if sorted_latencies else 0
    p95_latency = sorted_latencies[p95_idx] if sorted_latencies else 0

    # 카테고리별 집계
    by_category = {}
    categories = set(r.expected_category for r in results)
    for category in categories:
        cat_results = [r for r in results if r.expected_category == category]
        if cat_results:
            by_category[category] = {
                'total': len(cat_results),
                'recall_at_3': sum(r.recall_at_3 for r in cat_results) / len(cat_results) * 100,
                'mrr': sum(r.mrr for r in cat_results) / len(cat_results),
                'avg_latency_ms': sum(r.latency_ms for r in cat_results) / len(cat_results),
            }

    return RAGEvaluationReport(
        timestamp=datetime.now().isoformat(),
        total_queries=total,
        recall_at_3=avg_recall * 100,
        mrr=avg_mrr,
        avg_latency_ms=avg_latency,
        p50_latency_ms=p50_latency,
        p95_latency_ms=p95_latency,
        by_category=by_category,
        results=results,
        config=config or {}
    )


def print_rag_report(report: RAGEvaluationReport):
    """RAG 평가 리포트 출력"""
    print("\n" + "=" * 60)
    print("RAG 검색 품질 평가 결과")
    print("=" * 60)
    print(f"평가 시간: {report.timestamp}")
    print(f"총 쿼리: {report.total_queries}개")

    if report.config:
        print(f"\n설정:")
        for k, v in report.config.items():
            print(f"  {k}: {v}")

    print("\n=== 전체 성능 ===")
    recall_status = "O" if report.recall_at_3 >= 80 else "X"
    mrr_status = "O" if report.mrr >= 0.7 else "X"
    latency_status = "O" if report.avg_latency_ms < 500 else "X"

    print(f"[{recall_status}] Recall@3: {report.recall_at_3:.1f}% (목표: >= 80%)")
    print(f"[{mrr_status}] MRR: {report.mrr:.3f} (목표: >= 0.7)")
    print(f"[{latency_status}] 평균 지연: {report.avg_latency_ms:.0f}ms (목표: < 500ms)")
    print(f"    P50 지연: {report.p50_latency_ms:.0f}ms")
    print(f"    P95 지연: {report.p95_latency_ms:.0f}ms")

    print("\n=== 카테고리별 ===")
    for category, stats in sorted(report.by_category.items()):
        print(f"  {category}: Recall@3={stats['recall_at_3']:.0f}%, MRR={stats['mrr']:.2f}, {stats['avg_latency_ms']:.0f}ms (n={stats['total']})")


def save_rag_report(report: RAGEvaluationReport, output_path: str):
    """RAG 평가 리포트 저장"""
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


# =============================================================================
# BM25 토크나이저 실험
# =============================================================================

def run_bm25_tokenizer_experiment(verbose: bool = True) -> Dict:
    """
    BM25 토크나이저 실험

    비교 대상:
    1. 단순 공백 분리 (현재)
    2. MeCab 형태소 분석기

    Returns:
        실험 결과 딕셔너리
    """
    print("\n" + "=" * 60)
    print("BM25 토크나이저 실험")
    print("=" * 60)

    results = {}

    # 테스트 문장
    test_sentences = [
        "오늘 매출 얼마야?",
        "판매자별 상품 수 조회",
        "환불 요청 건 조회해줘",
        "결제번호로 주문 찾기",
    ]

    # 1. 단순 공백 분리
    print("\n1. 단순 공백 분리 (현재 방식)")
    simple_tokens = []
    for sent in test_sentences:
        tokens = sent.split()
        simple_tokens.append(tokens)
        if verbose:
            print(f"  '{sent}' -> {tokens}")

    results['simple_split'] = {
        'method': 'simple_split',
        'avg_tokens': sum(len(t) for t in simple_tokens) / len(simple_tokens),
        'samples': simple_tokens[:2]
    }

    # 2. MeCab 형태소 분석기 (설치 시)
    try:
        import MeCab

        print("\n2. MeCab 형태소 분석기")
        mecab = MeCab.Tagger()
        mecab_tokens = []

        for sent in test_sentences:
            # MeCab 파싱
            node = mecab.parseToNode(sent)
            tokens = []
            while node:
                if node.surface:
                    tokens.append(node.surface)
                node = node.next
            mecab_tokens.append(tokens)
            if verbose:
                print(f"  '{sent}' -> {tokens}")

        results['mecab'] = {
            'method': 'mecab',
            'avg_tokens': sum(len(t) for t in mecab_tokens) / len(mecab_tokens),
            'samples': mecab_tokens[:2]
        }

        # 비교
        print("\n토큰 수 비교:")
        print(f"  단순 분리: 평균 {results['simple_split']['avg_tokens']:.1f}개")
        print(f"  MeCab: 평균 {results['mecab']['avg_tokens']:.1f}개")

    except ImportError:
        print("\n2. MeCab 미설치 - 실험 스킵")
        print("   설치: pip install mecab-python3")
        results['mecab'] = {'error': 'MeCab not installed'}

    return results


def run_weight_experiment(verbose: bool = True) -> List[Dict]:
    """
    BM25/Vector 가중치 실험

    실험 범위: BM25 0.2 ~ 0.5 (0.1 단위)
    """
    print("\n" + "=" * 60)
    print("BM25/Vector 가중치 실험")
    print("=" * 60)

    try:
        from rag.vector_store import search_hybrid
    except ImportError as e:
        print(f"RAG 모듈 로드 실패: {e}")
        return []

    test_cases = create_test_cases()[:10]  # 10개만 사용
    weight_configs = [
        (0.2, 0.8),
        (0.3, 0.7),  # 현재 설정
        (0.4, 0.6),
        (0.5, 0.5),
    ]

    results = []

    for bm25_w, vector_w in weight_configs:
        print(f"\n가중치: BM25={bm25_w}, Vector={vector_w}")

        def search_fn(query: str, top_k: int) -> List[Dict]:
            return search_hybrid(
                query,
                top_k=top_k,
                bm25_weight=bm25_w,
                vector_weight=vector_w
            )

        report = run_rag_evaluation(
            test_cases, search_fn,
            config={'bm25_weight': bm25_w, 'vector_weight': vector_w},
            verbose=False
        )

        results.append({
            'bm25_weight': bm25_w,
            'vector_weight': vector_w,
            'recall_at_3': report.recall_at_3,
            'mrr': report.mrr,
            'avg_latency_ms': report.avg_latency_ms
        })

        if verbose:
            print(f"  Recall@3: {report.recall_at_3:.1f}%, MRR: {report.mrr:.3f}, Latency: {report.avg_latency_ms:.0f}ms")

    # 최적 가중치 찾기
    best = max(results, key=lambda x: x['recall_at_3'])
    print(f"\n최적 가중치: BM25={best['bm25_weight']}, Vector={best['vector_weight']}")
    print(f"  Recall@3: {best['recall_at_3']:.1f}%, MRR: {best['mrr']:.3f}")

    return results


# =============================================================================
# CLI
# =============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description='RAG 검색 품질 평가')
    parser.add_argument('--output', '-o', type=str, default='rag_eval_report.json',
                       help='리포트 출력 경로')
    parser.add_argument('--experiment', '-e', choices=['tokenizer', 'weight', 'all'],
                       help='실험 실행')
    parser.add_argument('--search-type', '-s',
                       choices=['vector', 'hybrid', 'hybrid_rerank'],
                       default='hybrid_rerank',
                       help='검색 타입')

    args = parser.parse_args()

    # 실험 모드
    if args.experiment:
        if args.experiment in ['tokenizer', 'all']:
            run_bm25_tokenizer_experiment()
        if args.experiment in ['weight', 'all']:
            run_weight_experiment()
        return

    # 프로젝트 루트 기준 경로
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    output_path = os.path.join(project_root, args.output)

    # 검색 함수 선택
    try:
        if args.search_type == 'vector':
            from rag.vector_store import search_similar
            search_fn = lambda q, k: search_similar(q, top_k=k)
            config = {'search_type': 'vector'}
        elif args.search_type == 'hybrid':
            from rag.vector_store import search_hybrid
            search_fn = lambda q, k: search_hybrid(q, top_k=k)
            config = {'search_type': 'hybrid', 'bm25_weight': 0.3, 'vector_weight': 0.7}
        else:
            from rag.reranker import search_hybrid_with_rerank
            search_fn = lambda q, k: search_hybrid_with_rerank(q, top_k=k)
            config = {'search_type': 'hybrid_rerank', 'bm25_weight': 0.3, 'vector_weight': 0.7}

        print(f"검색 타입: {args.search_type}")

    except ImportError as e:
        print(f"RAG 모듈 로드 실패: {e}")
        print("Mock 검색 함수 사용")

        def mock_search(query: str, top_k: int) -> List[Dict]:
            return [
                {'question': f'Mock result for: {query[:20]}', 'category': '매출', 'score': 0.8}
            ]

        search_fn = mock_search
        config = {'search_type': 'mock'}

    # 테스트 케이스 생성
    test_cases = create_test_cases()
    print(f"테스트 케이스: {len(test_cases)}개")
    print()

    # 평가 실행
    report = run_rag_evaluation(test_cases, search_fn, config=config, verbose=True)

    # 결과 출력
    print_rag_report(report)

    # 결과 저장
    save_rag_report(report, output_path)


if __name__ == '__main__':
    main()
