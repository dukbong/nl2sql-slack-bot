"""
심층 SQL 검증 모듈

SQL 쿼리의 보안과 품질을 심층적으로 검증합니다.
- 화이트리스트 기반 함수 검증
- 테이블 블랙리스트 검증
- 서브쿼리 깊이 제한
- SQL 문법 검증

사용법:
    from utils.sql_validator import SQLValidator

    validator = SQLValidator()
    result = validator.validate(sql)
    if not result.is_valid:
        print(f"검증 실패: {result.errors}")
"""

import re
from dataclasses import dataclass, field
from typing import List, Set, Tuple, Optional

from config.sql_security import quick_security_check


# =============================================================================
# 검증 결과 데이터 클래스
# =============================================================================

@dataclass
class ValidationResult:
    """SQL 검증 결과"""
    is_valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    def add_error(self, error: str) -> None:
        """에러 추가"""
        self.errors.append(error)
        self.is_valid = False

    def add_warning(self, warning: str) -> None:
        """경고 추가"""
        self.warnings.append(warning)


# =============================================================================
# 허용 리스트 정의
# =============================================================================

# 허용된 집계 함수
ALLOWED_AGGREGATE_FUNCTIONS = {
    'SUM', 'COUNT', 'AVG', 'MAX', 'MIN',
    'GROUP_CONCAT', 'DISTINCT'
}

# 허용된 날짜/시간 함수
ALLOWED_DATE_FUNCTIONS = {
    'DATE', 'NOW', 'CURDATE', 'CURTIME', 'CURRENT_DATE', 'CURRENT_TIME',
    'DATE_FORMAT', 'DATE_ADD', 'DATE_SUB', 'DATEDIFF', 'TIMESTAMPDIFF',
    'YEAR', 'MONTH', 'DAY', 'HOUR', 'MINUTE', 'SECOND',
    'DAYOFWEEK', 'DAYOFMONTH', 'DAYOFYEAR', 'WEEK', 'QUARTER',
    'STR_TO_DATE', 'TIME_TO_SEC', 'SEC_TO_TIME',
    'LAST_DAY', 'MAKEDATE', 'MAKETIME',
    'INTERVAL'
}

# 허용된 문자열 함수
ALLOWED_STRING_FUNCTIONS = {
    'CONCAT', 'CONCAT_WS', 'SUBSTRING', 'SUBSTR', 'LEFT', 'RIGHT',
    'TRIM', 'LTRIM', 'RTRIM', 'UPPER', 'LOWER', 'UCASE', 'LCASE',
    'LENGTH', 'CHAR_LENGTH', 'CHARACTER_LENGTH',
    'REPLACE', 'LOCATE', 'INSTR', 'POSITION',
    'LPAD', 'RPAD', 'REPEAT', 'REVERSE', 'SPACE',
    'FORMAT', 'COALESCE', 'IFNULL', 'NULLIF', 'IF',
    'FIND_IN_SET', 'FIELD'
}

# 허용된 수학 함수
ALLOWED_MATH_FUNCTIONS = {
    'ABS', 'CEIL', 'CEILING', 'FLOOR', 'ROUND', 'TRUNCATE',
    'MOD', 'POW', 'POWER', 'SQRT', 'EXP', 'LOG', 'LOG10', 'LOG2',
    'SIGN', 'RAND', 'PI'
}

# 허용된 조건/변환 함수
ALLOWED_CONDITIONAL_FUNCTIONS = {
    'CASE', 'WHEN', 'THEN', 'ELSE', 'END',
    'CAST', 'CONVERT', 'COALESCE', 'IFNULL', 'NULLIF', 'IF',
    'GREATEST', 'LEAST', 'IN', 'BETWEEN', 'LIKE', 'REGEXP',
    'EXISTS', 'NOT', 'AND', 'OR', 'IS', 'NULL'
}

# 허용된 윈도우 함수
ALLOWED_WINDOW_FUNCTIONS = {
    'ROW_NUMBER', 'RANK', 'DENSE_RANK', 'NTILE',
    'LAG', 'LEAD', 'FIRST_VALUE', 'LAST_VALUE',
    'OVER', 'PARTITION', 'ORDER'
}

# 모든 허용된 함수 (합집합)
ALLOWED_FUNCTIONS = (
    ALLOWED_AGGREGATE_FUNCTIONS |
    ALLOWED_DATE_FUNCTIONS |
    ALLOWED_STRING_FUNCTIONS |
    ALLOWED_MATH_FUNCTIONS |
    ALLOWED_CONDITIONAL_FUNCTIONS |
    ALLOWED_WINDOW_FUNCTIONS
)


# =============================================================================
# 블랙리스트 정의
# =============================================================================

# 민감한 테이블 블랙리스트 (기본값)
DEFAULT_BLOCKED_TABLES = {
    # 인증/권한 관련
    'customer_passwords', 'admin_passwords', 'admin_keys',
    'payment_credentials', 'api_keys', 'oauth_tokens',

    # 민감 정보
    'credit_cards', 'bank_accounts',

    # 시스템 테이블
    'mysql.user', 'information_schema', 'performance_schema'
}


