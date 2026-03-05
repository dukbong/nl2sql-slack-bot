"""
스레드 기반 맥락 관리 모듈

Slack 스레드를 기반으로 대화 맥락을 관리합니다.
- 스레드 내 멘션: 최근 3개 메시지를 맥락으로 포함
- 일반 멘션: 맥락 없이 새 대화로 처리
"""
import logging
import re
import threading
from datetime import datetime
from typing import Any, Dict, List

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from config.constants import (
    THREAD_API_LIMIT,
    THREAD_CONTEXT_MAX_MESSAGES,
    THREAD_MESSAGE_MAX_LENGTH,
)

logger = logging.getLogger('nl2sql')

# SQL 코드 블록만 매칭 (중첩 방지)
SQL_BLOCK_PATTERN = re.compile(r'```sql\s*\n(.*?)\n```', re.DOTALL | re.MULTILINE)

# 스레드별 락 (동시성 제어)
_api_locks = {}
_api_locks_lock = threading.Lock()


def _extract_text_from_blocks(blocks: list) -> str:
    """
    Slack blocks에서 텍스트 추출

    Args:
        blocks: Slack blocks 리스트

    Returns:
        추출된 텍스트 (줄바꿈으로 구분)
    """
    text_parts = []

    for block in blocks:
        try:
            block_type = block.get('type')

            # section 블록 (메인 컨텐츠)
            if block_type == 'section':
                # text 필드
                if 'text' in block:
                    text_obj = block['text']
                    if isinstance(text_obj, dict) and 'text' in text_obj:
                        text_parts.append(text_obj['text'])
                    elif isinstance(text_obj, str):
                        text_parts.append(text_obj)

                # fields 필드 (일부 블록은 text 대신 fields 사용)
                if 'fields' in block:
                    for field in block['fields']:
                        if isinstance(field, dict) and 'text' in field:
                            text_parts.append(field['text'])
                        elif isinstance(field, str):
                            text_parts.append(field)

            # header 블록
            elif block_type == 'header' and 'text' in block:
                text_obj = block['text']
                if isinstance(text_obj, dict) and 'text' in text_obj:
                    text_parts.append(text_obj['text'])
                elif isinstance(text_obj, str):
                    text_parts.append(text_obj)

            # context 블록 (메타 정보 - 선택적으로 포함)
            elif block_type == 'context' and 'elements' in block:
                for element in block['elements']:
                    if isinstance(element, dict) and 'text' in element:
                        elem_text = element['text']
                        # 극단적인 메타 정보만 제외 (필터링 완화)
                        if not elem_text.startswith('💬'):
                            text_parts.append(elem_text)

            # rich_text 블록
            elif block_type == 'rich_text' and 'elements' in block:
                for element in block['elements']:
                    if element.get('type') == 'rich_text_section' and 'elements' in element:
                        for sub in element['elements']:
                            if isinstance(sub, dict) and 'text' in sub:
                                text_parts.append(sub['text'])
                    # rich_text_preformatted (코드 블록)
                    elif element.get('type') == 'rich_text_preformatted' and 'elements' in element:
                        for sub in element['elements']:
                            if isinstance(sub, dict) and 'text' in sub:
                                text_parts.append(sub['text'])

        except Exception as e:
            # 개별 블록 처리 실패해도 계속 진행
            logger.warning(f"[CONTEXT_DEBUG] 블록 추출 실패: {e}")
            continue

    return '\n'.join(text_parts)


def get_thread_messages(
    client: WebClient,
    channel: str,
    thread_ts: str
) -> List[Dict[str, Any]]:
    """
    Slack API로 스레드 메시지 조회

    Args:
        client: Slack WebClient
        channel: 채널 ID
        thread_ts: 스레드 타임스탬프

    Returns:
        최근 3개 메시지 리스트 (오래된 것 → 최근 순)
        각 메시지: {'user': str, 'text': str, 'ts': str, 'blocks': list}

    중요: inclusive=True로 스레드의 thread_ts 메시지도 포함
    (thread_ts는 parent message의 ts이므로, 이 옵션으로 첫 메시지 포함)
    """
    try:
        response = client.conversations_replies(
            channel=channel,
            ts=thread_ts,
            inclusive=True,  # 스레드의 첫 메시지 포함
            limit=THREAD_API_LIMIT  # 여유있게 가져오기 (파일 업로드 등 고려)
        )

        messages = response.get('messages', [])

        # 삭제된 메시지 필터링
        valid_messages = [
            msg for msg in messages
            if msg.get("subtype") != "message_deleted"
        ]

        # 모든 메시지 반환 (format_thread_context에서 필터링 후 최근 3개 선택)
        return valid_messages

    except SlackApiError as e:
        logger.error(f"스레드 메시지 조회 실패: {e}")
        return []
    except Exception as e:
        logger.error(f"스레드 메시지 조회 중 예외: {e}")
        return []


