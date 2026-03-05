#!/usr/bin/env python3
"""
NL2SQL 변환 정확도 평가 모듈

queries.yaml에서 테스트 케이스를 추출하고
SQL 생성 정확도를 측정합니다.

평가 기준:
- Execution Accuracy: SQL 실행 결과가 정답과 일치
- Syntax Validity: 문법적으로 올바른 SQL
- Semantic Equivalence: 다른 SQL이지만 동일 결과

난이도별 목표:
- Easy (단일 테이블, 1-2 조건): 90%
- Medium (JOIN 1-2개, 집계): 75%
- Hard (복합 JOIN, 서브쿼리): 60%
"""

import os
import sys
import yaml
import json
import re
import time
import logging
import subprocess
from typing import Dict, List, Tuple, Optional, Callable
from dataclasses import dataclass, field, asdict
from datetime import datetime

# 프로젝트 루트 추가
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

logger = logging.getLogger('nl2sql.evaluation')


@dataclass
class TestCase:
    """NL2SQL 테스트 케이스"""
    id: str
    question: str
    expected_sql: str
    category: str
    tables: List[str]
    difficulty: str  # easy, medium, hard
    keywords: List[str] = field(default_factory=list)
    parameters: Dict[str, str] = field(default_factory=dict)


@dataclass
class EvaluationResult:
    """개별 테스트 결과"""
    test_case_id: str
    question: str
    expected_sql: str
    generated_sql: str
    syntax_valid: bool
    execution_match: bool
    semantic_equivalent: bool
    difficulty: str
    category: str
    error_message: Optional[str] = None
    latency_ms: float = 0.0


@dataclass
class EvaluationReport:
    """전체 평가 리포트"""
    timestamp: str
    total_tests: int
    syntax_validity_rate: float
    execution_accuracy_rate: float
    semantic_equivalence_rate: float
    by_difficulty: Dict[str, Dict[str, float]] = field(default_factory=dict)
    by_category: Dict[str, Dict[str, float]] = field(default_factory=dict)
    results: List[EvaluationResult] = field(default_factory=list)
    average_latency_ms: float = 0.0


def classify_difficulty(sql: str, tables: List[str]) -> str:
    """
    SQL 복잡도 기반 난이도 분류

    - Easy: 단일 테이블, 1-2 조건
    - Medium: JOIN 1-2개, 집계 함수
    - Hard: 복합 JOIN, 서브쿼리, CASE 문
    """
    sql_upper = sql.upper()

    # JOIN 수 카운트
    join_count = len(re.findall(r'\bJOIN\b', sql_upper))

    # 서브쿼리 여부
    has_subquery = 'SELECT' in sql_upper.split('FROM', 1)[-1] if 'FROM' in sql_upper else False

    # CASE 문 여부
    has_case = 'CASE' in sql_upper

    # 집계 함수 여부
    has_aggregation = any(func in sql_upper for func in ['SUM(', 'COUNT(', 'AVG(', 'MAX(', 'MIN(', 'GROUP BY'])

    # 조건 수 카운트
    condition_count = sql_upper.count(' AND ') + sql_upper.count(' OR ')

    # 테이블 수
    table_count = len(tables) if tables else 1

    # 난이도 결정
    if has_subquery or join_count >= 3 or has_case:
        return 'hard'
    elif join_count >= 1 or has_aggregation or condition_count >= 2:
        return 'medium'
    else:
        return 'easy'