# =============================================================================
# SQL 검증 클래스
# =============================================================================

class SQLValidator:
    """SQL 쿼리 종합 검증기"""

    def __init__(
        self,
        blocked_tables: Optional[Set[str]] = None,
        allowed_functions: Optional[Set[str]] = None,
        max_subquery_depth: int = 3,
        max_joins: int = 10,
        max_result_rows: int = 10000
    ):
        """
        Args:
            blocked_tables: 차단할 테이블 목록 (기본값 사용 시 None)
            allowed_functions: 허용할 함수 목록 (기본값 사용 시 None)
            max_subquery_depth: 최대 서브쿼리 깊이
            max_joins: 최대 JOIN 수
            max_result_rows: 최대 결과 행 수 (LIMIT 체크)
        """
        self.blocked_tables = blocked_tables or DEFAULT_BLOCKED_TABLES
        self.allowed_functions = allowed_functions or ALLOWED_FUNCTIONS
        self.max_subquery_depth = max_subquery_depth
        self.max_joins = max_joins
        self.max_result_rows = max_result_rows

    def validate(self, sql: str) -> ValidationResult:
        """
        SQL 종합 검증

        Args:
            sql: 검증할 SQL 문자열

        Returns:
            ValidationResult: 검증 결과
        """
        result = ValidationResult(is_valid=True)

        if not sql or not sql.strip():
            result.add_error("빈 SQL 쿼리입니다")
            return result

        sql_stripped = sql.strip()

        # 1. 긴급 보안 검사 (config/sql_security.py)
        is_safe, security_error = quick_security_check(sql_stripped)
        if not is_safe:
            result.add_error(f"보안 검사 실패: {security_error}")
            return result

        # 2. SELECT 문만 허용
        if not self._is_select_only(sql_stripped):
            result.add_error("SELECT 문만 허용됩니다")
            return result

        # 3. 기본 문법 검증
        syntax_valid, syntax_error = self._check_basic_syntax(sql_stripped)
        if not syntax_valid:
            result.add_error(f"문법 오류: {syntax_error}")

        # 4. 테이블 블랙리스트 검증
        tables = self._extract_tables(sql_stripped)
        result.metadata['tables'] = list(tables)
        blocked = tables & self.blocked_tables
        if blocked:
            result.add_error(f"접근이 제한된 테이블입니다: {', '.join(blocked)}")

        # 5. 서브쿼리 깊이 검증
        depth = self._count_subquery_depth(sql_stripped)
        result.metadata['subquery_depth'] = depth
        if depth > self.max_subquery_depth:
            result.add_error(f"서브쿼리 깊이가 제한을 초과합니다: {depth} > {self.max_subquery_depth}")

        # 6. JOIN 수 검증
        join_count = self._count_joins(sql_stripped)
        result.metadata['join_count'] = join_count
        if join_count > self.max_joins:
            result.add_error(f"JOIN 수가 제한을 초과합니다: {join_count} > {self.max_joins}")

        # 7. 함수 화이트리스트 검증 (경고만)
        unknown_functions = self._find_unknown_functions(sql_stripped)
        result.metadata['unknown_functions'] = list(unknown_functions)
        if unknown_functions:
            result.add_warning(f"알 수 없는 함수: {', '.join(unknown_functions)}")

        # 8. LIMIT 체크 (경고)
        if 'LIMIT' not in sql_stripped.upper():
            result.add_warning("LIMIT 절이 없습니다. 대량 결과 반환 가능성이 있습니다.")

        return result

    def _is_select_only(self, sql: str) -> bool:
        """SELECT 문만 허용"""
        sql_upper = sql.upper().strip()

        # WITH CTE 지원
        if sql_upper.startswith('WITH'):
            # WITH 절 다음에 SELECT가 있어야 함
            # 간단한 체크: WITH ... SELECT 패턴
            return bool(re.search(r'\bSELECT\b', sql_upper))

        return sql_upper.startswith('SELECT')

    def _check_basic_syntax(self, sql: str) -> Tuple[bool, Optional[str]]:
        """기본 문법 검증"""
        sql_upper = sql.upper()

        # FROM 절 존재
        if 'FROM' not in sql_upper:
            return False, "FROM 절이 없습니다"

        # 괄호 매칭
        if sql.count('(') != sql.count(')'):
            return False, "괄호가 일치하지 않습니다"

        # 따옴표 매칭
        if sql.count("'") % 2 != 0:
            return False, "작은따옴표가 일치하지 않습니다"

        return True, None

    def _extract_tables(self, sql: str) -> Set[str]:
        """SQL에서 테이블명 추출"""
        tables = set()

        # FROM 절
        from_pattern = r'\bFROM\s+([a-zA-Z_][a-zA-Z0-9_\.]*)'
        tables.update(re.findall(from_pattern, sql, re.IGNORECASE))

        # JOIN 절
        join_pattern = r'\bJOIN\s+([a-zA-Z_][a-zA-Z0-9_\.]*)'
        tables.update(re.findall(join_pattern, sql, re.IGNORECASE))

        # 소문자로 정규화
        return {t.lower() for t in tables}

    def _count_subquery_depth(self, sql: str) -> int:
        """서브쿼리 깊이 계산"""
        sql_upper = sql.upper()

        # SELECT 개수로 대략적인 깊이 추정
        # (실제로는 파싱이 필요하지만 간단한 휴리스틱 사용)
        select_count = sql_upper.count('SELECT')

        # 메인 쿼리 1개 제외
        return max(0, select_count - 1)

    def _count_joins(self, sql: str) -> int:
        """JOIN 수 카운트"""
        return len(re.findall(r'\bJOIN\b', sql, re.IGNORECASE))

    def _find_unknown_functions(self, sql: str) -> Set[str]:
        """허용 목록에 없는 함수 찾기"""
        # 함수 패턴: FUNCTION_NAME(
        function_pattern = r'\b([A-Z_][A-Z0-9_]*)\s*\('
        found_functions = set(re.findall(function_pattern, sql.upper()))

        # 허용 목록과 비교
        unknown = found_functions - self.allowed_functions

        # 테이블명으로 추정되는 것 제외 (FROM table( 패턴 제외)
        # 간단한 휴리스틱: 일반적인 SQL 키워드 제외
        sql_keywords = {'SELECT', 'FROM', 'WHERE', 'AND', 'OR', 'ON', 'AS', 'BY'}
        unknown -= sql_keywords

        return unknown


