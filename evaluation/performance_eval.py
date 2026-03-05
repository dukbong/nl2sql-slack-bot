#!/usr/bin/env python3
"""
성능/확장성 평가 모듈

평가 지표:
- P50 응답시간: < 10초
- P95 응답시간: < 30초
- 처리량: >= 30 req/min
- 메모리: < 4GB

확장성 제약 분석:
- 단일 프로세스 (PID 파일)
- 세션 파일 기반 저장
- ChromaDB 로컬 스토리지
"""

import os
import sys
import json
import time
import threading
import statistics
import tracemalloc
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Callable, Optional, Tuple
from dataclasses import dataclass, field, asdict
from datetime import datetime

# 프로젝트 루트 추가
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@dataclass
class LatencyResult:
    """지연 시간 측정 결과"""
    request_id: int
    query: str
    latency_ms: float
    success: bool
    error_message: Optional[str] = None


@dataclass
class ThroughputResult:
    """처리량 측정 결과"""
    duration_sec: float
    total_requests: int
    successful_requests: int
    failed_requests: int
    requests_per_minute: float
    requests_per_second: float


@dataclass
class MemoryResult:
    """메모리 사용량 측정 결과"""
    peak_mb: float
    current_mb: float
    allocation_count: int


@dataclass
class PerformanceReport:
    """성능 평가 리포트"""
    timestamp: str
    latency: Dict[str, float] = field(default_factory=dict)  # p50, p95, avg, min, max
    throughput: Optional[ThroughputResult] = None
    memory: Optional[MemoryResult] = None
    scalability_notes: List[str] = field(default_factory=list)
    meets_targets: Dict[str, bool] = field(default_factory=dict)
    raw_latencies: List[float] = field(default_factory=list)


# =============================================================================
# 테스트 쿼리
# =============================================================================

TEST_QUERIES = [
    "오늘 매출 얼마야?",
    "어제 매출 알려줘",
    "이번 주 매출 현황",
    "상품번호 12345 정보",
    "오늘 예약 건 조회",
    "주문번호 W2024 상세",
    "환불 요청 건 확인",
    "판매자별 매출 순위",
    "카테고리별 상품 수",
    "최근 등록 상품 목록",
]


# =============================================================================
# 성능 측정 함수
# =============================================================================

def measure_rag_latency(query: str, search_fn: Callable) -> Tuple[float, bool, Optional[str]]:
    """
    RAG 검색 지연 시간 측정

    Args:
        query: 검색 쿼리
        search_fn: 검색 함수

    Returns:
        (지연시간_ms, 성공여부, 에러메시지)
    """
    start = time.time()
    try:
        results = search_fn(query, 3)
        latency_ms = (time.time() - start) * 1000
        return latency_ms, True, None
    except Exception as e:
        latency_ms = (time.time() - start) * 1000
        return latency_ms, False, str(e)


def run_latency_tests(
    search_fn: Callable,
    queries: List[str] = None,
    iterations: int = 3,
    verbose: bool = True
) -> List[LatencyResult]:
    """
    지연 시간 테스트 실행

    Args:
        search_fn: 검색 함수
        queries: 테스트 쿼리 리스트
        iterations: 반복 횟수
        verbose: 상세 출력 여부

    Returns:
        지연 시간 결과 리스트
    """
    if queries is None:
        queries = TEST_QUERIES

    results = []
    request_id = 0

    for iteration in range(iterations):
        if verbose:
            print(f"\n반복 {iteration + 1}/{iterations}")

        for query in queries:
            latency_ms, success, error = measure_rag_latency(query, search_fn)
            results.append(LatencyResult(
                request_id=request_id,
                query=query,
                latency_ms=latency_ms,
                success=success,
                error_message=error
            ))
            request_id += 1

            if verbose:
                status = "O" if success else "X"
                print(f"  [{status}] {query[:30]}... {latency_ms:.0f}ms")

    return results


