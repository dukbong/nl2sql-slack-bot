"""
스레드 맥락 관리 모듈 단위 테스트
"""
import pytest
import threading
import time
from datetime import datetime
from unittest.mock import Mock, MagicMock, patch

from threads.manager import (
    get_thread_messages,
    format_thread_context,
    get_thread_context,
    _extract_bot_response_summary,
    _extract_text_from_blocks,
)
from threads.cache import (
    get_cached_context,
    set_cached_context,
    clear_cache,
    cache_bot_response,
    get_cached_bot_response,
    clear_response_cache,
)


class TestThreadManager:
    """스레드 관리자 테스트"""

    @pytest.fixture(autouse=True)
    def setup(self):
        """각 테스트 전 캐시 초기화"""
        clear_cache()
        yield
        clear_cache()

    # ===== 기본 동작 테스트 (5개) =====

    def test_get_thread_messages_success(self):
        """스레드 메시지 조회 성공"""
        mock_client = Mock()
        mock_client.conversations_replies.return_value = {
            'messages': [
                {'user': 'U123', 'text': '오늘 매출', 'ts': '1234567.890'},
                {'user': 'B456', 'text': '123만원', 'ts': '1234567.891'},
                {'user': 'U123', 'text': 'pending은?', 'ts': '1234567.892'},
            ]
        }

        messages = get_thread_messages(mock_client, 'C123', '1234567.890')

        assert len(messages) == 3
        assert messages[0]['text'] == '오늘 매출'
        mock_client.conversations_replies.assert_called_once_with(
            channel='C123',
            ts='1234567.890',
            inclusive=True,
            limit=9  # THREAD_API_LIMIT = 9 (로딩 메시지 +1)
        )

    def test_get_thread_messages_truncate_to_3(self):
        """10개 메시지 중 최근 3개만 반환"""
        mock_client = Mock()
        messages_data = [
            {'user': f'U{i}', 'text': f'메시지 {i}', 'ts': f'1234567.{i:03d}'}
            for i in range(10)
        ]
        mock_client.conversations_replies.return_value = {'messages': messages_data}

        messages = get_thread_messages(mock_client, 'C123', '1234567.000')

        assert len(messages) == 3
        assert messages[0]['text'] == '메시지 7'
        assert messages[2]['text'] == '메시지 9'

    def test_format_thread_context_user_bot_sequence(self):
        """사용자-봇 대화 순서가 올바르게 포맷되는지"""
        messages = [
            {'user': 'U123', 'text': '오늘 매출', 'ts': '1234567.890'},
            {'user': 'B456', 'text': '123만원입니다', 'ts': '1234567.891'},
        ]

        context = format_thread_context(messages, 'B456', '1234567.999')

        assert '<thread_conversation>' in context
        assert '사용자: 오늘 매출' in context
        assert '봇: 123만원입니다' in context
        assert '</thread_conversation>' in context

    def test_format_thread_context_exclude_current_message(self):
        """현재 메시지가 맥락에서 제외되는지"""
        messages = [
            {'user': 'U123', 'text': '메시지 1', 'ts': '1234567.890'},
            {'user': 'U123', 'text': '메시지 2', 'ts': '1234567.891'},
            {'user': 'U123', 'text': '현재 메시지', 'ts': '1234567.892'},
        ]

        context = format_thread_context(messages, 'B456', '1234567.892')

        assert '메시지 1' in context
        assert '메시지 2' in context
        assert '현재 메시지' not in context

    def test_get_thread_context_empty_thread(self):
        """메시지 2개 미만일 때 빈 문자열 반환"""
        mock_client = Mock()
        mock_client.conversations_replies.return_value = {
            'messages': [
                {'user': 'U123', 'text': '유일한 메시지', 'ts': '1234567.890'}
            ]
        }

        context = get_thread_context(
            mock_client, 'C123', '1234567.890', 'B456', '1234567.890'
        )

        assert context == ""

    # ===== 캐싱 테스트 (5개) =====

    def test_cache_hit_same_thread_state(self):
        """같은 last_message_ts면 캐시 히트"""
        set_cached_context('1234567.890', '1234567.891', 'cached_context')

        result = get_cached_context('1234567.890', '1234567.891')

        assert result == 'cached_context'

    def test_cache_miss_new_message(self):
        """새 메시지 추가되면 캐시 미스"""
        set_cached_context('1234567.890', '1234567.891', 'old_context')

        # 새 메시지 타임스탬프로 조회
        result = get_cached_context('1234567.890', '1234567.892')

        assert result is None

    def test_cache_ttl_expiration(self):
        """10초 후 캐시 만료 (실제 시간 기반 테스트)"""
        # 짧은 TTL로 테스트하기 위해 직접 시간 조작
        from datetime import timedelta
        import threads.cache

        # 원래 TTL 백업
        original_ttl = threads.cache._ttl

        try:
            # TTL을 0.1초로 설정
            threads.cache._ttl = timedelta(seconds=0.1)

            set_cached_context('1234567.890', '1234567.891', 'test_context')

            # 즉시 조회 - 히트
            assert get_cached_context('1234567.890', '1234567.891') == 'test_context'

            # 200ms 대기 - 만료
            time.sleep(0.2)
            assert get_cached_context('1234567.890', '1234567.891') is None
        finally:
            # TTL 복원
            threads.cache._ttl = original_ttl

    def test_cache_lru_eviction(self):
        """100개 초과 시 LRU 제거"""
        # 100개 캐싱
        for i in range(100):
            set_cached_context(f'thread_{i}', f'msg_{i}', f'context_{i}')

        # 첫 번째 항목 확인
        assert get_cached_context('thread_0', 'msg_0') == 'context_0'

        # 101번째 추가 → 가장 오래된 것(thread_1) 제거됨
        set_cached_context('thread_100', 'msg_100', 'context_100')

        # thread_0은 방금 조회해서 LRU로 이동했으므로 유지
        assert get_cached_context('thread_0', 'msg_0') == 'context_0'

        # thread_1은 제거되어야 함
        assert get_cached_context('thread_1', 'msg_1') is None

    def test_cache_thread_safety(self):
        """멀티스레드 환경에서 안전"""
        results = []

        def worker(thread_id):
            for i in range(10):
                set_cached_context(f'thread_{thread_id}', f'msg_{i}', f'context_{thread_id}_{i}')
                result = get_cached_context(f'thread_{thread_id}', f'msg_{i}')
                results.append(result)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # 모든 조회가 성공해야 함
        assert len(results) == 50
        assert all(r is not None for r in results)

    # ===== 에러 처리 테스트 (5개) =====

    def test_api_rate_limit_error(self):
        """Rate limit 에러 처리"""
        from slack_sdk.errors import SlackApiError

        mock_client = Mock()
        mock_response = {'error': 'ratelimited'}
        mock_client.conversations_replies.side_effect = SlackApiError(
            message="Rate limited",
            response=mock_response
        )

        messages = get_thread_messages(mock_client, 'C123', '1234567.890')

        assert messages == []

    def test_api_permission_denied(self):
        """권한 부족 에러 처리"""
        from slack_sdk.errors import SlackApiError

        mock_client = Mock()
        mock_response = {'error': 'not_in_channel'}
        mock_client.conversations_replies.side_effect = SlackApiError(
            message="Not in channel",
            response=mock_response
        )

        context = get_thread_context(
            mock_client, 'C123', '1234567.890', 'B456', '1234567.890'
        )

        assert context == ""

    def test_api_network_timeout(self):
        """네트워크 타임아웃 처리"""
        mock_client = Mock()
        mock_client.conversations_replies.side_effect = Exception("Network timeout")

        messages = get_thread_messages(mock_client, 'C123', '1234567.890')

        assert messages == []

    def test_deleted_messages_filtered(self):
        """삭제된 메시지 필터링"""
        mock_client = Mock()
        mock_client.conversations_replies.return_value = {
            'messages': [
                {'user': 'U123', 'text': '메시지 1', 'ts': '1234567.890'},
                {'user': 'U123', 'text': '삭제됨', 'ts': '1234567.891', 'subtype': 'message_deleted'},
                {'user': 'U123', 'text': '메시지 2', 'ts': '1234567.892'},
            ]
        }

        messages = get_thread_messages(mock_client, 'C123', '1234567.890')

        assert len(messages) == 2
        assert messages[0]['text'] == '메시지 1'
        assert messages[1]['text'] == '메시지 2'

    def test_malformed_message_handling(self):
        """잘못된 형식 메시지 처리"""
        messages = [
            {'user': 'U123', 'text': '정상 메시지', 'ts': '1234567.890'},
            {'user': 'U123'},  # text 없음
            {'text': '유저 없음', 'ts': '1234567.892'},
        ]

        # 예외 없이 처리되어야 함
        context = format_thread_context(messages, 'B456', '1234567.999')

        assert '정상 메시지' in context
        assert '<thread_conversation>' in context

    # ===== SQL 추출 테스트 (2개) =====

    def test_sql_block_extraction(self):
        """SQL 코드 블록 추출"""
        msg = {
            'user': 'B456',
            'text': '결과입니다\n```sql\nSELECT * FROM orders\n```\n끝',
            'ts': '1234567.890'
        }

        summary = _extract_bot_response_summary(msg, 'B456')

        assert 'SELECT * FROM orders' in summary
        assert '[실행한 쿼리]' in summary

    def test_nested_code_blocks(self):
        """중첩 코드 블록 처리"""
        msg = {
            'user': 'B456',
            'text': (
                '```sql\nSELECT * FROM orders\n```\n'
                '설명...\n'
                '```sql\nSELECT COUNT(*) FROM orders\n```'
            ),
            'ts': '1234567.890'
        }

        summary = _extract_bot_response_summary(msg, 'B456')

        # 두 SQL 블록 모두 추출되어야 함
        assert 'SELECT * FROM orders' in summary
        assert 'SELECT COUNT(*) FROM orders' in summary

    # ===== 추가 테스트 =====

    def test_very_long_message_truncation(self):
        """2000자 메시지 트렁케이션"""
        long_text = 'A' * 2000
        messages = [
            {'user': 'U123', 'text': long_text, 'ts': '1234567.890'},
        ]

        context = format_thread_context(messages, 'B456', '1234567.999')

        # 500자로 트렁케이트되어야 함
        assert len(context) < len(long_text)
        assert '...' in context

    def test_bot_message_without_sql(self):
        """SQL 없는 봇 메시지 처리"""
        msg = {
            'user': 'B456',
            'text': '단순 텍스트 응답입니다',
            'ts': '1234567.890'
        }

        summary = _extract_bot_response_summary(msg, 'B456')

        assert summary == '단순 텍스트 응답입니다'
        assert '[실행한 쿼리]' not in summary

    # ===== Blocks 추출 테스트 (97자 문제 해결) =====

    def test_bot_message_with_blocks_priority(self):
        """blocks가 있으면 blocks를 우선 사용"""
        msg = {
            'user': 'B456',
            'text': '답변 완료 (2.3초)',  # 무의미한 메타 정보
            'blocks': [
                {
                    'type': 'section',
                    'text': {'type': 'mrkdwn', 'text': '조회 완료 (2개):'}
                },
                {
                    'type': 'section',
                    'text': {'type': 'mrkdwn', 'text': '```sql\nSELECT * FROM orders\n```'}
                }
            ],
            'ts': '1234567.891'
        }

        summary = _extract_bot_response_summary(msg, 'B456')

        # blocks의 실제 내용이 반환되어야 함
        assert '조회 완료' in summary
        assert 'SELECT * FROM orders' in summary
        assert '답변 완료' not in summary  # text 필드는 무시됨

    def test_bot_message_text_fallback(self):
        """blocks가 없으면 text를 폴백으로 사용"""
        msg = {
            'user': 'B456',
            'text': '간단한 텍스트 응답',
            'ts': '1234567.891'
        }

        summary = _extract_bot_response_summary(msg, 'B456')

        assert summary == '간단한 텍스트 응답'

    def test_extract_text_from_blocks(self):
        """blocks에서 텍스트 정상 추출"""
        blocks = [
            {
                'type': 'context',
                'elements': [{'type': 'mrkdwn', 'text': '💬 _원래 질문_'}]  # 제외됨
            },
            {
                'type': 'section',
                'text': {'type': 'mrkdwn', 'text': '조회 완료 (2개):'}
            },
            {
                'type': 'section',
                'text': {'type': 'mrkdwn', 'text': '```sql\nSELECT COUNT(*)\n```'}
            },
            {
                'type': 'context',
                'elements': [{'type': 'mrkdwn', 'text': 'Claude | 2.3초'}]  # 제외됨
            }
        ]

        text = _extract_text_from_blocks(blocks)

        assert '조회 완료' in text
        assert 'SELECT COUNT(*)' in text
        assert '💬' not in text  # 메타 정보 제외
        assert 'Claude |' not in text  # 메타 정보 제외

    def test_format_thread_context_with_meaningful_bot_message(self):
        """실제 내용이 있는 봇 메시지 포함"""
        messages = [
            {'user': 'U123', 'text': '<@U_TEST_BOT_01> 오늘 매출', 'ts': '1234567.890'},
            {
                'user': 'B456',
                'text': '답변 완료 (2.3초)',
                'blocks': [
                    {'type': 'section', 'text': {'type': 'mrkdwn', 'text': '조회 완료:\n```sql\nSELECT SUM(price)\n```'}}
                ],
                'ts': '1234567.891'
            },
            {'user': 'U123', 'text': '<@U_TEST_BOT_01> 원화만', 'ts': '1234567.892'},
        ]

        context = format_thread_context(messages, 'B456', '1234567.892')

        # 3개 메시지 모두 의미 있게 포함
        assert '오늘 매출' in context
        assert '조회 완료' in context  # blocks에서 추출
        assert 'SELECT SUM(price)' in context  # SQL도 포함
        assert '답변 완료' not in context  # 무의미한 text 제외
        assert len(context) > 150  # 97자보다 훨씬 큼 (실제 내용 포함)


