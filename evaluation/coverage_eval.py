#!/usr/bin/env python3
"""
테스트 커버리지 분석 모듈

분석 항목:
1. 현재 테스트 파일 목록 및 테스트 수
2. 코드 커버리지 측정 (pytest-cov)
3. 누락된 테스트 영역 식별
4. 개선 권장사항
"""

import os
import sys
import subprocess
import json
from typing import Dict, List, Optional
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path

# 프로젝트 루트 추가
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@dataclass
class TestFileInfo:
    """테스트 파일 정보"""
    file_name: str
    test_count: int
    test_names: List[str]
    target_module: str


@dataclass
class CoverageInfo:
    """코드 커버리지 정보"""
    file_path: str
    statements: int
    missed: int
    coverage_percent: float


@dataclass
class MissingTestArea:
    """누락된 테스트 영역"""
    area: str
    description: str
    priority: str  # critical, high, medium, low
    recommendation: str


@dataclass
class CoverageReport:
    """테스트 커버리지 리포트"""
    timestamp: str
    total_test_files: int
    total_tests: int
    test_files: List[TestFileInfo] = field(default_factory=list)
    coverage_data: List[CoverageInfo] = field(default_factory=list)
    overall_coverage: float = 0.0
    missing_areas: List[MissingTestArea] = field(default_factory=list)


# =============================================================================
# 테스트 파일 분석
# =============================================================================

def analyze_test_files(project_root: str) -> List[TestFileInfo]:
    """
    테스트 파일 분석

    Args:
        project_root: 프로젝트 루트 경로

    Returns:
        테스트 파일 정보 리스트
    """
    test_dir = Path(project_root) / 'tests'
    test_files = []

    if not test_dir.exists():
        return test_files

    for test_file in test_dir.glob('test_*.py'):
        content = test_file.read_text(encoding='utf-8')

        # 테스트 함수/메서드 추출
        import re
        test_funcs = re.findall(r'def (test_\w+)\(', content)

        # 대상 모듈 추측
        file_name = test_file.stem  # test_xxx
        target_module = file_name.replace('test_', '')

        test_files.append(TestFileInfo(
            file_name=test_file.name,
            test_count=len(test_funcs),
            test_names=test_funcs,
            target_module=target_module
        ))

    return test_files


