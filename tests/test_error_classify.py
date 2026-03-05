"""
에러 분류 함수 테스트
"""
import pytest
from utils.formatters import classify_error, ERROR_MESSAGES


class TestClassifyError:
    """classify_error 함수 테스트"""

    def test_timeout_error(self):
        """타임아웃 에러 감지"""
        assert "5분" in classify_error("TimeoutExpired: 300 seconds")
        assert "5분" in classify_error("Request timed out")
        assert classify_error("timeout error") == ERROR_MESSAGES["timeout"]

    def test_table_not_found(self):
        """테이블 없음 에러 감지"""
        assert "테이블" in classify_error("Table 'orders' doesn't exist")
        assert "테이블" in classify_error("Unknown table 'users'")
        assert classify_error("Table 'test' not exist") == ERROR_MESSAGES["no_table"]

    def test_syntax_error(self):
        """SQL 문법 에러 감지"""
        assert "문법" in classify_error("SQL syntax error near 'SELECT'")
        assert "문법" in classify_error("Parse error in SQL")
        assert classify_error("sql error detected") == ERROR_MESSAGES["syntax"]

    def test_connection_error(self):
        """연결 에러 감지"""
        assert "연결" in classify_error("Connection refused")
        assert "연결" in classify_error("Cannot connect to database")
        assert classify_error("connection failed") == ERROR_MESSAGES["connection"]

    def test_permission_error(self):
        """권한 에러 감지"""
        assert "권한" in classify_error("Permission denied")
        assert "권한" in classify_error("Access denied for user")
        assert classify_error("permission error") == ERROR_MESSAGES["permission"]

    def test_unknown_error(self):
        """알 수 없는 에러 처리"""
        assert "알 수 없는" in classify_error("something went wrong")
        assert "알 수 없는" in classify_error("Unexpected error occurred")
        assert classify_error("random error message") == ERROR_MESSAGES["unknown"]

    def test_case_insensitive(self):
        """대소문자 구분 없이 감지"""
        assert classify_error("TIMEOUT ERROR") == ERROR_MESSAGES["timeout"]
        assert classify_error("CONNECTION REFUSED") == ERROR_MESSAGES["connection"]

    def test_empty_string(self):
        """빈 문자열 처리"""
        assert classify_error("") == ERROR_MESSAGES["unknown"]
