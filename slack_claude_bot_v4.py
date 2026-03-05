"""
NL2SQL Slack Bot

메인 엔트리포인트 모듈
"""
import atexit
import logging
import os
import shutil
import signal
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from logging.handlers import RotatingFileHandler

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from config.constants import (
    LOG_MAX_BYTES,
    LOG_BACKUP_COUNT,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    MAX_CONCURRENT_REQUESTS,
    REQUEST_QUEUE_SIZE,
    RAG_ENABLED,
    NL2SQL_LOG_FILE,
    LOGS_DIR,
)
from handlers.mention import create_handle_mention

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    datefmt=LOG_DATE_FORMAT
)
logger = logging.getLogger('nl2sql')

# 파일 핸들러 추가 (로그 누락 방지)
_project_root = os.path.dirname(os.path.abspath(__file__))
_log_dir = os.path.join(_project_root, LOGS_DIR)
os.makedirs(_log_dir, exist_ok=True)
_log_file = os.path.join(_project_root, NL2SQL_LOG_FILE)
file_handler = RotatingFileHandler(
    _log_file,
    maxBytes=LOG_MAX_BYTES,
    backupCount=LOG_BACKUP_COUNT,
    encoding='utf-8'
)
file_handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT))
logger.addHandler(file_handler)

# Slack App 초기화
app = App(token=os.environ["SLACK_BOT_TOKEN"])

# 봇 User ID 조회 (스레드 맥락에서 봇 메시지 구분용)
# 실패 시 graceful degradation: 봇 응답 요약만 불가
try:
    auth_response = app.client.auth_test()
    BOT_USER_ID = auth_response["user_id"]
    logger.info(f"Bot User ID: {BOT_USER_ID}")
except Exception as e:
    logger.warning(f"봇 User ID 조회 실패: {e} (봇 응답 요약 불가)")
    BOT_USER_ID = ""  # 빈 문자열로 계속 진행

# Runtime Config 초기화
from config.runtime import RuntimeConfig
RuntimeConfig.initialize(BOT_USER_ID)


def get_project_path() -> str:
    """프로젝트 경로 자동 감지 (환경변수 우선, 없으면 스크립트 위치 사용)"""
    if env_path := os.environ.get("NL2SQL_PROJECT_PATH"):
        return env_path
    return os.path.dirname(os.path.abspath(__file__))


PROJECT_PATH = get_project_path()

# PID 파일 경로 (중복 프로세스 방지용)
PID_FILE = os.path.join(PROJECT_PATH, '.nl2sql.pid')


def check_and_create_pid_file():
    """중복 프로세스 방지를 위한 PID 파일 체크"""
    if os.path.exists(PID_FILE):
        try:
            with open(PID_FILE, 'r') as f:
                old_pid = int(f.read().strip())

            # 기존 프로세스가 아직 실행 중인지 확인
            try:
                os.kill(old_pid, 0)  # 시그널 0은 프로세스 존재 확인만
                logger.error(f"이미 봇이 실행 중입니다 (PID: {old_pid})")
                logger.error(f"기존 프로세스를 종료하려면: kill {old_pid}")
                print(f"오류: 이미 봇이 실행 중입니다 (PID: {old_pid})")
                print(f"기존 프로세스를 종료하려면: kill {old_pid}")
                sys.exit(1)
            except OSError:
                # 프로세스가 없음 - 오래된 PID 파일
                logger.info(f"오래된 PID 파일 발견 (PID: {old_pid}), 덮어씁니다")
        except (ValueError, IOError) as e:
            logger.warning(f"PID 파일 읽기 실패: {e}, 새로 생성합니다")

    # 현재 PID 저장
    current_pid = os.getpid()
    with open(PID_FILE, 'w') as f:
        f.write(str(current_pid))
    logger.info(f"PID 파일 생성: {PID_FILE} (PID: {current_pid})")


def cleanup_pid_file():
    """종료 시 PID 파일 삭제"""
    if os.path.exists(PID_FILE):
        try:
            os.remove(PID_FILE)
            logger.info("PID 파일 삭제 완료")
        except Exception as e:
            logger.warning(f"PID 파일 삭제 실패: {e}")


def cleanup_old_request_dirs(max_age_hours=24):
    """시작 시 오래된 요청 디렉토리 정리"""
    tmp_base = os.path.join(PROJECT_PATH, "tmp")
    if not os.path.exists(tmp_base):
        return

    now = time.time()
    max_age_sec = max_age_hours * 3600
    cleaned = 0

    for dirname in os.listdir(tmp_base):
        if not dirname.startswith("request_"):
            continue
        dirpath = os.path.join(tmp_base, dirname)
        if not os.path.isdir(dirpath):
            continue

        try:
            mtime = os.path.getmtime(dirpath)
            if now - mtime > max_age_sec:
                shutil.rmtree(dirpath)
                cleaned += 1
        except Exception as e:
            logger.warning(f"디렉토리 정리 실패: {dirpath} - {e}")

    if cleaned > 0:
        logger.info(f"오래된 요청 디렉토리 {cleaned}개 정리 완료")


def warmup_rag():
    """RAG 모듈 워밍업 (첫 요청 지연 방지)"""
    if not RAG_ENABLED:
        return

    try:
        from rag.vector_store import get_collection_stats
        stats = get_collection_stats()
        logger.info(f"RAG 워밍업 완료: {stats.get('total_examples', 0)}개 데이터셋")
    except Exception as e:
        logger.warning(f"RAG 워밍업 실패: {e}")


# 동시성 제어 설정
executor = ThreadPoolExecutor(max_workers=MAX_CONCURRENT_REQUESTS)
active_requests = {}
active_requests_lock = threading.Lock()

# 이벤트 핸들러 등록
handle_mention = create_handle_mention(
    executor=executor,
    active_requests=active_requests,
    active_requests_lock=active_requests_lock,
    request_queue_size=REQUEST_QUEUE_SIZE,
    bot_user_id=BOT_USER_ID
)
app.event("app_mention")(handle_mention)


if __name__ == "__main__":
    # 중복 프로세스 방지 - PID 파일 체크
    check_and_create_pid_file()

    # 종료 시 PID 파일 정리 등록
    atexit.register(cleanup_pid_file)

    # SIGTERM/SIGINT 시그널 핸들링 (graceful shutdown)
    def signal_handler(signum, frame):
        logger.info(f"시그널 {signum} 수신, 종료합니다...")
        cleanup_pid_file()
        sys.exit(0)

    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)

    # 시작 시 오래된 tmp 디렉토리 정리
    cleanup_old_request_dirs()

    # RAG 워밍업 (첫 요청 지연 방지)
    warmup_rag()

    handler = SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"])
    logger.info("NL2SQL Bot 시작!")
    logger.info(f"최대 동시 요청: {MAX_CONCURRENT_REQUESTS}개, 대기열 크기: {REQUEST_QUEUE_SIZE}개")
    logger.info(f"PROJECT_PATH: {PROJECT_PATH}")
    logger.info(f"PID: {os.getpid()}")

    print("NL2SQL Bot 시작")
    print(f"동시성: {MAX_CONCURRENT_REQUESTS}개, 대기열: {REQUEST_QUEUE_SIZE}개")
    print(f"PID: {os.getpid()}")
    handler.start()
