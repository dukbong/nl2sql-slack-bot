"""
스레드 맥락 캐싱 모듈

동일 스레드에 대한 중복 API 호출 방지
- 캐시 키: (thread_ts, last_message_ts) 조합 → stale 방지
- TTL: 10초 (짧게 유지)
"""
import logging
import threading
from collections import OrderedDict
from datetime import datetime, timedelta
from typing import Optional

from config.constants import THREAD_CONTEXT_CACHE_TTL, MAX_CACHE_SIZE

logger = logging.getLogger('nl2sql')

# LRU 캐시: OrderedDict로 구현
# 키: f"{thread_ts}:{last_message_ts}"
# 값: (timestamp, context_string)
_cache = OrderedDict()
_cache_lock = threading.Lock()
_ttl = timedelta(seconds=THREAD_CONTEXT_CACHE_TTL)


def _make_cache_key(thread_ts: str, last_message_ts: str) -> str:
    """캐시 키 생성: (thread_ts, last_message_ts) 조합"""
    return f"{thread_ts}:{last_message_ts}"


def get_cached_context(thread_ts: str, last_message_ts: str) -> Optional[str]:
    """
    캐시에서 스레드 맥락 조회 (LRU)

    Args:
        thread_ts: 스레드 타임스탬프
        last_message_ts: 스레드 마지막 메시지 타임스탬프

    Returns:
        context_string 또는 None
    """
    cache_key = _make_cache_key(thread_ts, last_message_ts)
    with _cache_lock:
        if cache_key in _cache:
            cached_time, context = _cache[cache_key]
            if datetime.now() - cached_time < _ttl:
                # LRU: 최근 사용으로 이동
                _cache.move_to_end(cache_key)
                return context
            else:
                # TTL 만료
                del _cache[cache_key]
    return None


def set_cached_context(thread_ts: str, last_message_ts: str, context: str) -> None:
    """스레드 맥락 캐싱 (LRU, 크기 제한)"""
    cache_key = _make_cache_key(thread_ts, last_message_ts)
    with _cache_lock:
        # LRU: 크기 제한 초과 시 가장 오래된 항목 제거
        if len(_cache) >= MAX_CACHE_SIZE:
            _cache.popitem(last=False)
        _cache[cache_key] = (datetime.now(), context)


def clear_cache() -> int:
    """캐시 전체 삭제 (테스트용)"""
    with _cache_lock:
        count = len(_cache)
        _cache.clear()
        return count


# ============================================================
# 봇 응답 로컬 캐시 (Slack API 비의존)
# ============================================================

# LRU 캐시: OrderedDict로 구현
# 키: initial_ts (봇 메시지 타임스탬프)
# 값: (timestamp, summary_text)
_response_cache = OrderedDict()
_response_cache_lock = threading.Lock()
_response_cache_ttl = timedelta(hours=1)  # 1시간 보관
MAX_RESPONSE_CACHE_SIZE = 1000


def cache_bot_response(ts: str, summary: str) -> None:
    """
    봇 응답을 로컬 캐시에 저장

    Args:
        ts: 봇 메시지 타임스탬프
        summary: 응답 요약 (text 필드에 전송한 내용)
    """
    with _response_cache_lock:
        # LRU: 크기 제한 초과 시 가장 오래된 항목 제거
        if len(_response_cache) >= MAX_RESPONSE_CACHE_SIZE:
            _response_cache.popitem(last=False)

        _response_cache[ts] = (datetime.now(), summary)


def get_cached_bot_response(ts: str) -> Optional[str]:
    """
    캐시에서 봇 응답 조회

    Args:
        ts: 봇 메시지 타임스탬프

    Returns:
        summary 또는 None (캐시 미스 또는 TTL 만료)
    """
    with _response_cache_lock:
        if ts in _response_cache:
            cached_time, summary = _response_cache[ts]
            if datetime.now() - cached_time < _response_cache_ttl:
                # LRU: 최근 사용으로 이동
                _response_cache.move_to_end(ts)
                return summary
            else:
                # TTL 만료
                del _response_cache[ts]

    return None


def clear_response_cache() -> int:
    """응답 캐시 전체 삭제 (테스트용)"""
    with _response_cache_lock:
        count = len(_response_cache)
        _response_cache.clear()
        return count
