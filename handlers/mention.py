"""
Slack 멘션 핸들러 모듈

@nl2sql 멘션 이벤트를 처리합니다.
"""
from __future__ import annotations

import json
import logging
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Lock
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from slack_bolt import Say
    from slack_sdk import WebClient

from config.user_config import is_user_allowed
from config.constants import REQUEST_LOG_ENABLED, REQUEST_LOG_FILE
from utils.slack_blocks import (
    error_blocks,
    loading_blocks,
    permission_denied_blocks,
    queue_full_blocks,
)
# sessions.manager 제거됨 (스레드 기반 시스템으로 전환)

logger = logging.getLogger('nl2sql')


def _get_project_path() -> str:
    """프로젝트 경로 자동 감지"""
    if env_path := os.environ.get("NL2SQL_PROJECT_PATH"):
        return env_path
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _log_request(
    request_id: str,
    user_id: str,
    query: str,
    has_files: bool
) -> None:
    """
    수신된 요청을 JSONL 파일에 기록 (패턴 분석용)
    """
    if not REQUEST_LOG_ENABLED:
        return

    try:
        project_path = _get_project_path()
        log_path = os.path.join(project_path, REQUEST_LOG_FILE)
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "user_id": user_id,
            "query": query,
            "query_length": len(query),
            "has_files": has_files,
            "request_id": request_id
        }

        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(log_entry, ensure_ascii=False) + '\n')

        logger.debug(f"[{request_id}] 요청 로그 기록 완료")
    except Exception as e:
        logger.warning(f"[{request_id}] 요청 로그 기록 실패: {e}")


def create_handle_mention(
    executor: ThreadPoolExecutor,
    active_requests: dict[str, dict],
    active_requests_lock: Lock,
    request_queue_size: int,
    bot_user_id: str
) -> Callable[[dict, Say, WebClient], None]:
    """
    handle_mention 핸들러 팩토리 함수

    Args:
        executor: ThreadPoolExecutor 인스턴스
        active_requests: 활성 요청 딕셔너리
        active_requests_lock: 요청 딕셔너리 락
        request_queue_size: 최대 대기열 크기

    Returns:
        handle_mention 핸들러 함수
    """
    # 순환 임포트 방지를 위해 함수 내에서 임포트
    from claude.runner import run_claude_code_wrapper

    def handle_mention(event: dict, say: Say, client: WebClient) -> None:
        user_id = event['user']
        request_id = str(uuid.uuid4())[:8]
        event_ts = event.get('event_ts', 'unknown')
        client_msg_id = event.get('client_msg_id', 'unknown')

        # 스레드 정보 추출
        message_ts = event['ts']
        thread_ts = event.get('thread_ts')  # None이면 일반 멘션, 있으면 스레드 멘션

        logger.info(f"[{request_id}] 요청 수신 - 사용자: {user_id}, thread_ts={thread_ts}, event_ts={event_ts}")

        # 권한 체크 (외부 설정 파일 사용)
        if not is_user_allowed(user_id):
            logger.warning(f"[{request_id}] 권한 없는 사용자 접근 시도: {user_id}")
            say(
                text="권한이 없습니다",
                blocks=permission_denied_blocks(user_id),
                thread_ts=event['ts']
            )
            return

        # 쿼리 파싱
        text = event['text']
        query = text.split('>', 1)[1].strip() if '>' in text else text
        channel = event['channel']

        # 대화 초기화 명령어 처리
        if query.strip().lower() == 'clear':
            # 스레드 기반 맥락에는 clear 불필요
            if thread_ts:
                say(
                    text=(
                        "💡 스레드 기반 시스템에서는 `clear`가 필요 없습니다!\n\n"
                        "• 스레드 내: 자동으로 이전 대화 참조\n"
                        "• 새 주제: 스레드 밖에서 새로 멘션하세요\n"
                        "• 맥락 초기화: 새 스레드 시작"
                    ),
                    thread_ts=event['ts']
                )
            else:
                say(
                    text="일반 멘션에는 맥락이 저장되지 않습니다. 항상 깨끗한 새 대화로 시작합니다.",
                    thread_ts=event['ts']
                )
            logger.info(f"[{request_id}] clear 명령 호출됨 (스레드 기반 시스템)")
            return

        # 첨부 파일 확인
        files = event.get('files', [])
        file_count = len(files)

        logger.info(f"[{request_id}] 쿼리: {query[:50]}... / 첨부파일: {file_count}개")

        # 요청 로그 기록 (패턴 분석용)
        _log_request(request_id, user_id, query, file_count > 0)

        # 대기열 확인 및 작업 등록을 원자적으로 처리 (Race Condition 방지)
        with active_requests_lock:
            current_queue_size = len(active_requests)
            if current_queue_size >= request_queue_size:
                logger.warning(f"[{request_id}] 대기열 초과 - 현재 대기: {current_queue_size}")
                say(
                    text="요청이 많아서 잠시 후에 다시 시도해주세요",
                    blocks=queue_full_blocks(user_id, current_queue_size),
                    thread_ts=event['ts']
                )
                return

            # 작업 제출 전에 미리 active_requests에 등록 (Race Condition 방지)
            active_requests[request_id] = {
                'user_id': user_id,
                'channel': channel,
                'start_time': time.time(),
                'status': 'pending'
            }

        # 초기 메시지 (사용자 메시지의 스레드로 전송)
        message_ts = event['ts']
        if file_count > 0:
            loading_text = f"파일 {file_count}개 처리 중..."
        else:
            loading_text = "답변 작성 중..."

        response = say(
            text=loading_text,
            blocks=loading_blocks(loading_text),
            thread_ts=message_ts
        )

        initial_ts = response['ts']

        # ThreadPoolExecutor를 통해 실행
        # Lock 해제 후 실제 작업 제출
        try:
            executor.submit(
                run_claude_code_wrapper,
                query,
                client,
                channel,
                initial_ts,
                files if file_count > 0 else None,
                request_id,
                user_id,
                active_requests,
                active_requests_lock,
                thread_ts=thread_ts,
                message_ts=message_ts
            )
            logger.info(f"[{request_id}] 작업 제출 완료")
        except Exception as e:
            # 제출 실패 시 active_requests에서 제거
            with active_requests_lock:
                active_requests.pop(request_id, None)
            logger.error(f"[{request_id}] 작업 제출 실패: {e}")
            client.chat_update(
                channel=channel,
                ts=initial_ts,
                thread_ts=initial_ts,
                text="오류가 발생했어요",
                blocks=error_blocks(user_id, "요청 처리 실패")
            )

    return handle_mention
