"""
런타임 설정

애플리케이션 실행 중 설정되는 동적 값들
(환경 변수는 시작 시에만 읽고, 런타임 변경 불가)
"""
import logging
from typing import Optional

logger = logging.getLogger('nl2sql')


class RuntimeConfig:
    """런타임 설정 (singleton)"""
    BOT_USER_ID: Optional[str] = None

    @classmethod
    def initialize(cls, bot_user_id: Optional[str]):
        """봇 초기화 시 호출"""
        cls.BOT_USER_ID = bot_user_id
        if not bot_user_id:
            logger.warning("BOT_USER_ID 없음, 봇 응답 요약 불가")
