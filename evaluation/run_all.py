#!/usr/bin/env python3
"""
NL2SQL Bot 종합 평가 실행 스크립트

모든 평가 모듈을 실행하고 통합 리포트를 생성합니다.

사용법:
    python -m evaluation.run_all              # 전체 평가 (빠른 모드)
    python -m evaluation.run_all --full       # 전체 평가 (상세 모드, 처리량 테스트 포함)
    python -m evaluation.run_all --rag        # RAG 평가만
    python -m evaluation.run_all --security   # 보안 평가만
"""

import os
import sys
import json
import argparse
from datetime import datetime
from typing import Dict, Any

# 프로젝트 루트 추가
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)


def run_nl2sql_evaluation(verbose: bool = True, with_claude: bool = False) -> Dict[str, Any]:
    """NL2SQL 평가 실행

    Args:
        verbose: 상세 출력 여부
        with_claude: True면 RAG + Claude 사용, False면 RAG만 사용
    """
    print("\n" + "=" * 70)
    print("1. NL2SQL 변환 정확도 평가")
    print("=" * 70)

    try:
        from evaluation.nl2sql_eval import (
            load_test_cases_from_yaml,
            run_evaluation,
            create_sql_generator,
            mock_sql_generator
        )

        yaml_path = os.path.join(PROJECT_ROOT, '.claude/skills/mariadb-cli/queries.yaml')
        # Claude 사용시 샘플 수 줄임 (비용/시간 절약)
        samples = 2 if with_claude else 3
        test_cases = load_test_cases_from_yaml(yaml_path, samples_per_category=samples)

        # SQL 생성기 선택
        try:
            generate_fn = create_sql_generator(use_claude=with_claude)
            mode = "RAG + Claude" if with_claude else "RAG만"
            print(f"{mode} SQL 생성기 사용")
        except Exception as e:
            print(f"SQL 생성기 초기화 실패: {e}, Mock 사용")
            generate_fn = mock_sql_generator

        report = run_evaluation(test_cases, generate_fn, verbose=verbose)

        return {
            'total_tests': report.total_tests,
            'syntax_validity_rate': report.syntax_validity_rate,
            'execution_accuracy_rate': report.execution_accuracy_rate,
            'by_difficulty': report.by_difficulty,
            'average_latency_ms': report.average_latency_ms,
            'mode': 'rag_claude' if with_claude else 'rag_only'
        }

    except Exception as e:
        print(f"NL2SQL 평가 실패: {e}")
        return {'error': str(e)}


def run_rag_evaluation(verbose: bool = True) -> Dict[str, Any]:
    """RAG 검색 품질 평가 실행"""
    print("\n" + "=" * 70)
    print("2. RAG 검색 품질 평가")
    print("=" * 70)

    try:
        from evaluation.rag_eval import (
            create_test_cases,
            run_rag_evaluation as _run_rag_eval
        )

        test_cases = create_test_cases()

        # 검색 함수 로드
        try:
            from rag.reranker import search_hybrid_with_rerank
            search_fn = lambda q, k: search_hybrid_with_rerank(q, top_k=k)
            config = {'search_type': 'hybrid_rerank'}
            print("Hybrid + Rerank 검색 사용")
        except ImportError:
            def mock_search(query: str, top_k: int):
                return [{'question': 'mock', 'category': '매출', 'score': 0.8}]
            search_fn = mock_search
            config = {'search_type': 'mock'}
            print("Mock 검색 사용")

        report = _run_rag_eval(test_cases, search_fn, config=config, verbose=verbose)

        return {
            'total_queries': report.total_queries,
            'recall_at_3': report.recall_at_3,
            'mrr': report.mrr,
            'avg_latency_ms': report.avg_latency_ms,
            'p95_latency_ms': report.p95_latency_ms,
            'by_category': report.by_category
        }

    except Exception as e:
        print(f"RAG 평가 실패: {e}")
        return {'error': str(e)}