def _extract_bot_response_summary(msg: dict, bot_user_id: str) -> str:
    """
    봇 메시지에서 요약 + SQL 추출

    Args:
        msg: Slack 메시지 딕셔너리
        bot_user_id: 봇 User ID

    Returns:
        요약 + SQL 코드 또는 None (봇 메시지 아닐 경우)
    """
    # 봇 메시지 체크 (user 필드 또는 bot_id 필드)
    user = msg.get('user')
    is_bot = (user == bot_user_id or
              msg.get('bot_id') is not None or
              msg.get('subtype') == 'bot_message')

    logger.info(f"[CONTEXT_DEBUG] 메시지 체크: ts={msg.get('ts')}, user={user}, bot_id={msg.get('bot_id')}, subtype={msg.get('subtype')}, is_bot={is_bot}, bot_user_id={bot_user_id}")

    if not is_bot:
        return None

    # 파일 공유 메시지 제외 (파일 업로드는 별도 메시지로 생성됨)
    if msg.get('subtype') == 'file_share' or 'files' in msg:
        logger.info(f"[CONTEXT_DEBUG] 파일 공유 메시지 제외: ts={msg.get('ts')}")
        return ""  # 빈 문자열 반환 → format_thread_context에서 제외됨

    # blocks 추출 (디버그 로그 제거)
    text = ""
    if 'blocks' in msg:
        text = _extract_text_from_blocks(msg['blocks'])

    # 폴백 1: text 필드
    if not text:
        text = msg.get('text', '')

    # 임시 메시지인지 확인 (chat_update 반영 전 감지)
    is_temp_message = False
    if text:
        # 패턴 1: 고정 문자열 (완전 일치)
        if text.strip() in ['답변 작성 중...', '데이터 조회 중...']:
            is_temp_message = True
        # 패턴 2: 접미사 매칭 ("파일 3개 처리 중..." 등)
        elif text.strip().endswith('처리 중...'):
            is_temp_message = True

    # 폴백 2: 로컬 캐시 조회 (임시 메시지이거나 비어있을 때)
    # 핵심 수정: 임시 메시지도 로컬 캐시에서 실제 응답을 찾도록 함
    if is_temp_message or not text:
        from threads.cache import get_cached_bot_response
        msg_ts = msg.get('ts')
        logger.info(f"[CONTEXT_DEBUG] 로컬 캐시 조회 시도: ts={msg_ts}, is_temp={is_temp_message}, text_len={len(text) if text else 0}")
        cached_text = get_cached_bot_response(msg_ts)
        if cached_text:
            logger.info(f"[CONTEXT] 봇 응답 캐시 히트: {len(cached_text)} chars")
            text = cached_text
            is_temp_message = False  # 캐시에서 실제 응답 찾음
        else:
            logger.info(f"[CONTEXT_DEBUG] 캐시 미스: ts={msg_ts}")

    # 여전히 비어있거나 임시 메시지면 빈 문자열 반환
    if not text or is_temp_message:
        return ""

    # SQL 코드 블록 추출 (이제 blocks에서 추출된 텍스트에서 찾음)
    sql_blocks = SQL_BLOCK_PATTERN.findall(text)
    sql_code = '\n'.join(sql_blocks) if sql_blocks else ''

    # 응답 요약 (500자)
    text_summary = text[:THREAD_MESSAGE_MAX_LENGTH]
    if len(text) > THREAD_MESSAGE_MAX_LENGTH:
        text_summary += '...'

    # SQL 코드는 트렁케이트 안 함 (중요 정보)
    if sql_code:
        return f"{text_summary}\n\n[실행한 쿼리]\n```sql\n{sql_code}\n```"
    else:
        return text_summary


