"""
nl2sql-slack-bot 상수 모듈

모든 매직 넘버와 설정값을 중앙 관리합니다.
"""
from datetime import timedelta

# 디렉토리 경로
LOGS_DIR = "logs"
DATA_DIR = "data"

# 로깅 설정
LOG_MAX_BYTES = 10 * 1024 * 1024  # 10MB
LOG_BACKUP_COUNT = 5
LOG_FORMAT = '%(asctime)s [%(name)s] %(message)s'
LOG_DATE_FORMAT = '%Y-%m-%d %H:%M:%S'

# 로그 파일 경로
NL2SQL_LOG_FILE = "logs/nl2sql.log"
RAG_AUDIT_LOG_FILE = "logs/rag_audit.log"
FEEDBACK_CRON_LOG_FILE = "logs/feedback_cron.log"

# 동시성 제어
MAX_CONCURRENT_REQUESTS = 10
REQUEST_QUEUE_SIZE = 50

# 스레드 맥락 설정
# - 메시지 개수: 3개 (비용 최적화 - 기존 300 tokens 대비 6배)
#   * 봇 응답 2개: 825 tokens × 2 = 1,650 tokens
#   * 사용자 질문 1개: 150 tokens × 1 = 150 tokens
#   * 총: ~1,800 tokens
# - Slack API: limit 계산식 = MAX_MESSAGES × 2 + 2 (삭제 메시지 여유)
# - 캐싱: 10초 TTL, LRU 100개, 키=(thread_ts, last_message_ts)
import os
USE_THREAD_CONTEXT = os.getenv("USE_THREAD_CONTEXT", "True").lower() == "true"
THREAD_CONTEXT_MAX_MESSAGES = 10  # 최대 메시지 수
THREAD_API_LIMIT = 20  # API 조회 한도 (파일 업로드 메시지 등을 고려하여 넉넉하게)
THREAD_MESSAGE_MAX_LENGTH = 500  # 메시지당 최대 길이 (chars, SQL 제외)
THREAD_CONTEXT_CACHE_TTL = 10  # 캐시 TTL (초) - 짧게 유지하여 stale 방지
MAX_CACHE_SIZE = 100  # LRU 캐시 최대 크기

# Slack 제한
SLACK_BLOCK_TEXT_MAX = 2900
SLACK_MAX_BLOCKS = 50

# Claude CLI 설정
CLAUDE_TIMEOUT_SEC = None  # 무제한 대기 (타임아웃 제거)
CLAUDE_DEBUG_ENABLED = True  # Claude 내부 동작 디버그 로그 활성화
CLAUDE_DEBUG_FILE = "logs/claude_debug.log"  # Claude 디버그 로그 파일 경로

# 파일 업로드 허용 확장자
ALLOWED_FILE_EXTENSIONS = ('.csv', '.xlsx', '.xls', '.txt', '.json', '.xml', '.pdf')

# 파일 다운로드 병렬 처리
MAX_DOWNLOAD_WORKERS = 5

# 응답 요약 길이
RESPONSE_SUMMARY_MAX_LENGTH = 2500
QUERY_DISPLAY_MAX_LENGTH = 200
RESPONSE_TRUNCATE_LENGTH = 1000

# RAG 설정
RAG_ENABLED = True  # RAG 기능 활성화 여부
RAG_TOP_K = 5  # 프롬프트에 삽입할 유사 예제 수
RAG_MIN_SCORE = 0.6  # 최소 유사도 임계값 (0~1) - 2단계 최종 임계값

# RAG 캐싱 설정
RAG_EMBEDDING_CACHE_SIZE = 100  # 임베딩 캐시 최대 항목 수
RAG_WARMUP_ON_START = True  # 봇 시작 시 warm-up 실행 여부

# RAG 리랭킹 설정
RAG_RERANK_ENABLED = True  # 리랭킹 사용 여부
RAG_RERANK_K = 15  # 리랭킹 전 후보 수
RAG_RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"  # 다국어 지원 모델

# RAG 카테고리 자동 추론
RAG_AUTO_CATEGORY = False  # 카테고리 자동 추론 사용 여부 (쿼리 수가 적어 필터링 비활성화)

# Hybrid Search 설정
RAG_HYBRID_ENABLED = True  # Hybrid Search 사용 여부
RAG_HYBRID_BM25_WEIGHT = 0.3  # BM25 점수 가중치
RAG_HYBRID_VECTOR_WEIGHT = 0.7  # 벡터 검색 점수 가중치

# 쿼리 로그 설정 (queries.yaml 자동 추가용)
QUERY_LOG_ENABLED = True  # 성공한 쿼리 로깅 여부
QUERY_LOG_FILE = "logs/query_log.jsonl"  # 로그 파일명
QUERY_LOG_MAX_LENGTH = 2000  # 응답 최대 저장 길이

# 요청 패턴 로깅 설정 (무관 요청 분석용)
REQUEST_LOG_ENABLED = True  # 모든 요청 로깅 여부
REQUEST_LOG_FILE = "logs/request_log.jsonl"  # 요청 로그 파일명

# 피드백 자동 수집 설정 (Slack 반응 기반)
FEEDBACK_ENABLED = True  # 피드백 수집 활성화 여부
FEEDBACK_SCHEDULE_TIMES = ["13:00", "00:00"]  # 실행 시간 (cron에서 설정)
FEEDBACK_LOOKBACK_HOURS = 13  # 기본 조회 기간 (cron --hours로 override)
FEEDBACK_MIN_REACTIONS = 1  # 최소 반응 수 (1개 이상이면 피드백)
FEEDBACK_BACKUP_ENABLED = True  # queries.yaml 백업 활성화
FEEDBACK_CHANNEL_ID = None  # None = 전체 채널, 특정 ID = 해당 채널만
FEEDBACK_LOG_FILE = "logs/feedback_log.jsonl"  # 피드백 로그 파일명

# 폴백 설정 (SPOF 해소)
FALLBACK_ENABLED = True  # Claude CLI 실패 시 RAG 기반 폴백 사용
FALLBACK_MIN_SCORE = 0.8  # 폴백 시 최소 유사도 점수 (0~1)


# LLM 질문 생성 설정
LLM_QUESTIONS_PER_QUERY = 3  # SQL당 생성할 질문 수
LLM_BATCH_SIZE = 5  # 배치 처리 크기
LLM_RATE_LIMIT_DELAY = 1.0  # 요청 간 지연(초)

# 중복 체크 설정
DUPLICATE_VECTOR_THRESHOLD = 0.9  # 90% 이상 유사시 중복 판정