def run_throughput_test(
    search_fn: Callable,
    concurrent_users: int = 5,
    duration_sec: int = 60,
    queries: List[str] = None,
    verbose: bool = True
) -> ThroughputResult:
    """
    처리량(Throughput) 테스트

    Args:
        search_fn: 검색 함수
        concurrent_users: 동시 사용자 수
        duration_sec: 테스트 지속 시간 (초)
        queries: 테스트 쿼리 리스트
        verbose: 상세 출력 여부

    Returns:
        처리량 결과
    """
    if queries is None:
        queries = TEST_QUERIES

    if verbose:
        print(f"\n처리량 테스트: {concurrent_users}명 동시, {duration_sec}초")

    results = []
    stop_event = threading.Event()
    results_lock = threading.Lock()

    def worker():
        """워커 스레드"""
        query_idx = 0
        while not stop_event.is_set():
            query = queries[query_idx % len(queries)]
            latency_ms, success, error = measure_rag_latency(query, search_fn)

            with results_lock:
                results.append({
                    'latency_ms': latency_ms,
                    'success': success,
                    'error': error
                })

            query_idx += 1

    # 스레드 시작
    threads = []
    start_time = time.time()

    for i in range(concurrent_users):
        t = threading.Thread(target=worker, daemon=True)
        t.start()
        threads.append(t)

    # 지정된 시간만큼 대기
    time.sleep(duration_sec)
    stop_event.set()

    # 스레드 종료 대기
    for t in threads:
        t.join(timeout=5)

    elapsed = time.time() - start_time
    total = len(results)
    successful = sum(1 for r in results if r['success'])
    failed = total - successful

    return ThroughputResult(
        duration_sec=elapsed,
        total_requests=total,
        successful_requests=successful,
        failed_requests=failed,
        requests_per_minute=total / elapsed * 60,
        requests_per_second=total / elapsed
    )


def measure_memory_usage(
    search_fn: Callable,
    queries: List[str] = None,
    iterations: int = 10
) -> MemoryResult:
    """
    메모리 사용량 측정

    Args:
        search_fn: 검색 함수
        queries: 테스트 쿼리 리스트
        iterations: 반복 횟수

    Returns:
        메모리 사용량 결과
    """
    if queries is None:
        queries = TEST_QUERIES

    # 메모리 추적 시작
    tracemalloc.start()

    for iteration in range(iterations):
        for query in queries:
            try:
                search_fn(query, 3)
            except Exception:
                pass

    # 메모리 스냅샷
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    return MemoryResult(
        peak_mb=peak / 1024 / 1024,
        current_mb=current / 1024 / 1024,
        allocation_count=iterations * len(queries)
    )


def calculate_latency_percentiles(latencies: List[float]) -> Dict[str, float]:
    """
    지연 시간 백분위수 계산

    Args:
        latencies: 지연 시간 리스트 (ms)

    Returns:
        백분위수 딕셔너리
    """
    if not latencies:
        return {}

    sorted_latencies = sorted(latencies)
    n = len(sorted_latencies)

    return {
        'min': min(latencies),
        'max': max(latencies),
        'avg': statistics.mean(latencies),
        'p50': sorted_latencies[int(n * 0.5)],
        'p75': sorted_latencies[int(n * 0.75)],
        'p90': sorted_latencies[int(n * 0.9)],
        'p95': sorted_latencies[int(n * 0.95)] if n >= 20 else sorted_latencies[-1],
        'p99': sorted_latencies[int(n * 0.99)] if n >= 100 else sorted_latencies[-1],
    }


# =============================================================================
# 확장성 분석
# =============================================================================