def load_test_cases_from_yaml(
    yaml_path: str,
    samples_per_category: int = 5
) -> List[TestCase]:
    """
    queries.yaml에서 테스트 케이스 추출

    Args:
        yaml_path: queries.yaml 경로
        samples_per_category: 카테고리당 샘플 수

    Returns:
        테스트 케이스 리스트
    """
    with open(yaml_path, 'r', encoding='utf-8') as f:
        queries = yaml.safe_load(f)

    # 카테고리별 그룹화
    by_category: Dict[str, List[dict]] = {}
    for q in queries:
        if not isinstance(q, dict):
            continue
        category = q.get('category', '기타')
        if category not in by_category:
            by_category[category] = []
        by_category[category].append(q)

    test_cases = []
    case_id = 0

    for category, items in by_category.items():
        # 각 카테고리에서 샘플 추출 (파라미터화 된 쿼리 제외)
        non_parameterized = [
            item for item in items
            if '{{' not in item.get('query', '')
        ]

        # 파라미터화된 쿼리도 일부 포함 (테스트용)
        parameterized = [
            item for item in items
            if '{{' in item.get('query', '')
        ][:2]  # 최대 2개

        samples = non_parameterized[:samples_per_category] + parameterized

        for item in samples:
            question_raw = item.get('question', '')
            # 질문에서 메타데이터 제거 (첫 줄만)
            question = question_raw.split('\n')[0].strip()

            sql = item.get('query', '').strip()
            tables = item.get('tables', [])

            # 난이도 분류
            difficulty = classify_difficulty(sql, tables)

            # 키워드 추출 (질문에서)
            keywords_match = re.search(r'\[키워드: ([^\]]+)\]', question_raw)
            keywords = keywords_match.group(1).split(', ') if keywords_match else []

            # 파라미터 추출
            params = {}
            param_matches = re.findall(r'\{\{(\w+)\}\}', sql)
            for param in param_matches:
                params[param] = f'TEST_{param.upper()}'

            test_cases.append(TestCase(
                id=f'tc_{case_id:04d}',
                question=question,
                expected_sql=sql,
                category=category,
                tables=tables,
                difficulty=difficulty,
                keywords=keywords,
                parameters=params
            ))
            case_id += 1

    logger.info(f"테스트 케이스 {len(test_cases)}개 로드 (카테고리 {len(by_category)}개)")
    return test_cases