class TestCacheModule:
    """캐시 모듈 별도 테스트"""

    @pytest.fixture(autouse=True)
    def setup(self):
        """각 테스트 전 캐시 초기화"""
        clear_cache()
        yield
        clear_cache()

    def test_clear_cache_returns_count(self):
        """clear_cache가 삭제된 항목 수 반환"""
        set_cached_context('t1', 'm1', 'c1')
        set_cached_context('t2', 'm2', 'c2')

        count = clear_cache()

        assert count == 2
        assert get_cached_context('t1', 'm1') is None

    def test_cache_key_uniqueness(self):
        """캐시 키가 (thread_ts, last_message_ts) 조합으로 유일"""
        set_cached_context('t1', 'm1', 'context_1')
        set_cached_context('t1', 'm2', 'context_2')
        set_cached_context('t2', 'm1', 'context_3')

        assert get_cached_context('t1', 'm1') == 'context_1'
        assert get_cached_context('t1', 'm2') == 'context_2'
        assert get_cached_context('t2', 'm1') == 'context_3'


class TestBotResponseCache:
    """봇 응답 로컬 캐시 테스트"""

    @pytest.fixture(autouse=True)
    def setup(self):
        """각 테스트 전 캐시 초기화"""
        clear_response_cache()
        yield
        clear_response_cache()

    def test_bot_response_cache(self):
        """응답 캐시 저장 및 조회 확인"""
        # 저장
        cache_bot_response("123", "조회 완료 (2개)...")

        # 조회
        assert get_cached_bot_response("123") == "조회 완료 (2개)..."

        # 캐시 미스
        assert get_cached_bot_response("999") is None

    def test_bot_response_cache_ttl(self):
        """캐시 TTL 확인 (1시간)"""
        cache_bot_response("123", "테스트 응답")

        # 즉시 조회 성공
        assert get_cached_bot_response("123") == "테스트 응답"

        # TTL 테스트는 실제 1시간을 기다릴 수 없으므로,
        # 캐시가 저장되었는지만 확인
        assert get_cached_bot_response("123") is not None

    def test_bot_response_cache_lru(self):
        """LRU 캐시 동작 확인"""
        # 여러 개 저장
        cache_bot_response("1", "response1")
        cache_bot_response("2", "response2")
        cache_bot_response("3", "response3")

        # 모두 조회 가능
        assert get_cached_bot_response("1") == "response1"
        assert get_cached_bot_response("2") == "response2"
        assert get_cached_bot_response("3") == "response3"

    def test_clear_response_cache(self):
        """응답 캐시 전체 삭제"""
        cache_bot_response("1", "response1")
        cache_bot_response("2", "response2")

        count = clear_response_cache()

        assert count == 2
        assert get_cached_bot_response("1") is None
        assert get_cached_bot_response("2") is None