def identify_missing_test_areas(
    project_root: str,
    test_files: List[TestFileInfo]
) -> List[MissingTestArea]:
    """
    누락된 테스트 영역 식별

    Args:
        project_root: 프로젝트 루트 경로
        test_files: 현재 테스트 파일 목록

    Returns:
        누락된 테스트 영역 리스트
    """
    missing = []

    # 테스트된 모듈 목록
    tested_modules = {tf.target_module for tf in test_files}

    # 1. E2E 통합 테스트 확인
    e2e_tests_exist = any('e2e' in tf.file_name.lower() or 'integration' in tf.file_name.lower()
                          for tf in test_files)
    if not e2e_tests_exist:
        missing.append(MissingTestArea(
            area='E2E Integration Tests',
            description='질문 → RAG 검색 → SQL 생성 → 실행 → 응답 전체 흐름 테스트 부재',
            priority='high',
            recommendation='tests/test_e2e_flow.py 생성하여 전체 파이프라인 테스트 추가'
        ))

    # 2. 동시성/Race Condition 테스트 확인
    concurrency_tests_exist = any('concurr' in tf.file_name.lower() or 'race' in tf.file_name.lower()
                                   for tf in test_files)
    if not concurrency_tests_exist:
        missing.append(MissingTestArea(
            area='Concurrency Tests',
            description='동시 요청 처리 및 Race Condition 테스트 부재',
            priority='medium',
            recommendation='tests/test_concurrency.py 생성하여 ThreadPoolExecutor, 락 관련 테스트 추가'
        ))

    # 3. 보안 필터 테스트 확인
    security_tests_exist = any('security' in tf.file_name.lower() or 'injection' in tf.file_name.lower()
                               for tf in test_files)
    if not security_tests_exist:
        missing.append(MissingTestArea(
            area='Security Filter Tests',
            description='SQL Injection, 프롬프트 인젝션 방어 테스트 부재',
            priority='critical',
            recommendation='tests/test_security.py 생성하여 악의적 입력 테스트 추가'
        ))

    # 4. 성능/부하 테스트 확인
    perf_tests_exist = any('perf' in tf.file_name.lower() or 'load' in tf.file_name.lower() or 'benchmark' in tf.file_name.lower()
                           for tf in test_files)
    if not perf_tests_exist:
        missing.append(MissingTestArea(
            area='Performance Tests',
            description='응답 시간, 처리량, 메모리 사용량 테스트 부재',
            priority='medium',
            recommendation='tests/test_performance.py 생성하여 성능 벤치마크 테스트 추가'
        ))

    # 5. 주요 모듈 테스트 커버리지 확인
    core_modules = ['slack_claude_bot', 'admin']

    for module in core_modules:
        if module not in tested_modules:
            missing.append(MissingTestArea(
                area=f'{module} Module Tests',
                description=f'{module} 모듈에 대한 단위 테스트 부재',
                priority='low',
                recommendation=f'tests/test_{module}.py 생성'
            ))

    # 6. 세션 관리 테스트 심화 확인
    session_test_exists = 'sessions' in tested_modules
    if session_test_exists:
        # sessions 테스트가 있으면 상세 내용 확인
        session_tf = next((tf for tf in test_files if tf.target_module == 'sessions'), None)
        if session_tf and session_tf.test_count < 5:
            missing.append(MissingTestArea(
                area='Session Management Extended Tests',
                description='세션 만료, 동시 세션 처리 등 엣지 케이스 테스트 부족',
                priority='low',
                recommendation='세션 TTL, 세션 충돌, 최대 히스토리 등 테스트 추가'
            ))

    # 7. RAG 캐시 테스트 확인
    cache_tests = any('cache' in tf.target_module for tf in test_files)
    if not cache_tests:
        missing.append(MissingTestArea(
            area='RAG Cache Tests',
            description='RAG 캐싱 로직 (warmup, 캐시 히트/미스) 테스트 부재',
            priority='low',
            recommendation='tests/test_cache.py 또는 test_vector_store.py에 캐시 테스트 추가'
        ))

    return missing


def run_pytest_coverage(project_root: str) -> Optional[Dict]:
    """
    pytest-cov 실행하여 커버리지 측정

    Args:
        project_root: 프로젝트 루트 경로

    Returns:
        커버리지 결과 딕셔너리 (또는 None)
    """
    try:
        # pytest-cov 실행 (JSON 리포트 생성)
        cov_file = Path(project_root) / 'coverage.json'

        result = subprocess.run(
            [sys.executable, '-m', 'pytest', 'tests/', '-v',
             f'--cov={project_root}', '--cov-report=json',
             f'--cov-report=json:{cov_file}',
             '--cov-report=term-missing',
             '-q'],
            cwd=project_root,
            capture_output=True,
            text=True,
            timeout=300
        )

        print(result.stdout)
        if result.stderr:
            print("STDERR:", result.stderr[:500])

        # JSON 리포트 파싱
        if cov_file.exists():
            with open(cov_file, 'r') as f:
                coverage_data = json.load(f)
            # 파일 삭제
            cov_file.unlink()
            return coverage_data

        return None

    except subprocess.TimeoutExpired:
        print("pytest 실행 타임아웃")
        return None
    except Exception as e:
        print(f"pytest 실행 실패: {e}")
        return None


def parse_coverage_data(coverage_json: Dict) -> List[CoverageInfo]:
    """
    pytest-cov JSON 리포트 파싱

    Args:
        coverage_json: coverage.json 내용

    Returns:
        CoverageInfo 리스트
    """
    coverage_list = []

    files = coverage_json.get('files', {})
    for file_path, data in files.items():
        # 테스트 파일 제외
        if '/tests/' in file_path or 'test_' in file_path:
            continue

        summary = data.get('summary', {})
        coverage_list.append(CoverageInfo(
            file_path=file_path,
            statements=summary.get('num_statements', 0),
            missed=summary.get('missing_lines', 0),
            coverage_percent=summary.get('percent_covered', 0)
        ))

    return coverage_list


# =============================================================================
# 리포트 생성
# =============================================================================

