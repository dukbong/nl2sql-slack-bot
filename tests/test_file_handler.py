"""
파일 핸들러 모듈 테스트
"""
import os
import pytest
import tempfile
import shutil
from unittest.mock import Mock, patch, MagicMock


class TestDownloadSlackFiles:
    """download_slack_files 함수 테스트"""

    @pytest.fixture
    def mock_client(self):
        """Slack 클라이언트 Mock"""
        client = Mock()
        client.token = "xoxb-test-token"
        return client

    def test_download_single_file_success(self, mock_client):
        """단일 파일 다운로드 성공 테스트"""
        from utils.file_handler import download_slack_files

        # files_info Mock
        mock_client.files_info.return_value = {
            'ok': True,
            'file': {
                'id': 'F123',
                'name': 'test.csv',
                'url_private_download': 'https://files.slack.com/test.csv'
            }
        }

        with patch('utils.file_handler.requests.get') as mock_get:
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.content = b"col1,col2\n1,2\n3,4"
            mock_get.return_value = mock_response

            files = [{'id': 'F123'}]
            downloaded, temp_dir = download_slack_files(files, mock_client)

            assert len(downloaded) == 1
            assert os.path.exists(downloaded[0])
            assert downloaded[0].endswith('test.csv')

            # 정리
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_download_empty_file_skipped(self, mock_client):
        """빈 파일 건너뛰기 테스트"""
        from utils.file_handler import download_slack_files

        mock_client.files_info.return_value = {
            'ok': True,
            'file': {
                'id': 'F123',
                'name': 'empty.csv',
                'url_private_download': 'https://files.slack.com/empty.csv'
            }
        }

        with patch('utils.file_handler.requests.get') as mock_get:
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.content = b""  # 빈 파일
            mock_get.return_value = mock_response

            files = [{'id': 'F123'}]
            downloaded, temp_dir = download_slack_files(files, mock_client)

            assert len(downloaded) == 0

            # 정리
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_download_multiple_files_parallel(self, mock_client):
        """다중 파일 병렬 다운로드 테스트"""
        from utils.file_handler import download_slack_files

        def mock_files_info(file):
            return {
                'ok': True,
                'file': {
                    'id': file,
                    'name': f'{file}.csv',
                    'url_private_download': f'https://files.slack.com/{file}.csv'
                }
            }

        mock_client.files_info.side_effect = mock_files_info

        with patch('utils.file_handler.requests.get') as mock_get:
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.content = b"data"
            mock_get.return_value = mock_response

            files = [{'id': 'F1'}, {'id': 'F2'}, {'id': 'F3'}]
            downloaded, temp_dir = download_slack_files(files, mock_client)

            assert len(downloaded) == 3

            # 정리
            shutil.rmtree(temp_dir, ignore_errors=True)


class TestUploadFilesToSlack:
    """upload_files_to_slack 함수 테스트"""

    @pytest.fixture
    def mock_client(self):
        """Slack 클라이언트 Mock"""
        client = Mock()
        client.files_upload_v2 = Mock(return_value={'ok': True})
        return client

    @pytest.fixture
    def temp_dir_with_files(self):
        """테스트용 임시 디렉토리"""
        temp_dir = tempfile.mkdtemp(prefix="test_upload_")

        # 허용된 확장자 파일 생성
        with open(os.path.join(temp_dir, "data.csv"), "w") as f:
            f.write("col1,col2")
        with open(os.path.join(temp_dir, "data.json"), "w") as f:
            f.write("{}")

        # 허용되지 않은 확장자 파일 생성
        with open(os.path.join(temp_dir, "script.py"), "w") as f:
            f.write("print('hello')")

        yield temp_dir
        shutil.rmtree(temp_dir, ignore_errors=True)

    def test_upload_allowed_extensions_only(self, mock_client, temp_dir_with_files):
        """허용된 확장자만 업로드 테스트"""
        from utils.file_handler import upload_files_to_slack

        uploaded = upload_files_to_slack(
            directory=temp_dir_with_files,
            client=mock_client,
            channel="C123",
            thread_ts="123.456"
        )

        # csv, json만 업로드되고 py는 제외
        assert len(uploaded) == 2
        assert "data.csv" in uploaded
        assert "data.json" in uploaded
        assert "script.py" not in uploaded

    def test_upload_exclude_files(self, mock_client, temp_dir_with_files):
        """제외 파일 테스트"""
        from utils.file_handler import upload_files_to_slack

        uploaded = upload_files_to_slack(
            directory=temp_dir_with_files,
            client=mock_client,
            channel="C123",
            thread_ts="123.456",
            exclude_files={"data.csv"}
        )

        assert "data.csv" not in uploaded
        assert "data.json" in uploaded

    def test_upload_nonexistent_directory(self, mock_client):
        """존재하지 않는 디렉토리 테스트"""
        from utils.file_handler import upload_files_to_slack

        uploaded = upload_files_to_slack(
            directory="/nonexistent/path",
            client=mock_client,
            channel="C123",
            thread_ts="123.456"
        )

        assert uploaded == []

    def test_upload_with_request_id_logging(self, mock_client, temp_dir_with_files):
        """request_id 로깅 테스트"""
        from utils.file_handler import upload_files_to_slack

        with patch('utils.file_handler.logger') as mock_logger:
            upload_files_to_slack(
                directory=temp_dir_with_files,
                client=mock_client,
                channel="C123",
                thread_ts="123.456",
                request_id="test001"
            )

            # 로그에 request_id가 포함되었는지 확인
            log_calls = [str(call) for call in mock_logger.info.call_args_list]
            assert any("[test001]" in call for call in log_calls)
