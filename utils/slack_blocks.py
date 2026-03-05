"""
Slack Block Kit 헬퍼 함수

반복되는 Block 생성 패턴을 함수로 통합합니다.
"""
from typing import List, Optional


def section_block(text: str) -> dict:
    """섹션 블록 생성"""
    return {
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": text
        }
    }


def context_block(text: str) -> dict:
    """컨텍스트 블록 생성"""
    return {
        "type": "context",
        "elements": [{
            "type": "mrkdwn",
            "text": text
        }]
    }


def divider_block() -> dict:
    """구분선 블록 생성"""
    return {"type": "divider"}


def error_blocks(user_id: str, message: str, detail: Optional[str] = None) -> List[dict]:
    """에러 응답용 블록 리스트 생성"""
    blocks = [
        section_block(f"*{message}*")
    ]
    if detail:
        blocks.append(context_block(detail))
    return blocks


def loading_blocks(text: str) -> List[dict]:
    """로딩 상태 블록 생성"""
    return [section_block(text)]


def permission_denied_blocks(user_id: str) -> List[dict]:
    """권한 없음 블록 생성"""
    return [section_block("*권한이 없습니다.*")]


def queue_full_blocks(user_id: str, queue_size: int) -> List[dict]:
    """대기열 초과 블록 생성"""
    return [
        section_block("*요청이 많습니다.* 잠시 후 다시 시도해주세요."),
        context_block(f"대기 중인 요청: {queue_size}개")
    ]