def format_thread_context(
    messages: List[Dict[str, Any]],
    bot_user_id: str,
    current_message_ts: str
) -> str:
    """
    스레드 메시지를 Claude 프롬프트 형식으로 변환

    Args:
        messages: 스레드 메시지 리스트
        bot_user_id: 봇 User ID (봇 메시지 구분용)
        current_message_ts: 현재 메시지 타임스탬프 (제외용)

    Returns:
        XML 형식의 대화 맥락 문자열
    """
    context_lines = [
        "<thread_conversation>",
        "아래는 이 스레드의 이전 대화입니다.",
        ""
    ]

    # 유효한 메시지만 수집 (역순으로 처리하여 최근 메시지 우선)
    valid_entries = []

    for msg in reversed(messages):
        # 최대 개수 체크
        if len(valid_entries) >= THREAD_CONTEXT_MAX_MESSAGES:
            break

        # 현재 메시지는 제외
        if msg.get('ts') == current_message_ts:
            continue

        # 삭제된 메시지 제외
        if msg.get("subtype") == "message_deleted":
            continue

        user = msg.get('user', 'unknown')
        text = msg.get('text', '')
        ts = msg.get('ts', '')

        # 타임스탬프를 시간으로 변환
        try:
            dt = datetime.fromtimestamp(float(ts))
            time_str = dt.strftime('%H:%M')
        except:
            time_str = '??:??'

        # 봇 메시지 처리 (user 필드 또는 bot_id 필드로 구분)
        is_bot_message = (user == bot_user_id or
                          msg.get('bot_id') is not None or
                          msg.get('subtype') == 'bot_message')

        if is_bot_message:
            bot_summary = _extract_bot_response_summary(msg, bot_user_id)
            if bot_summary is None:
                # 봇 메시지 아님 (is_bot_message와 모순, 방어 코드)
                continue
            if not bot_summary:
                # 빈 메시지 또는 임시 메시지 → 맥락에서 완전히 제외
                continue

            # 정상 요약 표시
            valid_entries.append((time_str, "봇", bot_summary))
        else:
            # 사용자 메시지 트렁케이트
            text_truncated = text[:THREAD_MESSAGE_MAX_LENGTH]
            if len(text) > THREAD_MESSAGE_MAX_LENGTH:
                text_truncated += '...'

            valid_entries.append((time_str, "사용자", text_truncated))

    # 역순으로 수집했으므로 다시 정순으로 변환 (오래된 것 → 최근 순)
    for time_str, role, content in reversed(valid_entries):
        context_lines.append(f"[메시지]")
        context_lines.append(f"{role}: {content}")
        context_lines.append(f"시간: {time_str}")
        context_lines.append("")

    context_lines.append("</thread_conversation>")

    return "\n".join(context_lines)


def get_thread_context(
    client: WebClient,
    channel: str,
    thread_ts: str,
    bot_user_id: str,
    current_message_ts: str
) -> str:
    """
    스레드 기반 맥락 문자열 반환 (캐싱 포함)

    Args:
        client: Slack WebClient
        channel: 채널 ID
        thread_ts: 스레드 타임스탬프
        bot_user_id: 봇 User ID
        current_message_ts: 현재 메시지 타임스탬프

    Returns:
        포맷된 맥락 문자열 또는 빈 문자열 (실패 시)
    """
    from threads.cache import get_cached_context, set_cached_context
    import time

    try:
        # 1. API 호출로 메시지 조회 (락 없이 먼저 호출)
        start = time.time()
        messages = get_thread_messages(client, channel, thread_ts)
        api_time = (time.time() - start) * 1000

        if len(messages) < 2:
            logger.info(f"스레드 맥락 없음 (메시지 {len(messages)}개)")
            return ""  # 맥락 불필요 (메시지 1개 이하)

        # 2. 최신 메시지 타임스탬프
        last_message_ts = messages[-1]['ts']

        # 3. 캐시 확인 (last_message_ts 포함) - Double-check locking (1차)
        cached = get_cached_context(thread_ts, last_message_ts)
        if cached is not None:
            logger.info(f"[캐시 히트] thread_ts={thread_ts}, last_ts={last_message_ts}")
            return cached

        # 4. 락 획득 후 2차 확인 (race condition 방지)
        with _api_locks_lock:
            if thread_ts not in _api_locks:
                _api_locks[thread_ts] = threading.Lock()
            lock = _api_locks[thread_ts]

        with lock:
            # 2차 캐시 확인
            cached = get_cached_context(thread_ts, last_message_ts)
            if cached is not None:
                logger.info(f"[캐시 히트 (2차)] thread_ts={thread_ts}")
                return cached

            # 5. 포맷팅
            context = format_thread_context(messages, bot_user_id, current_message_ts)

            # 6. 캐싱
            set_cached_context(thread_ts, last_message_ts, context)
            logger.info(
                f"[캐시 저장] thread_ts={thread_ts}, last_ts={last_message_ts}, "
                f"메시지={len(messages)}개, API={api_time:.0f}ms, 길이={len(context)} chars"
            )

            return context

    except SlackApiError as e:
        if e.response.get('error') == 'ratelimited':
            logger.error(f"Slack API rate limit 초과")
        else:
            logger.error(f"스레드 맥락 API 실패: {e}")
        return ""
    except Exception as e:
        logger.error(f"스레드 맥락 로드 실패: {e}")
        return ""