def load_golden_set(golden_path: str) -> List[TestCase]:
    """
    Golden Set (Ground Truth) 데이터셋 로드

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

        # Golden Set 형식 파싱
        test_id = item.get('id', f'golden_{len(test_cases):03d}')
        question = item.get('question', '').strip()
        expected_sql = item.get('expected_sql', '').strip()
        category = item.get('category', '기타')
        difficulty = item.get('difficulty', 'medium')
        tables = item.get('tables', [])
        parameters = item.get('parameters', {})

        # 파라미터화된 질문 처리
        if parameters:
            for param_name, param_value in parameters.items():
                question = question.replace(f'{{{{{param_name}}}}}', str(param_value))

        # 키워드 추출 (질문에서)
        keywords_match = re.search(r'\[키워드: ([^\]]+)\]', question)
        keywords = keywords_match.group(1).split(', ') if keywords_match else []

        test_cases.append(TestCase(
            id=test_id,
            question=question,
            expected_sql=expected_sql,
            category=category,
            tables=tables,
            difficulty=difficulty,
            keywords=keywords,
            parameters=parameters
        ))

    logger.info(f"Golden Set {len(test_cases)}개 로드")
    return test_cases


def validate_sql_syntax(sql: str) -> Tuple[bool, Optional[str]]:
    """
    SQL 문법 및 보안 검증

    1. 기본 문법 검증 (괄호, 따옴표 매칭)
    2. 보안 검증 (위험한 함수/구문 차단)

    Returns:
        (유효 여부, 에러 메시지)
    """
    sql_stripped = sql.strip()

    # 빈 쿼리
    if not sql_stripped:
        return False, "Empty SQL"

    sql_upper = sql_stripped.upper()

    # SELECT 문으로 시작 (WITH CTE 지원)
    if not (sql_upper.startswith('SELECT') or sql_upper.startswith('WITH')):
        return False, "Must start with SELECT or WITH"

    # FROM 절 존재
    if 'FROM' not in sql_upper:
        return False, "Missing FROM clause"

    # 괄호 매칭
    if sql_stripped.count('(') != sql_stripped.count(')'):
        return False, "Unmatched parentheses"

    # 따옴표 매칭
    if sql_stripped.count("'") % 2 != 0:
        return False, "Unmatched quotes"

    # 보안 검증 (config/sql_security.py 사용)
    try:
        from config.sql_security import quick_security_check
        is_safe, security_error = quick_security_check(sql_stripped)
        if not is_safe:
            return False, security_error
    except ImportError:
        # 폴백: 기본 키워드 검사
        dangerous_keywords = ['DROP', 'DELETE', 'UPDATE', 'INSERT', 'ALTER', 'CREATE', 'TRUNCATE']
        for keyword in dangerous_keywords:
            if re.search(rf'\b{keyword}\b', sql_upper):
                return False, f"Dangerous keyword: {keyword}"

    return True, None


def check_semantic_equivalence(sql1: str, sql2: str) -> bool:
    """
    두 SQL의 의미적 동등성 체크 (간단한 정규화 기반)

    실제로는 DB 실행 결과 비교가 필요하지만,
    여기서는 정규화된 SQL 비교로 대체
    """
    def normalize_sql(sql: str) -> str:
        """SQL 정규화"""
        # 소문자 변환
        sql = sql.lower()
        # 연속 공백 제거
        sql = re.sub(r'\s+', ' ', sql)
        # 불필요한 공백 제거
        sql = re.sub(r'\s*([,()=<>])\s*', r'\1', sql)
        # 앨리어스 제거 (AS xxx)
        sql = re.sub(r'\s+as\s+[\'"`]?[\w가-힣]+[\'"`]?', '', sql)
        sql = re.sub(r'\s+as\s+\w+', '', sql)
        # 따옴표 통일
        sql = sql.replace('"', "'")
        return sql.strip()

    return normalize_sql(sql1) == normalize_sql(sql2)


def extract_sql_from_response(response: str) -> Optional[str]:
    """
    Claude 응답에서 SQL 추출
    """
    # 코드 블록 내 SQL
    code_block = re.search(r'```(?:sql)?\s*(SELECT.*?)```', response, re.DOTALL | re.IGNORECASE)
    if code_block:
        return code_block.group(1).strip()

    # SELECT로 시작하는 문장
    select_match = re.search(r'(SELECT\s+.*?;)', response, re.DOTALL | re.IGNORECASE)
    if select_match:
        return select_match.group(1).strip()

    # SELECT로 시작하는 라인들
    lines = []
    in_sql = False
    for line in response.split('\n'):
        line_upper = line.strip().upper()
        if line_upper.startswith('SELECT'):
            in_sql = True
        if in_sql:
            lines.append(line)
            if ';' in line or (not line.strip()):
                break

    if lines:
        return '\n'.join(lines).strip().rstrip(';')

    return None


def evaluate_test_case(
    test_case: TestCase,
    generate_sql_fn,
    timeout_sec: int = 60
) -> EvaluationResult:
    """
    단일 테스트 케이스 평가

    Args:
        test_case: 테스트 케이스
        generate_sql_fn: SQL 생성 함수 (question -> sql)
        timeout_sec: 타임아웃 (초)

    Returns:
        평가 결과
    """
    start_time = time.time()

    try:
        # SQL 생성
        response = generate_sql_fn(test_case.question)
        generated_sql = extract_sql_from_response(response) or response

        # 문법 검증
        syntax_valid, syntax_error = validate_sql_syntax(generated_sql)

        # 의미적 동등성 (정규화 기반)
        semantic_equiv = check_semantic_equivalence(
            test_case.expected_sql,
            generated_sql
        ) if syntax_valid else False

        # 실행 정확도 (여기서는 semantic_equiv로 대체)
        # 실제 DB 연결이 있으면 실행 결과 비교
        execution_match = semantic_equiv

        latency_ms = (time.time() - start_time) * 1000

        return EvaluationResult(
            test_case_id=test_case.id,
            question=test_case.question,
            expected_sql=test_case.expected_sql,
            generated_sql=generated_sql,
            syntax_valid=syntax_valid,
            execution_match=execution_match,
            semantic_equivalent=semantic_equiv,
            difficulty=test_case.difficulty,
            category=test_case.category,
            error_message=syntax_error,
            latency_ms=latency_ms
        )

    except Exception as e:
        latency_ms = (time.time() - start_time) * 1000
        return EvaluationResult(
            test_case_id=test_case.id,
            question=test_case.question,
            expected_sql=test_case.expected_sql,
            generated_sql='',
            syntax_valid=False,
            execution_match=False,
            semantic_equivalent=False,
            difficulty=test_case.difficulty,
            category=test_case.category,
            error_message=str(e),
            latency_ms=latency_ms
        )


def run_evaluation(
    test_cases: List[TestCase],
    generate_sql_fn,
    verbose: bool = True
) -> EvaluationReport:
    """
    전체 평가 실행

    Args:
        test_cases: 테스트 케이스 리스트
        generate_sql_fn: SQL 생성 함수
        verbose: 상세 출력 여부

    Returns:
        평가 리포트
    """
    results = []

    for i, test_case in enumerate(test_cases):
        if verbose:
            print(f"[{i+1}/{len(test_cases)}] {test_case.category}: {test_case.question[:50]}...")

        result = evaluate_test_case(test_case, generate_sql_fn)
        results.append(result)

        if verbose:
            status = "O" if result.syntax_valid and result.execution_match else "X"
            print(f"  [{status}] syntax={result.syntax_valid}, match={result.execution_match}, {result.latency_ms:.0f}ms")

    # 집계
    total = len(results)
    syntax_valid_count = sum(1 for r in results if r.syntax_valid)
    execution_match_count = sum(1 for r in results if r.execution_match)
    semantic_equiv_count = sum(1 for r in results if r.semantic_equivalent)
    total_latency = sum(r.latency_ms for r in results)

    # 난이도별 집계
    by_difficulty = {}
    for difficulty in ['easy', 'medium', 'hard']:
        diff_results = [r for r in results if r.difficulty == difficulty]
        if diff_results:
            by_difficulty[difficulty] = {
                'total': len(diff_results),
                'syntax_validity': sum(1 for r in diff_results if r.syntax_valid) / len(diff_results) * 100,
                'execution_accuracy': sum(1 for r in diff_results if r.execution_match) / len(diff_results) * 100,
            }

    # 카테고리별 집계
    by_category = {}
    categories = set(r.category for r in results)
    for category in categories:
        cat_results = [r for r in results if r.category == category]
        if cat_results:
            by_category[category] = {
                'total': len(cat_results),
                'syntax_validity': sum(1 for r in cat_results if r.syntax_valid) / len(cat_results) * 100,
                'execution_accuracy': sum(1 for r in cat_results if r.execution_match) / len(cat_results) * 100,
            }

    return EvaluationReport(
        timestamp=datetime.now().isoformat(),
        total_tests=total,
        syntax_validity_rate=syntax_valid_count / total * 100 if total > 0 else 0,
        execution_accuracy_rate=execution_match_count / total * 100 if total > 0 else 0,
        semantic_equivalence_rate=semantic_equiv_count / total * 100 if total > 0 else 0,
        by_difficulty=by_difficulty,
        by_category=by_category,
        results=results,
        average_latency_ms=total_latency / total if total > 0 else 0
    )


def print_report(report: EvaluationReport):
    """평가 리포트 출력"""
    print("\n" + "=" * 60)
    print("NL2SQL 평가 결과")
    print("=" * 60)
    print(f"평가 시간: {report.timestamp}")
    print(f"총 테스트: {report.total_tests}개")
    print(f"평균 지연: {report.average_latency_ms:.0f}ms")
    print()

    print("=== 전체 정확도 ===")
    print(f"Syntax Validity: {report.syntax_validity_rate:.1f}% (목표: >= 95%)")
    print(f"Execution Accuracy: {report.execution_accuracy_rate:.1f}% (목표: >= 75%)")
    print(f"Semantic Equivalence: {report.semantic_equivalence_rate:.1f}%")
    print()

    print("=== 난이도별 ===")
    targets = {'easy': 90, 'medium': 75, 'hard': 60}
    for difficulty, stats in report.by_difficulty.items():
        target = targets.get(difficulty, 75)
        accuracy = stats['execution_accuracy']
        status = "O" if accuracy >= target else "X"
        print(f"[{status}] {difficulty.capitalize()}: {accuracy:.1f}% (목표: >= {target}%, n={stats['total']})")
    print()

    print("=== 카테고리별 ===")
    for category, stats in sorted(report.by_category.items()):
        print(f"  {category}: {stats['execution_accuracy']:.1f}% (n={stats['total']})")


def save_report(report: EvaluationReport, output_path: str):
    """평가 리포트를 JSON으로 저장"""
    # dataclass를 dict로 변환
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
# Mock SQL Generator (테스트용)
# =============================================================================

def mock_sql_generator(question: str) -> str:
    """
    테스트용 Mock SQL 생성기
    실제로는 RAG + Claude를 사용해야 함
    """
    # 간단한 패턴 매칭
    if '매출' in question and '오늘' in question:
        return """
        SELECT
            DATE(created_at) AS '날짜',
            COUNT(*) AS '주문건수',
            SUM(total_amount) AS '총매출'
        FROM orders
        WHERE DATE(created_at) = CURDATE()
            AND status = 'paid'
            AND refund_status != 'refunded';
        """
    elif '상품' in question and ('id' in question.lower() or '번호' in question):
        return """
        SELECT
            p.id,
            p.name AS '상품명'
        FROM products p
        WHERE p.id = {{product_id}};
        """
    else:
        return "SELECT 1 FROM dual;"


def rag_claude_sql_generator(question: str, timeout_sec: int = 120) -> str:
    """
    RAG + Claude 기반 SQL 생성 (실제 NL2SQL Bot 동작과 동일)

    1. RAG 검색으로 유사 예제 찾기
    2. 예제를 컨텍스트로 Claude에게 SQL 생성 요청
    3. Claude CLI 호출

    Args:
        question: 자연어 질문
        timeout_sec: Claude CLI 타임아웃 (초)

    Returns:
        생성된 SQL 쿼리
    """
    try:
        from rag.reranker import search_hybrid_with_rerank
        from rag.formatter import format_examples_for_prompt
    except ImportError as e:
        logger.error(f"RAG 모듈 로드 실패: {e}")
        return ''

    # 1. RAG 검색
    try:
        examples = search_hybrid_with_rerank(question, top_k=3)
        if not examples:
            logger.warning("RAG 검색 결과 없음")
            return ''
    except Exception as e:
        logger.error(f"RAG 검색 실패: {e}")
        return ''

    # 2. 프롬프트 구성
    rag_context = format_examples_for_prompt(examples)

    prompt = f"""당신은 MariaDB SQL 전문가입니다.

