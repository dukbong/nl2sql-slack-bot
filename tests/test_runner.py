"""
Claude CLI 실행 모듈 테스트
"""
import os
import pytest
from unittest.mock import Mock, patch, MagicMock
import subprocess


class TestRunClaudeCode:
    """run_claude_code 함수 테스트"""

    @pytest.fixture
    def mock_client(self):
        """Slack 클라이언트 Mock"""
        client = Mock()
        client.chat_update = Mock()
        client.chat_postMessage = Mock()
        client.files_upload_v2 = Mock(return_value={'ok': True})
        return client

    @pytest.fixture
    def mock_subprocess(self):
        """subprocess.run Mock"""
        with patch('claude.runner.subprocess.run') as mock_run:
            mock_result = Mock()
            mock_result.stdout = "테스트 응답입니다."
            mock_result.stderr = ""
            mock_run.return_value = mock_result
            yield mock_run

    def test_run_claude_code_success(self, mock_client, mock_subprocess):
        """성공 케이스 테스트"""
        from claude.runner import run_claude_code

        with patch('claude.runner.get_session_context', return_value=""):
            with patch('claude.runner.add_to_session'):
                run_claude_code(
                    query="테스트 질문",
                    client=mock_client,
                    channel="C123",
                    initial_ts="123.456",
                    files=None,
                    request_id="test001",
                    user_id="U123"
                )

        # chat_update가 호출되었는지 확인
        mock_client.chat_update.assert_called()

    def test_run_claude_code_timeout(self, mock_client):
        """타임아웃 처리 테스트"""
        from claude.runner import run_claude_code

        with patch('claude.runner.subprocess.run') as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired(cmd="claude", timeout=300)

            with patch('claude.runner.get_session_context', return_value=""):
                run_claude_code(
                    query="테스트 질문",
                    client=mock_client,
                    channel="C123",
                    initial_ts="123.456",
                    files=None,
                    request_id="test002",
                    user_id="U123"
                )

        # 타임아웃 에러 메시지가 전송되었는지 확인
        call_args = mock_client.chat_update.call_args
        assert "타임아웃" in call_args.kwargs.get('text', '')

    def test_run_claude_code_empty_response(self, mock_client):
        """빈 응답 처리 테스트"""
        from claude.runner import run_claude_code

        with patch('claude.runner.subprocess.run') as mock_run:
            mock_result = Mock()
            mock_result.stdout = ""
            mock_result.stderr = ""
            mock_run.return_value = mock_result

            with patch('claude.runner.get_session_context', return_value=""):
                run_claude_code(
                    query="테스트 질문",
                    client=mock_client,
                    channel="C123",
                    initial_ts="123.456",
                    files=None,
                    request_id="test003",
                    user_id="U123"
                )

        # 빈 응답 메시지가 전송되었는지 확인
        mock_client.chat_update.assert_called()


class TestRunClaudeCodeWrapper:
    """run_claude_code_wrapper 함수 테스트"""

    def test_wrapper_updates_status(self):
        """요청 상태 업데이트 테스트"""
        from claude.runner import run_claude_code_wrapper
        import threading

        active_requests = {"test001": {"status": "pending"}}
        active_requests_lock = threading.Lock()

        mock_client = Mock()
        mock_client.chat_update = Mock()
        mock_client.chat_postMessage = Mock()

        with patch('claude.runner.run_claude_code'):
            run_claude_code_wrapper(
                query="테스트",
                client=mock_client,
                channel="C123",
                initial_ts="123.456",
                files=None,
                request_id="test001",
                user_id="U123",
                active_requests=active_requests,
                active_requests_lock=active_requests_lock
            )

        # 작업 완료 후 active_requests에서 제거되었는지 확인
        assert "test001" not in active_requests
