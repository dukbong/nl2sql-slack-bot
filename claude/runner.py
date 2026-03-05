"""
Claude CLI 실행 모듈

Claude CLI를 실행하고 결과를 처리합니다.
SPOF 해소를 위한 폴백 전략 포함.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import stat
import subprocess
import time
import uuid
from datetime import datetime
from threading import Lock
from typing import TYPE_CHECKING, Optional, List, Dict, Any

if TYPE_CHECKING:
    from slack_sdk import WebClient

from config.constants import (
    RAG_ENABLED,
    RAG_TOP_K,
    RAG_RERANK_ENABLED,
    CLAUDE_TIMEOUT_SEC,
    CLAUDE_DEBUG_ENABLED,
    CLAUDE_DEBUG_FILE,
    RESPONSE_SUMMARY_MAX_LENGTH,
    QUERY_LOG_ENABLED,
    QUERY_LOG_FILE,
    QUERY_LOG_MAX_LENGTH,
)

# Hybrid 설정 (없을 수 있으므로 예외 처리)
try:
    from config.constants import (
        RAG_HYBRID_ENABLED,
        RAG_HYBRID_BM25_WEIGHT,
        RAG_HYBRID_VECTOR_WEIGHT,
    )
except ImportError:
    RAG_HYBRID_ENABLED = False
    RAG_HYBRID_BM25_WEIGHT = 0.3
    RAG_HYBRID_VECTOR_WEIGHT = 0.7

# 폴백 설정
try:
    from config.constants import (
        FALLBACK_ENABLED,
        FALLBACK_MIN_SCORE,
    )
except ImportError:
    FALLBACK_ENABLED = True  # 기본값: 폴백 활성화
    FALLBACK_MIN_SCORE = 0.8  # 폴백 시 최소 유사도 점수

# sessions.manager 제거됨 (스레드 기반 시스템으로 전환)
from utils.formatters import format_response, classify_error
from utils.file_handler import download_slack_files, upload_files_to_slack
from utils.slack_blocks import error_blocks

logger = logging.getLogger('nl2sql')


# =============================================================================
# 폴백 전략 클래스
# =============================================================================

class RAGFallbackRunner:
    """
    Claude CLI 실패 시 RAG 기반 폴백 전략

    Claude 없이 가장 유사한 쿼리 예제를 반환합니다 (Graceful Degradation).
    """

    def __init__(self, min_score: float = FALLBACK_MIN_SCORE):
        """
        Args:
            min_score: 폴백 시 최소 유사도 점수 (0~1)
        """
        self.min_score = min_score

    def generate_fallback_response(
        self,
        query: str,
        similar_examples: Optional[List[Dict[str, Any]]] = None
    ) -> Optional[str]:
        """
        RAG 기반 폴백 응답 생성

        Args:
            query: 사용자 질문
            similar_examples: 이미 검색된 유사 예제 (없으면 새로 검색)

        Returns:
            폴백 응답 문자열 또는 None
        """
        # 유사 예제가 없으면 검색
        if similar_examples is None:
            similar_examples = self._search_similar(query)

        if not similar_examples:
            logger.warning("폴백 응답 생성 실패: 유사 예제 없음")
            return None

        # 최고 점수 예제 선택
        best_example = similar_examples[0]
        best_score = best_example.get('score', 0)

        # 점수가 임계값 미만이면 폴백 거부
        if best_score < self.min_score:
            logger.warning(f"폴백 응답 거부: 유사도 점수 부족 ({best_score:.2f} < {self.min_score})")
            return None

        # 폴백 응답 생성
        sql = best_example.get('query', '')
        original_question = best_example.get('question', '').split('\n')[0]
        category = best_example.get('category', '기타')

        fallback_response = f"""[자동 응답 - Claude 일시 장애]

유사한 쿼리를 기반으로 자동 생성된 응답입니다.
정확도가 다소 낮을 수 있으니 결과를 확인해 주세요.

**참고 질문**: {original_question}
**카테고리**: {category}
**유사도**: {best_score:.2%}

```sql
{sql}
```

