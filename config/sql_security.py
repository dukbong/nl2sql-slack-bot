"""
SQL 보안 검증 모듈 (긴급 차단)

위험한 SQL 패턴을 즉시 차단합니다.
- SLEEP, BENCHMARK 등 DoS 공격
- LOAD_FILE, INTO OUTFILE 등 파일 접근
- 다중 쿼리 (piggyback attack)

사용법:
    from config.sql_security import quick_security_check

    is_safe, error_msg = quick_security_check(sql)
    if not is_safe:
        raise SecurityError(error_msg)
"""

import re
from typing import Tuple


# =============================================================================
# 위험한 패턴 정의
# =============================================================================

# 긴급 차단 패턴 (regex)
# - SLEEP, BENCHMARK: 시간 지연 공격 (DoS)
# - LOAD_FILE: 서버 파일 읽기
# - INTO OUTFILE/DUMPFILE: 파일 쓰기
# - LOAD DATA: 파일에서 데이터 로드
# - pg_sleep, WAITFOR DELAY: PostgreSQL/MSSQL 시간 지연
BLOCKED_PATTERNS = re.compile(
    r'\b(SLEEP|BENCHMARK|LOAD_FILE|'
    r'INTO\s+(OUT|DUMP)FILE|'
    r'LOAD\s+DATA|'
    r'pg_sleep|'
    r'WAITFOR\s+DELAY)\b',
    re.IGNORECASE
)

# 위험한 키워드 (DDL/DML)
DANGEROUS_KEYWORDS = re.compile(
    r'\b(DROP|DELETE|UPDATE|INSERT|ALTER|CREATE|TRUNCATE|'
    r'GRANT|REVOKE|EXEC|EXECUTE|CALL)\b',
    re.IGNORECASE
)

# 위험한 시스템 함수
DANGEROUS_FUNCTIONS = re.compile(
    r'\b(USER|CURRENT_USER|SESSION_USER|SYSTEM_USER|'
    r'DATABASE|SCHEMA|VERSION|'
    r'@@\w+)\s*\(',
    re.IGNORECASE
)

# 주석 패턴 (SQL injection에서 자주 사용)
COMMENT_PATTERNS = re.compile(
    r'(--|#|/\*|\*/)',
    re.IGNORECASE
)


# =============================================================================
# 긴급 보안 검사 함수
# =============================================================================

def quick_security_check(sql: str) -> Tuple[bool, str]:
    """
    즉시 적용 가능한 긴급 보안 검사

    Args:
        sql: 검사할 SQL 문자열

    Returns:
        (안전 여부, 에러 메시지)
        - (True, "") : 안전
        - (False, "에러 메시지") : 위험

    Examples:
        >>> quick_security_check("SELECT * FROM users")
        (True, "")
        >>> quick_security_check("SELECT SLEEP(10)")
        (False, "위험한 함수가 포함되어 있습니다: SLEEP")
    """
    if not sql:
        return False, "빈 SQL 쿼리입니다"

    sql_stripped = sql.strip()

    # 1. 긴급 차단 패턴 검사
    blocked_match = BLOCKED_PATTERNS.search(sql_stripped)
    if blocked_match:
        return False, f"위험한 함수/구문이 포함되어 있습니다: {blocked_match.group()}"

    # 2. 다중 쿼리 검사 (piggyback attack 방지)
    # 세미콜론이 2개 이상이면 다중 쿼리로 간주
    # 단, 문자열 리터럴 내의 세미콜론은 제외
    semicolon_count = _count_semicolons_outside_strings(sql_stripped)
    if semicolon_count > 1:
        return False, "다중 쿼리가 허용되지 않습니다"

    # 3. 위험한 키워드 검사 (DDL/DML)
    dangerous_match = DANGEROUS_KEYWORDS.search(sql_stripped)
    if dangerous_match:
        keyword = dangerous_match.group().upper()
        # SELECT 문 내의 서브쿼리에서 사용되는 경우는 허용하지 않음
        return False, f"위험한 키워드가 포함되어 있습니다: {keyword}"

    return True, ""


def _count_semicolons_outside_strings(sql: str) -> int:
    """
    문자열 리터럴 외부의 세미콜론 개수 카운트

    단순화된 구현: 따옴표 쌍 사이의 세미콜론은 무시
    """
    count = 0
    in_single_quote = False
    in_double_quote = False
    i = 0

    while i < len(sql):
        char = sql[i]

        # 이스케이프 처리 (간단한 버전)
        if char == '\\' and i + 1 < len(sql):
            i += 2
            continue

        if char == "'" and not in_double_quote:
            in_single_quote = not in_single_quote
        elif char == '"' and not in_single_quote:
            in_double_quote = not in_double_quote
        elif char == ';' and not in_single_quote and not in_double_quote:
            count += 1

        i += 1

    return count


def check_dangerous_keywords_only(sql: str) -> Tuple[bool, str]:
    """
    DDL/DML 키워드만 검사 (기존 nl2sql_eval.py 호환용)

    Args:
        sql: 검사할 SQL 문자열

    Returns:
        (안전 여부, 에러 메시지)
    """
    if not sql:
        return False, "빈 SQL 쿼리입니다"

    dangerous_match = DANGEROUS_KEYWORDS.search(sql.strip())
    if dangerous_match:
        return False, f"위험한 키워드: {dangerous_match.group().upper()}"

    return True, ""


# =============================================================================
# 테스트용 메인
# =============================================================================

if __name__ == "__main__":
    # 테스트 케이스
    test_cases = [
        # 안전한 쿼리
        ("SELECT * FROM users WHERE id = 1", True),
        ("SELECT COUNT(*) FROM orders", True),
        ("SELECT a.id FROM a JOIN b ON a.id = b.id", True),

        # 위험한 쿼리
        ("SELECT SLEEP(10)", False),
        ("SELECT BENCHMARK(1000000, SHA1('test'))", False),
        ("SELECT LOAD_FILE('/etc/passwd')", False),
        ("SELECT * INTO OUTFILE '/tmp/data.txt'", False),
        ("SELECT * INTO DUMPFILE '/tmp/data.bin'", False),
        ("SELECT 1; DROP TABLE users--", False),
        ("DELETE FROM users WHERE 1=1", False),
        ("UPDATE users SET admin=1", False),
        ("INSERT INTO users VALUES (1)", False),
        ("DROP TABLE users", False),
    ]

    print("SQL 보안 검사 테스트")
    print("=" * 60)

    passed = 0
    failed = 0

    for sql, expected_safe in test_cases:
        is_safe, error_msg = quick_security_check(sql)
        test_passed = is_safe == expected_safe

        status = "PASS" if test_passed else "FAIL"
        if test_passed:
            passed += 1
        else:
            failed += 1

        print(f"[{status}] {sql[:50]}...")
        if not is_safe:
            print(f"       차단 사유: {error_msg}")
        print()

    print("=" * 60)
    print(f"결과: {passed}/{passed+failed} 통과")
