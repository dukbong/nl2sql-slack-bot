"""
Slack 응답 포맷팅 모듈

GitHub markdown을 Slack mrkdwn으로 변환하고
Block Kit 응답을 구성합니다.
"""
import re

from config.constants import (
    SLACK_BLOCK_TEXT_MAX,
    SLACK_MAX_BLOCKS,
    QUERY_DISPLAY_MAX_LENGTH,
)
from utils.slack_blocks import (
    section_block,
    context_block,
    divider_block,
)

# 정규식 미리 컴파일
BOLD_PATTERN = re.compile(r'\*\*(.+?)\*\*')
STRIKE_PATTERN = re.compile(r'~~(.+?)~~')
CODE_BLOCK_PATTERN = re.compile(r'```(\w+)?\n(.*?)```', re.DOTALL)

# 사용자 친화적 에러 메시지
ERROR_MESSAGES = {
    # "timeout": "요청 처리에 5분 이상 걸려서 중단되었어요. 조건을 더 구체적으로 해주세요.",
    # 타임아웃 제거됨 (CLAUDE_TIMEOUT_SEC = None)
    "no_table": "테이블을 찾을 수 없어요. 테이블명을 확인해주세요.",
    "syntax": "SQL 문법에 문제가 있어요. 다시 시도해주세요.",
    "connection": "데이터베이스 연결에 실패했어요. 잠시 후 다시 시도해주세요.",
    "permission": "해당 작업에 대한 권한이 없어요.",
    "unknown": "알 수 없는 오류가 발생했어요. 다시 시도해주세요.",
}


def classify_error(error_str: str) -> str:
    """에러 메시지를 분류하여 사용자 친화적 메시지 반환"""
    error_lower = error_str.lower()

    if "timeout" in error_lower or "timed out" in error_lower:
        return ERROR_MESSAGES["timeout"]
    elif "table" in error_lower and ("not exist" in error_lower or "doesn't exist" in error_lower or "unknown" in error_lower):
        return ERROR_MESSAGES["no_table"]
    elif "syntax" in error_lower or "parse error" in error_lower or "sql error" in error_lower:
        return ERROR_MESSAGES["syntax"]
    elif "connection" in error_lower or "connect" in error_lower or "refused" in error_lower:
        return ERROR_MESSAGES["connection"]
    elif "permission" in error_lower or "access denied" in error_lower or "denied" in error_lower:
        return ERROR_MESSAGES["permission"]
    else:
        return ERROR_MESSAGES["unknown"]


def convert_to_slack_mrkdwn(text: str) -> str:
    """
    GitHub markdown을 Slack mrkdwn으로 변환
    """
    # 1. 테이블을 코드 블록으로 감싸기
    lines = text.split('\n')
    result = []
    table_lines = []
    in_table = False

    for line in lines:
        is_table_line = line.strip().startswith('|') and line.strip().endswith('|')

        if is_table_line:
            if not in_table:
                in_table = True
            table_lines.append(line)
        else:
            if in_table:
                result.append('```')
                result.extend(table_lines)
                result.append('```')
                table_lines = []
                in_table = False
            result.append(line)

    if table_lines:
        result.append('```')
        result.extend(table_lines)
        result.append('```')

    text = '\n'.join(result)

    # 2. **bold** → *bold* (Slack 볼드)
    text = BOLD_PATTERN.sub(r'*\1*', text)

    # 3. ~~strike~~ → ~strike~ (Slack 취소선)
    text = STRIKE_PATTERN.sub(r'~\1~', text)

    return text


def format_response(text: str, elapsed_time: float, user_id: str = None, query: str = None) -> list:
    """
    Claude 응답을 Block Kit으로 예쁘게 포맷팅

    Args:
        text: 응답 텍스트
        elapsed_time: 소요 시간 (초)
        user_id: Slack 사용자 ID (선택)
        query: 원래 질문 (선택)

    Returns:
        Slack Block Kit 블록 리스트
    """
    blocks = []

    # 원래 질문 표시 (헤더 제거 - 멘션과 "답변 완료" 텍스트 불필요)
    if query:
        query_display = query[:QUERY_DISPLAY_MAX_LENGTH] + "..." if len(query) > QUERY_DISPLAY_MAX_LENGTH else query
        blocks.append(context_block(f"💬 _{query_display}_"))
        blocks.append(divider_block())

    # 응답 내용 파싱 (코드 블록 분리)
    parts = CODE_BLOCK_PATTERN.split(text)

    i = 0
    while i < len(parts):
        if i % 3 == 0:  # 일반 텍스트
            content = parts[i].strip()
            if content:
                content = convert_to_slack_mrkdwn(content)
                chunks = [content[j:j+SLACK_BLOCK_TEXT_MAX] for j in range(0, len(content), SLACK_BLOCK_TEXT_MAX)]
                for chunk in chunks:
                    blocks.append(section_block(chunk))
        elif i % 3 == 2:  # 코드 블록
            language = parts[i-1] if parts[i-1] else ""
            code = parts[i].strip()

            if code:
                if len(code) > SLACK_BLOCK_TEXT_MAX:
                    code_display = code[:SLACK_BLOCK_TEXT_MAX] + "\n... (너무 길어서 일부만 표시)"
                else:
                    code_display = code

                lang_display = f"{language}\n" if language else ""
                blocks.append(section_block(f"```{lang_display}{code_display}```"))
        i += 1

    # 응답 내용이 없는 경우 (파싱 실패 시 fallback)
    if len(blocks) == 0:
        blocks.append(section_block(text[:SLACK_BLOCK_TEXT_MAX] if text else "_(응답이 비어있습니다)_"))

    # 푸터
    blocks.append(divider_block())
    blocks.append(context_block(f"Claude | {elapsed_time:.1f}초"))

    # Slack 블록 개수 제한
    if len(blocks) > SLACK_MAX_BLOCKS:
        blocks = blocks[:SLACK_MAX_BLOCKS - 2]
        blocks.append(section_block("_응답이 길어 일부만 표시_"))
        blocks.append(context_block(f"Claude | {elapsed_time:.1f}초"))

    return blocks