이 쿼리를 직접 실행하시거나, 잠시 후 다시 질문해 주세요."""

        logger.info(f"폴백 응답 생성: 유사도 {best_score:.2%}")
        return fallback_response

    def _search_similar(self, query: str) -> List[Dict[str, Any]]:
        """유사 예제 검색"""
        try:
            if RAG_HYBRID_ENABLED and RAG_RERANK_ENABLED:
                from rag.reranker import search_hybrid_with_rerank
                return search_hybrid_with_rerank(
                    query,
                    top_k=1,
                    bm25_weight=RAG_HYBRID_BM25_WEIGHT,
                    vector_weight=RAG_HYBRID_VECTOR_WEIGHT
                )
            elif RAG_HYBRID_ENABLED:
                from rag.vector_store import search_hybrid
                return search_hybrid(
                    query,
                    top_k=1,
                    bm25_weight=RAG_HYBRID_BM25_WEIGHT,
                    vector_weight=RAG_HYBRID_VECTOR_WEIGHT
                )
            elif RAG_RERANK_ENABLED:
                from rag.reranker import search_similar_with_rerank
                return search_similar_with_rerank(query, top_k=1)
            else:
                from rag.vector_store import search_similar
                return search_similar(query, top_k=1)
        except Exception as e:
            logger.error(f"폴백 RAG 검색 실패: {e}")
            return []


# 전역 폴백 인스턴스
_fallback_runner = RAGFallbackRunner() if FALLBACK_ENABLED else None


def _mask_sensitive_data(text: str) -> str:
    """민감정보 마스킹 처리"""
    if not text:
        return text

    masked = text

    # 전화번호: 010-1234-5678 → 010-****-5678
    masked = re.sub(r'(01[0-9])[- ]?(\d{3,4})[- ]?(\d{4})', r'\1-****-\3', masked)

    # 이메일: user@example.com → u***@example.com
    masked = re.sub(r'([a-zA-Z0-9])[a-zA-Z0-9._%+-]*@([a-zA-Z0-9.-]+\.[a-zA-Z]{2,})', r'\1***@\2', masked)

    # 카드번호: 1234-5678-9012-3456 → 1234-****-****-3456
    masked = re.sub(r'(\d{4})[- ]?(\d{4})[- ]?(\d{4})[- ]?(\d{4})', r'\1-****-****-\4', masked)

    # 주민등록번호: 123456-1234567 → 123456-*******
    masked = re.sub(r'(\d{6})[- ]?(\d{7})', r'\1-*******', masked)

    return masked


def _get_project_path() -> str:
    """프로젝트 경로 자동 감지"""
    if env_path := os.environ.get("NL2SQL_PROJECT_PATH"):
        return env_path
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _get_claude_path() -> str:
    """Claude CLI 경로"""
    return os.environ.get("CLAUDE_PATH", shutil.which("claude") or "/usr/local/bin/claude")


PROJECT_PATH = _get_project_path()
CLAUDE_PATH = _get_claude_path()


def _log_successful_query(
    question: str,
    response: str,
    user_id: str | None,
    request_id: str,
    elapsed_time: float,
    rag_matched: bool = False,
    rag_top_score: float | None = None,
    response_type: str = "success"
) -> None:
    """
    성공한 쿼리를 JSONL 파일에 기록 (queries.yaml 자동 추가용)

    기록 형식:
    {"question": "...", "response": "...", "user_id": "...", "request_id": "...", "timestamp": "...",
     "rag_matched": true/false, "rag_top_score": 0.85, "response_type": "success"}
    """
    if not QUERY_LOG_ENABLED:
        return

    try:
        log_path = os.path.join(PROJECT_PATH, QUERY_LOG_FILE)

        # 민감정보 마스킹
        masked_question = _mask_sensitive_data(question)
        masked_response = _mask_sensitive_data(response)

        # 응답 길이 제한
        if len(masked_response) > QUERY_LOG_MAX_LENGTH:
            masked_response = masked_response[:QUERY_LOG_MAX_LENGTH] + "...[truncated]"

        log_entry = {
            "question": masked_question,
            "response": masked_response,
            "user_id": user_id,
            "request_id": request_id,
            "elapsed_time": round(elapsed_time, 2),
            "timestamp": datetime.now().isoformat(),
            "rag_matched": rag_matched,
            "rag_top_score": round(rag_top_score, 4) if rag_top_score is not None else None,
            "response_type": response_type
        }

        file_exists = os.path.exists(log_path)
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(log_entry, ensure_ascii=False) + '\n')

        # 새로 생성된 파일은 소유자만 읽기/쓰기 가능 (0o600)
        if not file_exists:
            os.chmod(log_path, stat.S_IRUSR | stat.S_IWUSR)

        logger.info(f"[{request_id}] 쿼리 로그 기록 완료")
    except Exception as e:
        logger.warning(f"[{request_id}] 쿼리 로그 기록 실패: {e}")


def run_claude_code(
    query: str,
    client: WebClient,
    channel: str,
    initial_ts: str,
    files: list[dict] | None = None,
    request_id: str | None = None,
    user_id: str | None = None,
    thread_ts: str | None = None,
    message_ts: str | None = None
) -> None:
    """
    Claude CLI 실행하고 예쁘게 포맷팅된 응답 전송
    """
    if request_id is None:
        request_id = str(uuid.uuid4())[:8]

    start_time = time.time()
    downloaded_files = []
    temp_dir = None
    request_dir = None

    logger.info(f"[{request_id}] 작업 시작 - 쿼리: {query[:50]}...")

    try:
        # 요청별 고유 디렉토리 생성
        tmp_base = os.path.join(PROJECT_PATH, "tmp")
        os.makedirs(tmp_base, exist_ok=True)
        request_dir = os.path.join(tmp_base, f"request_{request_id}")
        os.makedirs(request_dir, exist_ok=True)
        logger.info(f"[{request_id}] 요청 디렉토리 생성: {request_dir}")

        # tmp 디렉토리의 기존 파일 목록 저장 (백업용)
        before_files_tmp = set(os.listdir(tmp_base)) if os.path.exists(tmp_base) else set()

        # 파일이 있으면 다운로드 후 프롬프트에 추가
        if files:
            downloaded_files, temp_dir = download_slack_files(files, client)
            if downloaded_files:
                file_paths_text = "\n\n첨부 파일:\n" + "\n".join([f"- {path}" for path in downloaded_files])
                query = query + file_paths_text
            else:
                # 파일이 있었지만 모두 빈 파일이었던 경우
                client.chat_postMessage(
                    channel=channel,
                    thread_ts=initial_ts,
                    text="첨부드릴 파일이 없습니다."
                )

        # 환경 변수 설정
        env = os.environ.copy()
        env['NL2SQL_REQUEST_DIR'] = request_dir
        env['NL2SQL_REQUEST_ID'] = request_id

        # 스레드 맥락 로드 (Feature Flag 적용)
        from config.constants import USE_THREAD_CONTEXT
        from slack_sdk.errors import SlackApiError

        context_string = ""
        use_thread = USE_THREAD_CONTEXT and thread_ts  # Feature flag + 스레드 여부

        if use_thread:
            # 스레드 멘션 → 스레드 맥락 조회
            try:
                from config.runtime import RuntimeConfig
                bot_user_id = RuntimeConfig.BOT_USER_ID or ""
                if not bot_user_id:
                    logger.warning(f"[{request_id}] BOT_USER_ID 없음, 봇 응답 요약 불가")

                from threads.manager import get_thread_context
                context_string = get_thread_context(
                    client, channel, thread_ts, bot_user_id, message_ts
                )
                if context_string:
                    logger.info(f"[{request_id}] 스레드 맥락 로드: {len(context_string)} chars")
                else:
                    logger.info(f"[{request_id}] 스레드 맥락 없음 (첫 메시지)")
            except SlackApiError as e:
                if e.response.get('error') == 'ratelimited':
                    logger.error(f"[{request_id}] Slack API rate limit 초과")
                else:
                    logger.error(f"[{request_id}] 스레드 맥락 API 실패: {e}")
                context_string = ""
            except Exception as e:
                logger.error(f"[{request_id}] 스레드 맥락 로드 실패: {e}")
                context_string = ""
        else:
            # 일반 멘션 또는 feature flag OFF → 맥락 없음
            logger.info(f"[{request_id}] 맥락 없음 (thread={bool(thread_ts)}, flag={USE_THREAD_CONTEXT})")
            context_string = ""

        # RAG: 유사한 쿼리 예제 검색
        rag_context = ""
        rag_matched = False
        rag_top_score = None
        if RAG_ENABLED:
            try:
                from rag.vector_store import format_examples_for_prompt

                similar_examples = []

                # Hybrid Search + Rerank 사용 (최상위 우선)
                if RAG_HYBRID_ENABLED and RAG_RERANK_ENABLED:
                    from rag.reranker import search_hybrid_with_rerank
                    similar_examples = search_hybrid_with_rerank(
                        query,
                        top_k=RAG_TOP_K,
                        bm25_weight=RAG_HYBRID_BM25_WEIGHT,
                        vector_weight=RAG_HYBRID_VECTOR_WEIGHT
                    )
                    logger.info(f"[{request_id}] RAG (Hybrid+Rerank): {len(similar_examples)}개 검색됨")
                # Hybrid Search만 사용
                elif RAG_HYBRID_ENABLED:
                    from rag.vector_store import search_hybrid
                    similar_examples = search_hybrid(
                        query,
                        top_k=RAG_TOP_K,
                        bm25_weight=RAG_HYBRID_BM25_WEIGHT,
                        vector_weight=RAG_HYBRID_VECTOR_WEIGHT
                    )
                    logger.info(f"[{request_id}] RAG (Hybrid): {len(similar_examples)}개 검색됨")
                # Rerank만 사용
                elif RAG_RERANK_ENABLED:
                    from rag.reranker import search_similar_with_rerank
                    similar_examples = search_similar_with_rerank(query, top_k=RAG_TOP_K)
                    logger.info(f"[{request_id}] RAG (Rerank): {len(similar_examples)}개 검색됨")
                # 기본 벡터 검색
                else:
                    from rag.vector_store import search_similar
                    similar_examples = search_similar(query, top_k=RAG_TOP_K)
                    logger.info(f"[{request_id}] RAG (Vector): {len(similar_examples)}개 검색됨")

                if similar_examples:
                    rag_context = format_examples_for_prompt(similar_examples)
                    rag_matched = True
                    # 최고 유사도 점수 추출
                    rag_top_score = max(ex.get('score', 0) for ex in similar_examples)
            except Exception as e:
                logger.error(f"[{request_id}] RAG 검색 실패: {e}")
                # RAG 실패해도 계속 진행 (기본 동작)

        # 후속 질문 처리 지시사항 추가
        follow_up_instruction = ""
        if context_string:
            follow_up_instruction = (
                "\n\n**중요 - 후속 질문 처리**:\n"
                "현재 질문에 '그중에', '그거', '아까', '방금', '원화만', 'USD만' 등 지시어가 있으면:\n"
                "1. 이전 대화의 모든 조건(날짜, 상태, 테이블 등)을 유지하면서\n"
                "2. 새로운 조건(필터, 정렬 등)을 추가하여 하나의 완전한 SQL 쿼리를 생성하세요.\n"
                "3. **반드시 mariadb-cli skill을 사용하여 쿼리를 실행하고 결과를 반환하세요.**\n"
                "4. 쿼리만 보여주고 실행하지 않으면 안 됩니다!\n"
            )

        # 쿼리에 요청별 디렉토리 정보 및 스레드 컨텍스트 추가
        query_with_context = f"{rag_context}{context_string}{follow_up_instruction}{query}\n\n[시스템 정보: 파일 출력 시 다음 디렉토리를 사용하세요: {request_dir}]"

        cmd = [CLAUDE_PATH, '-p', query_with_context, '--model', 'sonnet']

        # 디버그 로그 활성화 (Claude 내부 동작 추적)
        if CLAUDE_DEBUG_ENABLED:
            debug_log_path = os.path.join(PROJECT_PATH, CLAUDE_DEBUG_FILE)
            # 디렉토리가 없으면 생성
            os.makedirs(os.path.dirname(debug_log_path), exist_ok=True)
            cmd.extend(['--debug-file', debug_log_path])
            logger.info(f"[{request_id}] Claude 디버그 로그: {debug_log_path}")

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=CLAUDE_TIMEOUT_SEC,
            env=env,
            cwd=PROJECT_PATH
        )

        elapsed_time = time.time() - start_time
        output = result.stdout if result.stdout else result.stderr
        logger.info(f"[{request_id}] Claude 실행 완료 - {elapsed_time:.1f}초 소요")

        if not output or not output.strip():
            logger.warning(f"[{request_id}] 빈 응답 반환됨")
            client.chat_update(
                channel=channel,
                ts=initial_ts,
                thread_ts=initial_ts,
                text="응답이 비어있습니다",
                blocks=error_blocks(user_id, "응답이 비어있습니다.")
            )
            return

        # 요청별 디렉토리에서 생성된 파일 업로드
        uploaded_files = upload_files_to_slack(
            request_dir, client, channel, initial_ts, request_id
        )
        if uploaded_files:
            logger.info(f"[{request_id}] 요청 디렉토리에서 업로드된 파일: {uploaded_files}")

        # 백업: tmp/ 디렉토리에서도 새로 생성된 파일 확인 (기존 스킬 호환성)
        tmp_dir = os.path.join(PROJECT_PATH, "tmp")
        uploaded_files_tmp = upload_files_to_slack(
            tmp_dir, client, channel, initial_ts, request_id,
            exclude_files=before_files_tmp
        )
        if uploaded_files_tmp:
            logger.info(f"[{request_id}] tmp 디렉토리에서 업로드된 파일: {uploaded_files_tmp}")
            uploaded_files.extend(uploaded_files_tmp)

        blocks = format_response(output, elapsed_time, user_id)

        # 응답 요약 생성 (text 필드용 - blocks 추출 실패 대비)
        import re
        summary = output[:500]  # 처음 500자
        sql_blocks = re.findall(r'```sql\s*\n(.*?)\n```', output, re.DOTALL)
        if sql_blocks:
            sql_preview = sql_blocks[0][:300]  # SQL 최대 300자
            summary += f"\n\n[실행한 쿼리]\n```sql\n{sql_preview}\n```"

        # 변수 생성 (캐시 저장을 위해 필요)
        summary_text = summary[:3000]

        # chat_update 호출 (변수 사용)
        client.chat_update(
            channel=channel,
            ts=initial_ts,
            thread_ts=initial_ts,
            text=summary_text,  # inline 대신 변수 사용
            blocks=blocks
        )

        # 로컬 캐시에 저장 (핵심 해결책)
        from threads.cache import cache_bot_response
        cache_bot_response(initial_ts, summary_text)
        logger.info(f"[{request_id}] 응답 캐시 저장: ts={initial_ts}, {len(summary_text)} chars")

        # 세션 시스템 제거됨 (스레드 기반 맥락으로 전환)

        # 성공한 쿼리 로그 기록 (queries.yaml 자동 추가용)
        _log_successful_query(
            query, output, user_id, request_id, elapsed_time,
            rag_matched=rag_matched,
            rag_top_score=rag_top_score,
            response_type="success"
        )

        logger.info(f"[{request_id}] 작업 완료 - {elapsed_time:.1f}초")

    except subprocess.TimeoutExpired:
        # 타임아웃이 None으로 설정되어 있으므로 이 블록은 실행되지 않음
        # 하지만 안전을 위해 코드는 유지
        elapsed_time = time.time() - start_time
        logger.error(f"[{request_id}] 예상치 못한 타임아웃 발생 (timeout={CLAUDE_TIMEOUT_SEC})")

        # 폴백 시도
        if FALLBACK_ENABLED and _fallback_runner:
            logger.info(f"[{request_id}] 폴백 전략 시도...")
            fallback_response = _fallback_runner.generate_fallback_response(
                query,
                similar_examples=similar_examples if 'similar_examples' in dir() else None
            )
            if fallback_response:
                logger.info(f"[{request_id}] 폴백 응답 생성 성공")
                blocks = format_response(fallback_response, elapsed_time, user_id)
                client.chat_update(
                    channel=channel,
                    ts=initial_ts,
                    thread_ts=initial_ts,
                    text=f"자동 응답 ({elapsed_time:.1f}초)",
                    blocks=blocks
                )
                _log_successful_query(
                    query, fallback_response, user_id, request_id, elapsed_time,
                    rag_matched=True,
                    rag_top_score=None,
                    response_type="fallback_timeout"
                )
                return

        client.chat_update(
            channel=channel,
            ts=initial_ts,
            thread_ts=initial_ts,
            text="예상치 못한 시간 초과 오류",
            blocks=error_blocks(user_id, "예상치 못한 시간 초과 오류가 발생했습니다.")
        )

    except FileNotFoundError as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[{request_id}] Claude CLI 미발견: {e}")

        # 폴백 시도
        if FALLBACK_ENABLED and _fallback_runner:
            logger.info(f"[{request_id}] 폴백 전략 시도 (CLI 미발견)...")
            fallback_response = _fallback_runner.generate_fallback_response(
                query,
                similar_examples=similar_examples if 'similar_examples' in dir() else None
            )
            if fallback_response:
                logger.info(f"[{request_id}] 폴백 응답 생성 성공")
                blocks = format_response(fallback_response, elapsed_time, user_id)
                client.chat_update(
                    channel=channel,
                    ts=initial_ts,
                    thread_ts=initial_ts,
                    text=f"자동 응답 ({elapsed_time:.1f}초)",
                    blocks=blocks
                )
                _log_successful_query(
                    query, fallback_response, user_id, request_id, elapsed_time,
                    rag_matched=True,
                    rag_top_score=None,
                    response_type="fallback_cli_error"
                )
                return

        client.chat_update(
            channel=channel,
            ts=initial_ts,
            thread_ts=initial_ts,
            text="시스템 오류",
            blocks=error_blocks(user_id, "Claude CLI를 찾을 수 없습니다. 관리자에게 문의하세요.")
        )

    except Exception as e:
        elapsed_time = time.time() - start_time
        error_str = str(e)
        user_friendly_msg = classify_error(error_str)
        logger.error(f"[{request_id}] 에러 발생: {error_str}")

        # 폴백 시도 (일부 에러에 대해)
        if FALLBACK_ENABLED and _fallback_runner and 'subprocess' in error_str.lower():
            logger.info(f"[{request_id}] 폴백 전략 시도 (subprocess 에러)...")
            fallback_response = _fallback_runner.generate_fallback_response(
                query,
                similar_examples=similar_examples if 'similar_examples' in dir() else None
            )
            if fallback_response:
                logger.info(f"[{request_id}] 폴백 응답 생성 성공")
                blocks = format_response(fallback_response, elapsed_time, user_id)
                client.chat_update(
                    channel=channel,
                    ts=initial_ts,
                    thread_ts=initial_ts,
                    text=f"자동 응답 ({elapsed_time:.1f}초)",
                    blocks=blocks
                )
                _log_successful_query(
                    query, fallback_response, user_id, request_id, elapsed_time,
                    rag_matched=True,
                    rag_top_score=None,
                    response_type="fallback_error"
                )
                return

        detail = f"{elapsed_time:.1f}초 | 상세: `{error_str[:100]}...`" if len(error_str) > 100 else f"{elapsed_time:.1f}초 | 상세: `{error_str}`"
        client.chat_update(
            channel=channel,
            ts=initial_ts,
            thread_ts=initial_ts,
            text="오류 발생",
            blocks=error_blocks(user_id, f"오류 발생\n\n{user_friendly_msg}", detail)
        )
    finally:
        # 임시 파일 정리
        if temp_dir and os.path.exists(temp_dir):
            try:
                shutil.rmtree(temp_dir)
            except Exception as e:
                logger.warning(f"[{request_id}] 임시 디렉토리 정리 실패: {e}")
        # 요청별 디렉토리 정리
        if request_dir and os.path.exists(request_dir):
            try:
                shutil.rmtree(request_dir)
                logger.info(f"[{request_id}] 요청 디렉토리 정리 완료")
            except Exception as e:
                logger.warning(f"[{request_id}] 요청 디렉토리 정리 실패: {e}")


def run_claude_code_wrapper(
    query: str,
    client: WebClient,
    channel: str,
    initial_ts: str,
    files: list[dict] | None,
    request_id: str,
    user_id: str,
    active_requests: dict[str, dict],
    active_requests_lock: Lock,
    thread_ts: str | None = None,
    message_ts: str | None = None
) -> None:
    """
    run_claude_code 래퍼 - 요청 상태 추적 및 정리
    """
    try:
        # 상태를 'running'으로 업데이트 (이미 handle_mention에서 등록됨)
        with active_requests_lock:
            if request_id in active_requests:
                active_requests[request_id]['status'] = 'running'

        run_claude_code(
            query, client, channel, initial_ts, files, request_id, user_id,
            thread_ts=thread_ts, message_ts=message_ts
        )
    finally:
        with active_requests_lock:
            if request_id in active_requests:
                del active_requests[request_id]
        logger.info(f"[{request_id}] 요청 처리 종료")