# =============================================================================
# 편의 함수
# =============================================================================

def validate_sql(sql: str) -> Tuple[bool, List[str], List[str]]:
    """
    SQL 검증 편의 함수

    Args:
        sql: 검증할 SQL 문자열

    Returns:
        (유효 여부, 에러 목록, 경고 목록)

    Examples:
        >>> is_valid, errors, warnings = validate_sql("SELECT * FROM users")
        >>> if not is_valid:
        ...     print(f"에러: {errors}")
    """
    validator = SQLValidator()
    result = validator.validate(sql)
    return result.is_valid, result.errors, result.warnings


def is_sql_safe(sql: str) -> bool:
    """
    SQL 안전성 빠른 체크

    Args:
        sql: 검증할 SQL 문자열

    Returns:
        안전 여부 (True/False)
    """
    validator = SQLValidator()
    result = validator.validate(sql)
    return result.is_valid


# =============================================================================
# 테스트용 메인
# =============================================================================

if __name__ == "__main__":
    # 테스트 케이스
    test_cases = [
        # 안전한 쿼리
        (
            "SELECT * FROM users WHERE id = 1 LIMIT 10",
            True, 0, 1  # (expected_valid, expected_errors, expected_warnings)
        ),
        (
            """
            SELECT
                DATE(created_at) AS '날짜',
                COUNT(*) AS '주문건수',
                SUM(total_amount) AS '총매출'
            FROM orders
            WHERE DATE(created_at) = CURDATE()
                AND status = 'paid'
            GROUP BY DATE(created_at)
            LIMIT 100
            """,
            True, 0, 0
        ),
        (
            """
            WITH monthly_sales AS (
                SELECT MONTH(created_at) AS month, SUM(total_amount) AS total
                FROM orders
                GROUP BY MONTH(created_at)
            )
            SELECT * FROM monthly_sales LIMIT 12
            """,
            True, 0, 0
        ),

        # 위험한 쿼리
        ("SELECT SLEEP(10)", False, 1, 0),
        ("SELECT * FROM mysql.user", False, 1, 0),
        ("DELETE FROM users", False, 1, 0),

        # 복잡한 쿼리 (서브쿼리 깊이 경고)
        (
            """
            SELECT * FROM (
                SELECT * FROM (
                    SELECT * FROM (
                        SELECT * FROM (
                            SELECT * FROM users
                        ) a
                    ) b
                ) c
            ) d LIMIT 10
            """,
            False, 1, 0  # 서브쿼리 깊이 초과
        ),
    ]

    print("SQL 심층 검증 테스트")
    print("=" * 60)

    validator = SQLValidator()
    passed = 0
    failed = 0

    for sql, expected_valid, expected_errors, expected_warnings in test_cases:
        result = validator.validate(sql)
        test_passed = (
            result.is_valid == expected_valid and
            len(result.errors) >= expected_errors
        )

        status = "PASS" if test_passed else "FAIL"
        if test_passed:
            passed += 1
        else:
            failed += 1

        sql_preview = sql.strip()[:50].replace('\n', ' ')
        print(f"[{status}] {sql_preview}...")
        print(f"       유효: {result.is_valid}, 에러: {len(result.errors)}, 경고: {len(result.warnings)}")
        if result.errors:
            print(f"       에러: {result.errors[:2]}")
        if result.warnings:
            print(f"       경고: {result.warnings[:2]}")
        print()

    print("=" * 60)
    print(f"결과: {passed}/{passed+failed} 통과")
