"""
마크다운 변환 함수 테스트
"""
import pytest
from utils.formatters import convert_to_slack_mrkdwn


class TestConvertToSlackMrkdwn:
    """convert_to_slack_mrkdwn 함수 테스트"""

    def test_bold_conversion(self):
        """**bold** → *bold* 변환"""
        assert convert_to_slack_mrkdwn("**bold**") == "*bold*"
        assert convert_to_slack_mrkdwn("This is **important** text") == "This is *important* text"

    def test_multiple_bold(self):
        """여러 개의 볼드 변환"""
        result = convert_to_slack_mrkdwn("**one** and **two**")
        assert result == "*one* and *two*"

    def test_strikethrough_conversion(self):
        """~~strike~~ → ~strike~ 변환"""
        assert convert_to_slack_mrkdwn("~~strike~~") == "~strike~"
        assert convert_to_slack_mrkdwn("This is ~~deleted~~ text") == "This is ~deleted~ text"

    def test_table_wrap(self):
        """테이블을 코드 블록으로 감싸기"""
        md = "| a | b |\n|---|---|\n| 1 | 2 |"
        result = convert_to_slack_mrkdwn(md)
        assert result.startswith("```")
        assert result.endswith("```")
        assert "| a | b |" in result

    def test_table_with_text(self):
        """테이블 앞뒤로 텍스트가 있는 경우"""
        md = "Some text\n| a | b |\n|---|---|\n| 1 | 2 |\nMore text"
        result = convert_to_slack_mrkdwn(md)
        assert "Some text" in result
        assert "More text" in result
        assert "```" in result

    def test_multiple_tables(self):
        """여러 테이블 처리"""
        md = "| a |\n|---|\n| 1 |\n\nSeparator\n\n| b |\n|---|\n| 2 |"
        result = convert_to_slack_mrkdwn(md)
        # 두 테이블 모두 코드 블록으로 감싸져야 함
        assert result.count("```") == 4  # 시작/끝 x 2

    def test_plain_text_unchanged(self):
        """일반 텍스트는 변경 없음"""
        text = "This is plain text without formatting"
        assert convert_to_slack_mrkdwn(text) == text

    def test_combined_formatting(self):
        """볼드와 취소선 동시 사용"""
        md = "**bold** and ~~strike~~"
        result = convert_to_slack_mrkdwn(md)
        assert result == "*bold* and ~strike~"

    def test_empty_string(self):
        """빈 문자열 처리"""
        assert convert_to_slack_mrkdwn("") == ""

    def test_nested_formatting(self):
        """중첩된 서식은 외부만 변환"""
        # 중첩된 경우 외부 **만 변환됨
        md = "**outer ~~inner~~ outer**"
        result = convert_to_slack_mrkdwn(md)
        assert "*outer ~inner~ outer*" == result