def run_security_evaluation(verbose: bool = True) -> Dict[str, Any]:
    """보안 취약점 점검 실행"""
    print("\n" + "=" * 70)
    print("3. 보안 취약점 점검")
    print("=" * 70)

    try:
        from evaluation.security_eval import run_security_evaluation as _run_security_eval

        report = _run_security_eval(PROJECT_ROOT, verbose=verbose)

        return {
            'total_findings': report.total_findings,
            'by_severity': report.by_severity,
            'by_category': report.by_category,
            'sql_injection_test_pass_rate': report.code_review_summary.get('sql_injection_tests', {}).get('pass_rate', 0),
            'mitigated_count': report.code_review_summary.get('mitigated_count', 0),
            'open_count': report.code_review_summary.get('open_count', 0)
        }

    except Exception as e:
        print(f"보안 평가 실패: {e}")
        return {'error': str(e)}


def run_coverage_evaluation(verbose: bool = True) -> Dict[str, Any]:
    """테스트 커버리지 분석 실행"""
    print("\n" + "=" * 70)
    print("4. 테스트 커버리지 분석")
    print("=" * 70)

    try:
        from evaluation.coverage_eval import run_coverage_evaluation as _run_coverage_eval

        report = _run_coverage_eval(PROJECT_ROOT, run_pytest=False, verbose=verbose)

        return {
            'total_test_files': report.total_test_files,
            'total_tests': report.total_tests,
            'missing_areas': [
                {
                    'area': m.area,
                    'priority': m.priority,
                    'description': m.description
                }
                for m in report.missing_areas
            ]
        }

    except Exception as e:
        print(f"커버리지 분석 실패: {e}")
        return {'error': str(e)}


def run_performance_evaluation(run_throughput: bool = False, verbose: bool = True) -> Dict[str, Any]:
    """성능 평가 실행"""
    print("\n" + "=" * 70)
    print("5. 성능/확장성 평가")
    print("=" * 70)

    try:
        from evaluation.performance_eval import run_performance_evaluation as _run_perf_eval

        report = _run_perf_eval(
            PROJECT_ROOT,
            run_throughput=run_throughput,
            throughput_duration=30,
            concurrent_users=5,
            verbose=verbose
        )

        result = {
            'latency': report.latency,
            'meets_targets': report.meets_targets,
            'scalability_notes': report.scalability_notes[:3]  # 상위 3개
        }

        if report.throughput:
            result['throughput'] = {
                'requests_per_minute': report.throughput.requests_per_minute,
                'success_rate': report.throughput.successful_requests / report.throughput.total_requests * 100 if report.throughput.total_requests > 0 else 0
            }

        if report.memory:
            result['memory'] = {
                'peak_mb': report.memory.peak_mb,
                'current_mb': report.memory.current_mb
            }

        return result

    except Exception as e:
        print(f"성능 평가 실패: {e}")
        return {'error': str(e)}