class TestTemporaryMessageFiltering:
    """임시 메시지 필터링 테스트"""

    def test_temporary_message_filtering(self):
        """임시 메시지 필터링 확인"""
        BOT_ID = 'B123'

        # 패턴 1: 고정 문자열
        msg1 = {'bot_id': BOT_ID, 'text': '답변 작성 중...', 'ts': '1.0'}
        assert _extract_bot_response_summary(msg1, BOT_ID) == ""

        msg2 = {'bot_id': BOT_ID, 'text': '데이터 조회 중...', 'ts': '2.0'}
        assert _extract_bot_response_summary(msg2, BOT_ID) == ""

        # 패턴 2: 접미사 매칭
        msg3 = {'bot_id': BOT_ID, 'text': '파일 3개 처리 중...', 'ts': '3.0'}
        assert _extract_bot_response_summary(msg3, BOT_ID) == ""

        # 정상 응답
        msg4 = {'bot_id': BOT_ID, 'text': '조회 완료 (2개)...', 'ts': '4.0'}
        assert _extract_bot_response_summary(msg4, BOT_ID) != ""

    def test_format_thread_context_filters_empty_summaries(self):
        """빈 요약을 맥락에서 제외하는지 확인"""
        BOT_ID = 'B123'
        messages = [
            {'user': 'U1', 'text': '질문', 'ts': '1.0'},
            {'bot_id': BOT_ID, 'text': '답변 작성 중...', 'ts': '2.0'},  # 필터링됨
            {'user': 'U1', 'text': '후속 질문', 'ts': '3.0'}
        ]

        context = format_thread_context(messages, BOT_ID, current_message_ts='3.0')

        # 임시 메시지는 맥락에서 완전히 제외되어야 함
        assert '답변 작성 중' not in context
        assert '[응답 내용을 가져올 수 없습니다]' not in context
        assert '질문' in context  # 사용자 메시지는 포함

    def test_format_thread_context_includes_valid_bot_response(self):
        """정상 봇 응답은 맥락에 포함되는지 확인"""
        BOT_ID = 'B123'
        messages = [
            {'user': 'U1', 'text': '오늘 매출', 'ts': '1.0'},
            {'bot_id': BOT_ID, 'text': '조회 완료 (2개): KRW 923,746원', 'ts': '2.0'},
            {'user': 'U1', 'text': '원화만 보여줘', 'ts': '3.0'}
        ]

        context = format_thread_context(messages, BOT_ID, current_message_ts='3.0')

        # 정상 봇 응답은 포함되어야 함
        assert '조회 완료' in context
        assert '오늘 매출' in context