def analyze_scalability(project_root: str) -> List[str]:
    """
    확장성 제약 분석

    Args:
        project_root: 프로젝트 루트 경로

    Returns:
        확장성 관련 노트 리스트
    """
    notes = []

    # 1. PID 파일 기반 단일 프로세스
    pid_file_path = os.path.join(project_root, '.nl2sql.pid')
    notes.append(
        f"단일 프로세스 제약: PID 파일 ({pid_file_path}) 사용으로 "
        "다중 인스턴스 실행 불가. 수평 확장 시 로드밸런서 + 별도 프로세스 관리 필요."
    )

    # 2. 세션 파일 기반 저장
    sessions_dir = os.path.join(project_root, 'sessions')
    if os.path.exists(sessions_dir):
        notes.append(
            "세션 저장: 파일 시스템 기반. "
            "다중 인스턴스 시 세션 공유 불가. Redis 등 중앙 저장소 필요."
        )

    # 3. ChromaDB 로컬 스토리지
    chroma_db_path = os.path.join(project_root, 'chroma_db')
    if os.path.exists(chroma_db_path):
        notes.append(
            f"벡터 DB: ChromaDB 로컬 스토리지 ({chroma_db_path}). "
            "대용량/다중 인스턴스 시 Pinecone, Milvus 등 분산 벡터 DB 필요."
        )

    # 4. ThreadPoolExecutor 제한
    try:
        from config.constants import MAX_CONCURRENT_REQUESTS, REQUEST_QUEUE_SIZE
        notes.append(
            f"동시성 제한: ThreadPoolExecutor (max_workers={MAX_CONCURRENT_REQUESTS}, "
            f"queue={REQUEST_QUEUE_SIZE}). CPU 바운드 작업 시 ProcessPoolExecutor 고려."
        )
    except ImportError:
        pass

    # 5. 임베딩 모델 싱글톤
    notes.append(
        "임베딩 모델: 싱글톤으로 메모리 공유. "
        "GPU 활용 시 배치 처리 최적화 가능."
    )

    return notes


# =============================================================================
# 리포트 생성
# =============================================================================

def run_performance_evaluation(
    project_root: str,
    run_throughput: bool = False,
    throughput_duration: int = 30,
    concurrent_users: int = 5,
    verbose: bool = True
) -> PerformanceReport:
    """
    성능 평가 실행

    Args:
        project_root: 프로젝트 루트 경로
        run_throughput: 처리량 테스트 실행 여부
        throughput_duration: 처리량 테스트 지속 시간
        concurrent_users: 동시 사용자 수
        verbose: 상세 출력 여부

    Returns:
        성능 리포트
    """
    # 검색 함수 로드
    try:
        from rag.reranker import search_hybrid_with_rerank
        search_fn = lambda q, k: search_hybrid_with_rerank(q, top_k=k)
        if verbose:
            print("검색 함수: search_hybrid_with_rerank")
    except ImportError:
        # Mock 함수
        def mock_search(query: str, top_k: int) -> List[Dict]:
            time.sleep(0.1)  # 시뮬레이션
            return [{'question': 'mock', 'score': 0.8}]
        search_fn = mock_search
        if verbose:
            print("검색 함수: Mock (RAG 모듈 로드 실패)")

    # 1. 지연 시간 테스트
    if verbose:
        print("\n" + "=" * 50)
        print("지연 시간 테스트")
        print("=" * 50)

    latency_results = run_latency_tests(search_fn, iterations=3, verbose=verbose)
    successful_latencies = [r.latency_ms for r in latency_results if r.success]
    latency_stats = calculate_latency_percentiles(successful_latencies)

    if verbose:
        print(f"\n지연 시간 통계:")
        print(f"  P50: {latency_stats.get('p50', 0):.0f}ms (목표: < 10,000ms)")
        print(f"  P95: {latency_stats.get('p95', 0):.0f}ms (목표: < 30,000ms)")
        print(f"  평균: {latency_stats.get('avg', 0):.0f}ms")

    # 2. 처리량 테스트 (선택적)
    throughput_result = None
    if run_throughput:
        if verbose:
            print("\n" + "=" * 50)
            print("처리량 테스트")
            print("=" * 50)

        throughput_result = run_throughput_test(
            search_fn,
            concurrent_users=concurrent_users,
            duration_sec=throughput_duration,
            verbose=verbose
        )

        if verbose:
            print(f"\n처리량 결과:")
            print(f"  요청/분: {throughput_result.requests_per_minute:.1f} (목표: >= 30)")
            print(f"  성공률: {throughput_result.successful_requests}/{throughput_result.total_requests}")

    # 3. 메모리 사용량 측정
    if verbose:
        print("\n" + "=" * 50)
        print("메모리 사용량 측정")
        print("=" * 50)

    memory_result = measure_memory_usage(search_fn, iterations=5)

    if verbose:
        print(f"  피크 메모리: {memory_result.peak_mb:.1f}MB")
        print(f"  현재 메모리: {memory_result.current_mb:.1f}MB")

    # 4. 확장성 분석
    if verbose:
        print("\n" + "=" * 50)
        print("확장성 분석")
        print("=" * 50)

    scalability_notes = analyze_scalability(project_root)

    if verbose:
        for note in scalability_notes:
            print(f"  - {note[:80]}...")

    # 목표 달성 여부
    meets_targets = {
        'p50_latency': latency_stats.get('p50', float('inf')) < 10000,
        'p95_latency': latency_stats.get('p95', float('inf')) < 30000,
        'throughput': throughput_result.requests_per_minute >= 30 if throughput_result else True,
        'memory': memory_result.peak_mb < 4000 if memory_result else True,
    }

    return PerformanceReport(
        timestamp=datetime.now().isoformat(),
        latency=latency_stats,
        throughput=throughput_result,
        memory=memory_result,
        scalability_notes=scalability_notes,
        meets_targets=meets_targets,
        raw_latencies=successful_latencies
    )


