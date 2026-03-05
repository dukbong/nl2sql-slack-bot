"""
Slack 파일 다운로드/업로드 모듈

Slack에서 첨부 파일을 다운로드하고
생성된 파일을 업로드합니다.
"""
from __future__ import annotations

import logging
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

import requests

if TYPE_CHECKING:
    from slack_sdk import WebClient

from config.constants import (
    ALLOWED_FILE_EXTENSIONS,
    MAX_DOWNLOAD_WORKERS,
)

logger = logging.getLogger('nl2sql')


def _download_single_file(file_info: dict, client: WebClient, temp_dir: str) -> str | None:
    """
    단일 파일 다운로드 (병렬 처리용)

    Args:
        file_info: Slack 파일 정보 딕셔너리
        client: Slack 클라이언트
        temp_dir: 저장할 임시 디렉토리 경로

    Returns:
        다운로드된 파일 경로 또는 None
    """
    try:
        file_id = file_info.get('id')
        if not file_id:
            return None

        file_result = client.files_info(file=file_id)

        if not file_result['ok']:
            logger.warning(f"파일 정보 가져오기 실패: {file_id}")
            return None

        file_data = file_result['file']
        url_private = file_data.get('url_private_download') or file_data.get('url_private')

        if not url_private:
            return None

        headers = {
            'Authorization': f'Bearer {client.token}'
        }
        response = requests.get(url_private, headers=headers, allow_redirects=True)

        if response.status_code == 200:
            if len(response.content) == 0:
                logger.warning(f"빈 파일 건너뜀: {file_data.get('name', 'unnamed_file')}")
                return None

            filename = file_data.get('name', 'unnamed_file')
            file_path = os.path.join(temp_dir, filename)

            with open(file_path, 'wb') as f:
                f.write(response.content)

            logger.info(f"파일 다운로드 성공: {filename} -> {file_path}")
            return file_path

    except Exception as e:
        logger.warning(f"파일 다운로드 실패: {e}")

    return None


def download_slack_files(files: list[dict], client: WebClient) -> tuple[list[str], str]:
    """
    Slack 파일들을 다운로드하고 임시 경로 리스트 반환

    Args:
        files: Slack 파일 정보 리스트
        client: Slack 클라이언트

    Returns:
        (다운로드된 파일 경로 리스트, 임시 디렉토리 경로)
    """
    downloaded_files = []
    temp_dir = tempfile.mkdtemp(prefix="nl2sql_")

    if len(files) == 1:
        # 단일 파일은 직접 처리
        result = _download_single_file(files[0], client, temp_dir)
        if result:
            downloaded_files.append(result)
    else:
        # 다중 파일은 병렬 다운로드
        with ThreadPoolExecutor(max_workers=min(len(files), MAX_DOWNLOAD_WORKERS)) as download_executor:
            futures = [
                download_executor.submit(_download_single_file, file_info, client, temp_dir)
                for file_info in files
            ]
            for future in futures:
                result = future.result()
                if result:
                    downloaded_files.append(result)

    return downloaded_files, temp_dir


def upload_files_to_slack(
    directory: str,
    client: WebClient,
    channel: str,
    thread_ts: str,
    request_id: str | None = None,
    exclude_files: set[str] | None = None
) -> list[str]:
    """
    디렉토리에서 허용된 확장자의 파일을 Slack에 업로드

    Args:
        directory: 파일을 찾을 디렉토리 경로
        client: Slack 클라이언트
        channel: 업로드할 채널 ID
        thread_ts: 스레드 타임스탬프
        request_id: 로깅용 요청 ID (선택)
        exclude_files: 제외할 파일명 집합 (선택)

    Returns:
        업로드된 파일명 리스트
    """
    uploaded_files = []

    if not os.path.exists(directory):
        return uploaded_files

    exclude_files = exclude_files or set()
    log_prefix = f"[{request_id}] " if request_id else ""

    for filename in os.listdir(directory):
        if filename in exclude_files:
            continue
        if not filename.endswith(ALLOWED_FILE_EXTENSIONS):
            continue

        file_path = os.path.join(directory, filename)
        if not os.path.isfile(file_path):
            continue

        try:
            result = client.files_upload_v2(
                channel=channel,
                file=file_path,
                title=filename,
                filename=filename,
                thread_ts=thread_ts
            )
            if result['ok']:
                uploaded_files.append(filename)
                logger.info(f"{log_prefix}파일 업로드 성공: {filename}")
        except Exception as e:
            logger.error(f"{log_prefix}파일 업로드 에러: {file_path} - {e}")

    return uploaded_files