아래는 참고할 수 있는 유사 쿼리 예제입니다:

{rag_context}

사용자 질문: {question}

위 예제를 참고하여 사용자 질문에 맞는 SQL 쿼리를 작성하세요.
반드시 SELECT 문만 작성하고, 다른 설명 없이 SQL만 반환하세요.
파라미터가 필요하면 {{{{param_name}}}} 형식으로 표시하세요.
"""

    # 3. Claude CLI 호출
    try:
        result = subprocess.run(
            ['claude', '-p', prompt, '--model', 'sonnet'],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            cwd=PROJECT_ROOT
        )

        if result.returncode != 0:
            logger.error(f"Claude CLI 오류: {result.stderr}")
            return ''

        return result.stdout.strip()

    except subprocess.TimeoutExpired:
        logger.error(f"Claude CLI 타임아웃 ({timeout_sec}초)")
        return ''
    except FileNotFoundError:
        logger.error("Claude CLI를 찾을 수 없습니다. 'claude' 명령이 PATH에 있는지 확인하세요.")
        return ''
    except Exception as e:
        logger.error(f"Claude CLI 호출 실패: {e}")
        return ''


def create_sql_generator(use_claude: bool = False) -> Callable[[str], str]:
    """
    SQL 생성 함수 팩토리

    Args:
        use_claude: True면 RAG+Claude, False면 RAG만

    Returns:
        SQL 생성 함수
    """
    if use_claude:
        logger.info("RAG + Claude SQL 생성기 사용")
        return rag_claude_sql_generator
    else:
        # RAG만 사용 (Claude 미호출)
        try:
            from rag.reranker import search_hybrid_with_rerank

            def rag_only_generator(question: str) -> str:
                """RAG 기반 SQL 생성 (가장 유사한 예제의 SQL 반환)"""
                examples = search_hybrid_with_rerank(question, top_k=3)
                if examples:
                    return examples[0].get('query', '')
                return ''

            logger.info("RAG 기반 SQL 생성기 사용 (Claude 미호출)")
            return rag_only_generator

        except ImportError as e:
            logger.warning(f"RAG 모듈 로드 실패: {e}, Mock 생성기 사용")
            return mock_sql_generator


# =============================================================================
# CLI
# =============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(
        description='NL2SQL 평가',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
예시:
  python -m evaluation.nl2sql_eval                    # RAG만 사용 (빠름)
  python -m evaluation.nl2sql_eval --golden           # Golden Set 사용 (Ground Truth)
  python -m evaluation.nl2sql_eval --with-claude      # RAG + Claude 사용 (정확, 느림)
  python -m evaluation.nl2sql_eval --with-claude -s 2 # Claude 모드, 카테고리당 2개 샘플
  python -m evaluation.nl2sql_eval --mock             # Mock 생성기 (테스트용)
        """
    )
    parser.add_argument('--yaml', '-y', type=str,
                       default='.claude/skills/mariadb-cli/queries.yaml',
                       help='queries.yaml 경로')
    parser.add_argument('--golden', '-g', action='store_true',
                       help='Golden Set (Ground Truth) 사용')
    parser.add_argument('--golden-path', type=str,
                       default='evaluation/golden_set.yaml',
                       help='Golden Set 파일 경로')
    parser.add_argument('--samples', '-s', type=int, default=5,
                       help='카테고리당 샘플 수')
    parser.add_argument('--output', '-o', type=str, default='nl2sql_eval_report.json',
                       help='리포트 출력 경로')
    parser.add_argument('--mock', action='store_true',
                       help='Mock SQL 생성기 사용 (테스트용)')
    parser.add_argument('--with-claude', action='store_true',
                       help='Claude CLI를 포함한 실제 SQL 생성 평가 (느림, 정확)')

    args = parser.parse_args()

    # 프로젝트 루트 기준 경로
    yaml_path = os.path.join(PROJECT_ROOT, args.yaml)
    golden_path = os.path.join(PROJECT_ROOT, args.golden_path)
    output_path = os.path.join(PROJECT_ROOT, args.output)

    # 데이터셋 선택
    if args.golden:
        print(f"Golden Set: {golden_path}")
        print(f"평가 모드: {'RAG + Claude' if args.with_claude else 'RAG만' if not args.mock else 'Mock'}")
        print()
        test_cases = load_golden_set(golden_path)
    else:
        print(f"queries.yaml: {yaml_path}")
        print(f"카테고리당 샘플: {args.samples}개")
        print(f"평가 모드: {'RAG + Claude' if args.with_claude else 'RAG만' if not args.mock else 'Mock'}")
        print()
        test_cases = load_test_cases_from_yaml(yaml_path, args.samples)

    # 난이도 분포 출력
    difficulty_counts = {}
    for tc in test_cases:
        difficulty_counts[tc.difficulty] = difficulty_counts.get(tc.difficulty, 0) + 1
    print(f"난이도 분포: {difficulty_counts}")
    print()

    # 평가 실행
    if args.mock:
        print("Mock SQL 생성기 사용 (테스트 모드)")
        generate_fn = mock_sql_generator
    else:
        generate_fn = create_sql_generator(use_claude=args.with_claude)

    print()
    report = run_evaluation(test_cases, generate_fn, verbose=True)

    # 결과 출력
    print_report(report)

    # 결과 저장
    save_report(report, output_path)


if __name__ == '__main__':
    main()