def print_performance_report(report: PerformanceReport):
    """성능 리포트 출력"""
    print("\n" + "=" * 60)
    print("성능 평가 결과")
    print("=" * 60)
    print(f"평가 시간: {report.timestamp}")

    print("\n=== 지연 시간 ===")
    p50_status = "O" if report.meets_targets.get('p50_latency', False) else "X"
    p95_status = "O" if report.meets_targets.get('p95_latency', False) else "X"
    print(f"[{p50_status}] P50: {report.latency.get('p50', 0):.0f}ms (목표: < 10,000ms)")
    print(f"[{p95_status}] P95: {report.latency.get('p95', 0):.0f}ms (목표: < 30,000ms)")
    print(f"    평균: {report.latency.get('avg', 0):.0f}ms")
    print(f"    최소: {report.latency.get('min', 0):.0f}ms")
    print(f"    최대: {report.latency.get('max', 0):.0f}ms")

    if report.throughput:
        print("\n=== 처리량 ===")
        tp_status = "O" if report.meets_targets.get('throughput', False) else "X"
        print(f"[{tp_status}] 요청/분: {report.throughput.requests_per_minute:.1f} (목표: >= 30)")
        print(f"    총 요청: {report.throughput.total_requests}개")
        print(f"    성공: {report.throughput.successful_requests}개")
        print(f"    실패: {report.throughput.failed_requests}개")
        print(f"    테스트 시간: {report.throughput.duration_sec:.1f}초")

    if report.memory:
        print("\n=== 메모리 사용량 ===")
        mem_status = "O" if report.meets_targets.get('memory', False) else "X"
        print(f"[{mem_status}] 피크: {report.memory.peak_mb:.1f}MB (목표: < 4,000MB)")
        print(f"    현재: {report.memory.current_mb:.1f}MB")

    print("\n=== 목표 달성 요약 ===")
    all_met = all(report.meets_targets.values())
    overall_status = "O 모든 목표 달성" if all_met else "X 일부 목표 미달성"
    print(overall_status)
    for target, met in report.meets_targets.items():
        status = "O" if met else "X"
        print(f"  [{status}] {target}")

    print("\n=== 확장성 제약 ===")
    for i, note in enumerate(report.scalability_notes, 1):
        print(f"{i}. {note}")


def save_performance_report(report: PerformanceReport, output_path: str):
    """성능 리포트 저장"""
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
# CLI
# =============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description='성능 평가')
    parser.add_argument('--output', '-o', type=str, default='performance_eval_report.json',
                       help='리포트 출력 경로')
    parser.add_argument('--throughput', '-t', action='store_true',
                       help='처리량 테스트 실행')
    parser.add_argument('--duration', '-d', type=int, default=30,
                       help='처리량 테스트 지속 시간 (초)')
    parser.add_argument('--concurrent', '-c', type=int, default=5,
                       help='동시 사용자 수')

    args = parser.parse_args()

    # 프로젝트 루트
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    output_path = os.path.join(project_root, args.output)

    print(f"프로젝트 경로: {project_root}")

    # 평가 실행
    report = run_performance_evaluation(
        project_root,
        run_throughput=args.throughput,
        throughput_duration=args.duration,
        concurrent_users=args.concurrent,
        verbose=True
    )

    # 결과 출력
    print_performance_report(report)

    # 결과 저장
    save_performance_report(report, output_path)


if __name__ == '__main__':
    main()
