"""
Slack 멘션 핸들러 테스트
"""
import pytest
import threading
from unittest.mock import Mock, patch, MagicMock
from concurrent.futures import ThreadPoolExecutor


class TestCreateHandleMention:
    """create_handle_mention 팩토리 함수 테스트"""

    @pytest.fixture
    def executor(self):
        """ThreadPoolExecutor fixture"""
        executor = ThreadPoolExecutor(max_workers=1)
        yield executor
        executor.shutdown(wait=False)

    @pytest.fixture
    def active_requests(self):
        """활성 요청 딕셔너리"""
        return {}

    @pytest.fixture
    def active_requests_lock(self):
        """요청 딕셔너리 락"""
        return threading.Lock()

    @pytest.fixture
    def mock_event(self):
        """Slack 이벤트 Mock"""
        return {
            'user': 'U12345',
            'text': '<@BOT123> 오늘 매출 알려줘',
            'channel': 'C12345',
            'event_ts': '123456.789',
            'client_msg_id': 'msg_001'
        }

    @pytest.fixture
    def mock_say(self):
        """say 함수 Mock"""
        say = Mock()
        say.return_value = {'ts': '123456.790'}
        return say

    @pytest.fixture
    def mock_client(self):
        """Slack 클라이언트 Mock"""
        client = Mock()
        client.chat_update = Mock()
        return client

    def test_permission_denied(self, executor, active_requests, active_requests_lock,
                                mock_event, mock_say, mock_client):
        """권한 없는 사용자 테스트"""
        from handlers.mention import create_handle_mention

        with patch('handlers.mention.is_user_allowed', return_value=False):
            handle_mention = create_handle_mention(
                executor, active_requests, active_requests_lock, request_queue_size=10
            )
            handle_mention(mock_event, mock_say, mock_client)

        # 권한 거부 메시지 전송 확인
        mock_say.assert_called_once()
        call_args = mock_say.call_args
        assert "권한이 없습니다" in call_args.kwargs.get('text', '')

    def test_queue_full(self, executor, active_requests_lock,
                        mock_event, mock_say, mock_client):
        """대기열 초과 테스트"""
        from handlers.mention import create_handle_mention

        # 대기열을 꽉 채움
        active_requests = {f"req_{i}": {} for i in range(5)}

        with patch('handlers.mention.is_user_allowed', return_value=True):
            handle_mention = create_handle_mention(
                executor, active_requests, active_requests_lock, request_queue_size=5
            )
            handle_mention(mock_event, mock_say, mock_client)

        # 대기열 초과 메시지 전송 확인
        mock_say.assert_called_once()
        call_args = mock_say.call_args
        assert "잠시 후에 다시 시도" in call_args.kwargs.get('text', '')

    def test_successful_request(self, executor, active_requests, active_requests_lock,
                                 mock_event, mock_say, mock_client):
        """정상 요청 처리 테스트"""
        from handlers.mention import create_handle_mention

        with patch('handlers.mention.is_user_allowed', return_value=True):
            with patch('claude.runner.run_claude_code_wrapper') as mock_wrapper:
                handle_mention = create_handle_mention(
                    executor, active_requests, active_requests_lock, request_queue_size=10
                )
                handle_mention(mock_event, mock_say, mock_client)

        # 로딩 메시지 전송 확인
        mock_say.assert_called_once()
        call_args = mock_say.call_args
        assert "일하는 중" in call_args.kwargs.get('text', '')

        # active_requests에 등록 확인
        assert len(active_requests) == 1

    def test_request_with_files(self, executor, active_requests, active_requests_lock,
                                 mock_say, mock_client):
        """파일 첨부 요청 테스트"""
        from handlers.mention import create_handle_mention

        mock_event = {
            'user': 'U12345',
            'text': '<@BOT123> 이 파일 분석해줘',
            'channel': 'C12345',
            'event_ts': '123456.789',
            'client_msg_id': 'msg_002',
            'files': [
                {'id': 'F001', 'name': 'data.csv'},
                {'id': 'F002', 'name': 'config.json'}
            ]
        }

        with patch('handlers.mention.is_user_allowed', return_value=True):
            with patch('claude.runner.run_claude_code_wrapper'):
                handle_mention = create_handle_mention(
                    executor, active_requests, active_requests_lock, request_queue_size=10
                )
                handle_mention(mock_event, mock_say, mock_client)

        # 파일 처리 중 메시지 확인
        call_args = mock_say.call_args
        assert "파일 2개 처리 중" in call_args.kwargs.get('text', '')

    def test_query_parsing(self, executor, active_requests, active_requests_lock,
                           mock_say, mock_client):
        """쿼리 파싱 테스트"""
        from handlers.mention import create_handle_mention

        mock_event = {
            'user': 'U12345',
            'text': '<@BOT123> 오늘 매출 얼마야?',
            'channel': 'C12345',
            'event_ts': '123456.789',
            'client_msg_id': 'msg_003'
        }

        captured_query = None

        def capture_wrapper(query, *args, **kwargs):
            nonlocal captured_query
            captured_query = query

        with patch('handlers.mention.is_user_allowed', return_value=True):
            with patch('claude.runner.run_claude_code_wrapper', side_effect=capture_wrapper):
                handle_mention = create_handle_mention(
                    executor, active_requests, active_requests_lock, request_queue_size=10
                )
                handle_mention(mock_event, mock_say, mock_client)

        # executor가 작업을 처리할 때까지 잠시 대기
        executor.shutdown(wait=True)

        # 쿼리가 올바르게 파싱되었는지 확인
        assert captured_query == "오늘 매출 얼마야?"

    def test_executor_submit_failure(self, active_requests, active_requests_lock,
                                      mock_event, mock_say, mock_client):
        """작업 제출 실패 테스트"""
        from handlers.mention import create_handle_mention

        # 실패하는 executor Mock
        mock_executor = Mock()
        mock_executor.submit.side_effect = RuntimeError("Executor shutdown")

        with patch('handlers.mention.is_user_allowed', return_value=True):
            with patch('claude.runner.run_claude_code_wrapper'):
                handle_mention = create_handle_mention(
                    mock_executor, active_requests, active_requests_lock, request_queue_size=10
                )
                handle_mention(mock_event, mock_say, mock_client)

        # 에러 메시지 업데이트 확인
        mock_client.chat_update.assert_called_once()
        call_args = mock_client.chat_update.call_args
        assert "오류가 발생했어요" in call_args.kwargs.get('text', '')

        # active_requests에서 제거 확인
        assert len(active_requests) == 0