def generate_summary_report(results: Dict[str, Any]) -> None:
    """통합 요약 리포트 출력"""
    print("\n")
    print("=" * 70)
    print("📊 NL2SQL Bot 종합 평가 요약 리포트")
    print("=" * 70)
    print(f"평가 시간: {results['timestamp']}")

    # 1. NL2SQL 정확도
    print("\n🎯 1. NL2SQL 변환 정확도")
    nl2sql = results.get('nl2sql', {})
    if 'error' in nl2sql:
        print(f"   ❌ 평가 실패: {nl2sql['error']}")
    else:
        syntax = nl2sql.get('syntax_validity_rate', 0)
        exec_acc = nl2sql.get('execution_accuracy_rate', 0)
        syntax_status = "✅" if syntax >= 95 else "⚠️"
        exec_status = "✅" if exec_acc >= 75 else "⚠️"
        print(f"   {syntax_status} Syntax Validity: {syntax:.1f}% (목표: >= 95%)")
        print(f"   {exec_status} Execution Accuracy: {exec_acc:.1f}% (목표: >= 75%)")

    # 2. RAG 검색 품질
    print("\n🔍 2. RAG 검색 품질")
    rag = results.get('rag', {})
    if 'error' in rag:
        print(f"   ❌ 평가 실패: {rag['error']}")
    else:
        recall = rag.get('recall_at_3', 0)
        mrr = rag.get('mrr', 0)
        latency = rag.get('avg_latency_ms', 0)
        recall_status = "✅" if recall >= 80 else "⚠️"
        mrr_status = "✅" if mrr >= 0.7 else "⚠️"
        latency_status = "✅" if latency < 500 else "⚠️"
        print(f"   {recall_status} Recall@3: {recall:.1f}% (목표: >= 80%)")
        print(f"   {mrr_status} MRR: {mrr:.3f} (목표: >= 0.7)")
        print(f"   {latency_status} 평균 지연: {latency:.0f}ms (목표: < 500ms)")

    # 3. 보안 취약점
    print("\n🔒 3. 보안 취약점 점검")
    security = results.get('security', {})
    if 'error' in security:
        print(f"   ❌ 평가 실패: {security['error']}")
    else:
        open_count = security.get('open_count', 0)
        mitigated = security.get('mitigated_count', 0)
        sql_pass = security.get('sql_injection_test_pass_rate', 0)
        open_status = "✅" if open_count == 0 else "⚠️"
        sql_status = "✅" if sql_pass >= 80 else "⚠️"
        print(f"   {open_status} 미해결 취약점: {open_count}개")
        print(f"   ✅ 완화된 항목: {mitigated}개")
        print(f"   {sql_status} SQL Injection 테스트: {sql_pass:.0f}% 통과")

    # 4. 테스트 커버리지
    print("\n🧪 4. 테스트 커버리지")
    coverage = results.get('coverage', {})
    if 'error' in coverage:
        print(f"   ❌ 평가 실패: {coverage['error']}")
    else:
        tests = coverage.get('total_tests', 0)
        files = coverage.get('total_test_files', 0)
        missing = coverage.get('missing_areas', [])
        print(f"   📁 테스트 파일: {files}개")
        print(f"   🧪 총 테스트: {tests}개")
        print(f"   ⚠️ 누락 영역: {len(missing)}개")
        for m in missing[:3]:
            print(f"      - [{m['priority'].upper()}] {m['area']}")

    # 5. 성능/확장성
    print("\n⚡ 5. 성능/확장성")
    perf = results.get('performance', {})
    if 'error' in perf:
        print(f"   ❌ 평가 실패: {perf['error']}")
    else:
        latency = perf.get('latency', {})
        targets = perf.get('meets_targets', {})
        p50 = latency.get('p50', 0)
        p95 = latency.get('p95', 0)
        p50_status = "✅" if targets.get('p50_latency', False) else "⚠️"
        p95_status = "✅" if targets.get('p95_latency', False) else "⚠️"
        print(f"   {p50_status} P50 지연: {p50:.0f}ms (목표: < 10,000ms)")
        print(f"   {p95_status} P95 지연: {p95:.0f}ms (목표: < 30,000ms)")

        if 'throughput' in perf:
            tp = perf['throughput']
            tp_status = "✅" if targets.get('throughput', False) else "⚠️"
            print(f"   {tp_status} 처리량: {tp['requests_per_minute']:.1f} req/min (목표: >= 30)")

    # 전체 평가
    print("\n" + "=" * 70)
    print("📋 전체 평가 요약")
    print("=" * 70)

    all_passed = True
    issues = []

    # NL2SQL
    if 'error' not in nl2sql:
        if nl2sql.get('execution_accuracy_rate', 0) < 75:
            all_passed = False
            issues.append("NL2SQL 실행 정확도 미달")

    # RAG
    if 'error' not in rag:
        if rag.get('recall_at_3', 0) < 80:
            all_passed = False
            issues.append("RAG Recall@3 미달")

    # Security
    if 'error' not in security:
        if security.get('open_count', 0) > 0:
            # Critical/High만 카운트
            by_sev = security.get('by_severity', {})
            critical_high = by_sev.get('critical', 0) + by_sev.get('high', 0)
            if critical_high > 0:
                all_passed = False
                issues.append(f"Critical/High 보안 취약점 {critical_high}개")

    # Coverage
    if 'error' not in coverage:
        missing = coverage.get('missing_areas', [])
        critical_missing = [m for m in missing if m['priority'] in ['critical', 'high']]
        if critical_missing:
            issues.append(f"Critical/High 테스트 누락 {len(critical_missing)}개")

    # Performance
    if 'error' not in perf:
        if not perf.get('meets_targets', {}).get('p95_latency', True):
            issues.append("P95 응답 시간 미달")

    if all_passed and not issues:
        print("✅ 모든 평가 항목 통과")
    else:
        print("⚠️ 개선 필요 항목:")
        for issue in issues:
            print(f"   - {issue}")

    print("\n권장 개선 우선순위:")
    print("1. 보안 취약점 해결 (Critical/High)")
    print("2. 누락된 테스트 추가 (E2E, Security)")
    print("3. RAG 검색 품질 개선 (BM25 토크나이저)")
    print("4. 성능 최적화 (필요시)")