def run_coverage_evaluation(project_root: str, run_pytest: bool = False, verbose: bool = True) -> CoverageReport:
    """
    테스트 커버리지 평가 실행

    Args:
        project_root: 프로젝트 루트 경로
        run_pytest: pytest 실행 여부 (시간이 오래 걸릴 수 있음)
        verbose: 상세 출력 여부

    Returns:
        커버리지 리포트
    """
    # 1. 테스트 파일 분석
    if verbose:
        print("=== 테스트 파일 분석 ===")
    test_files = analyze_test_files(project_root)
    total_tests = sum(tf.test_count for tf in test_files)

    if verbose:
        print(f"테스트 파일: {len(test_files)}개")
        print(f"총 테스트: {total_tests}개")
        for tf in test_files:
            print(f"  {tf.file_name}: {tf.test_count}개 테스트")

    # 2. 누락 영역 식별
    if verbose:
        print("\n=== 누락된 테스트 영역 식별 ===")
    missing_areas = identify_missing_test_areas(project_root, test_files)

    if verbose:
        for area in missing_areas:
            print(f"[{area.priority.upper()}] {area.area}")
            print(f"  설명: {area.description}")
            print(f"  권장: {area.recommendation}")

    # 3. 커버리지 측정 (선택적)
    coverage_data = []
    overall_coverage = 0.0

    if run_pytest:
        if verbose:
            print("\n=== 코드 커버리지 측정 (pytest-cov) ===")
        coverage_json = run_pytest_coverage(project_root)

        if coverage_json:
            coverage_data = parse_coverage_data(coverage_json)
            totals = coverage_json.get('totals', {})
            overall_coverage = totals.get('percent_covered', 0)

            if verbose:
                print(f"전체 커버리지: {overall_coverage:.1f}%")
                # 낮은 커버리지 파일 출력
                low_coverage = [c for c in coverage_data if c.coverage_percent < 50]
                if low_coverage:
                    print("\n낮은 커버리지 파일 (< 50%):")
                    for c in sorted(low_coverage, key=lambda x: x.coverage_percent):
                        print(f"  {c.file_path}: {c.coverage_percent:.1f}%")

    return CoverageReport(
        timestamp=datetime.now().isoformat(),
        total_test_files=len(test_files),
        total_tests=total_tests,
        test_files=test_files,
        coverage_data=coverage_data,
        overall_coverage=overall_coverage,
        missing_areas=missing_areas
    )


def print_coverage_report(report: CoverageReport):
    """커버리지 리포트 출력"""
    print("\n" + "=" * 60)
    print("테스트 커버리지 분석 결과")
    print("=" * 60)
    print(f"분석 시간: {report.timestamp}")
    print(f"테스트 파일: {report.total_test_files}개")
    print(f"총 테스트: {report.total_tests}개")

    if report.overall_coverage > 0:
        print(f"코드 커버리지: {report.overall_coverage:.1f}%")

    print("\n=== 테스트 파일별 현황 ===")
    for tf in sorted(report.test_files, key=lambda x: -x.test_count):
        print(f"  {tf.file_name}: {tf.test_count}개 -> {tf.target_module}")

    print(f"\n=== 누락된 테스트 영역 ({len(report.missing_areas)}개) ===")
    priority_order = {'critical': 0, 'high': 1, 'medium': 2, 'low': 3}
    for area in sorted(report.missing_areas, key=lambda x: priority_order.get(x.priority, 99)):
        print(f"\n[{area.priority.upper()}] {area.area}")
        print(f"  설명: {area.description}")
        print(f"  권장: {area.recommendation}")


def save_coverage_report(report: CoverageReport, output_path: str):
    """커버리지 리포트 저장"""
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

    parser = argparse.ArgumentParser(description='테스트 커버리지 분석')
    parser.add_argument('--output', '-o', type=str, default='coverage_eval_report.json',
                       help='리포트 출력 경로')
    parser.add_argument('--run-pytest', '-p', action='store_true',
                       help='pytest-cov 실행 (시간 소요)')

    args = parser.parse_args()

    # 프로젝트 루트
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    output_path = os.path.join(project_root, args.output)

    print(f"프로젝트 경로: {project_root}")

    # 평가 실행
    report = run_coverage_evaluation(project_root, run_pytest=args.run_pytest, verbose=True)

    # 결과 출력
    print_coverage_report(report)

    # 결과 저장
    save_coverage_report(report, output_path)


if __name__ == '__main__':
    main()
