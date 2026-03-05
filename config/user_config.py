"""
사용자 설정 로더 모듈
- JSON 파일에서 허용된 사용자 목록을 로드
- 60초 간격으로 파일 변경 감지 및 자동 갱신
"""
import json
import os
import time
import logging

logger = logging.getLogger('nl2sql.config')

# 설정 파일 경로
CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
ALLOWED_USERS_FILE = os.path.join(CONFIG_DIR, 'allowed_users.json')

# 캐시 설정
_cache = {
    'allowed_users': set(),
    'last_check': 0,
    'last_mtime': 0
}
CACHE_TTL = 60  # 초


def _load_allowed_users() -> set[str]:
    """
    JSON 파일에서 허용된 사용자 목록을 로드
    파일 없음/파싱 오류 시 빈 set 반환
    """
    try:
        with open(ALLOWED_USERS_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            users = set(data.get('allowed_users', []))
            logger.info(f"허용된 사용자 {len(users)}명 로드됨")
            return users
    except FileNotFoundError:
        logger.warning(f"사용자 설정 파일 없음: {ALLOWED_USERS_FILE}")
        return set()
    except json.JSONDecodeError as e:
        logger.error(f"사용자 설정 파일 파싱 오류: {e}")
        return set()
    except Exception as e:
        logger.error(f"사용자 설정 로드 실패: {e}")
        return set()


def get_allowed_users() -> set[str]:
    """
    캐시된 허용 사용자 목록 반환
    60초마다 파일 변경 확인 후 자동 갱신
    """
    current_time = time.time()

    # 캐시 TTL 확인
    if current_time - _cache['last_check'] < CACHE_TTL:
        return _cache['allowed_users']

    _cache['last_check'] = current_time

    # 파일 변경 확인
    try:
        current_mtime = os.path.getmtime(ALLOWED_USERS_FILE)
        if current_mtime != _cache['last_mtime']:
            _cache['allowed_users'] = _load_allowed_users()
            _cache['last_mtime'] = current_mtime
    except FileNotFoundError:
        if _cache['allowed_users']:  # 이전에 로드된 적 있으면 경고
            logger.warning("사용자 설정 파일이 삭제됨, 빈 목록으로 전환")
        _cache['allowed_users'] = set()
        _cache['last_mtime'] = 0

    return _cache['allowed_users']


def is_user_allowed(user_id: str) -> bool:
    """
    사용자 ID가 허용 목록에 있는지 확인
    """
    return user_id in get_allowed_users()


# 모듈 로드 시 초기 로드 수행
_cache['allowed_users'] = _load_allowed_users()
try:
    _cache['last_mtime'] = os.path.getmtime(ALLOWED_USERS_FILE)
except FileNotFoundError:
    pass