def main():
    parser = argparse.ArgumentParser(
        description='NL2SQL Bot 종합 평가 실행',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
예시:
  python -m evaluation.run_all              # 빠른 평가 (기본)
  python -m evaluation.run_all --full       # 전체 평가 (처리량 테스트 포함)
  python -m evaluation.run_all --rag        # RAG 평가만
  python -m evaluation.run_all --security   # 보안 평가만
  python -m evaluation.run_all --output report.json  # 결과 파일 지정
        """
    )
    parser.add_argument('--output', '-o', type=str, default='evaluation_report.json',
                       help='리포트 출력 경로')
    parser.add_argument('--full', '-f', action='store_true',
                       help='전체 평가 (처리량 테스트 포함)')
    parser.add_argument('--nl2sql', action='store_true',
                       help='NL2SQL 평가만')
    parser.add_argument('--rag', action='store_true',
                       help='RAG 평가만')
    parser.add_argument('--security', action='store_true',
                       help='보안 평가만')
    parser.add_argument('--coverage', action='store_true',
                       help='커버리지 분석만')
    parser.add_argument('--performance', action='store_true',
                       help='성능 평가만')
    parser.add_argument('--with-claude', action='store_true',
                       help='NL2SQL 평가시 Claude CLI 포함 (느림, 정확)')
    parser.add_argument('--quiet', '-q', action='store_true',
                       help='최소 출력')

    args = parser.parse_args()

    # 선택적 평가 여부
    specific_eval = any([args.nl2sql, args.rag, args.security, args.coverage, args.performance])

    print("=" * 70)
    print("NL2SQL Bot 종합 평가")
    print("=" * 70)
    print(f"프로젝트 경로: {PROJECT_ROOT}")
    print(f"출력 파일: {args.output}")
    print(f"모드: {'전체 (Full)' if args.full else '빠른 (Quick)'}")
    if getattr(args, 'with_claude', False):
        print(f"NL2SQL: RAG + Claude (정확도 측정)")

    results = {
        'timestamp': datetime.now().isoformat(),
        'project_root': PROJECT_ROOT,
        'mode': 'full' if args.full else 'quick'
    }

    verbose = not args.quiet

    # 평가 실행
    if not specific_eval or args.nl2sql:
        results['nl2sql'] = run_nl2sql_evaluation(
            verbose=verbose,
            with_claude=getattr(args, 'with_claude', False)
        )

    if not specific_eval or args.rag:
        results['rag'] = run_rag_evaluation(verbose=verbose)

    if not specific_eval or args.security:
        results['security'] = run_security_evaluation(verbose=verbose)

    if not specific_eval or args.coverage:
        results['coverage'] = run_coverage_evaluation(verbose=verbose)

    if not specific_eval or args.performance:
        results['performance'] = run_performance_evaluation(
            run_throughput=args.full,
            verbose=verbose
        )

    # 요약 리포트
    if not specific_eval:
        generate_summary_report(results)

    # 결과 저장
    output_path = os.path.join(PROJECT_ROOT, args.output)
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print(f"\n📄 상세 리포트 저장: {output_path}")


if __name__ == '__main__':
    main()
