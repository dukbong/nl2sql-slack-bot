"""
RAG 캐싱 모듈

임베딩 캐싱 및 Warm-up 기능을 제공합니다.
"""
import hashlib
import logging
import time
from functools import lru_cache

logger = logging.getLogger('nl2sql.rag')

# 캐싱 설정
EMBEDDING_CACHE_SIZE = 100  # 최대 캐시 항목 수

# Warm-up 상태
_is_warmed_up = False


def _normalize_query(query: str) -> str:
    """쿼리 정규화 (캐시 키 생성용)"""
    return query.strip().lower()


def _hash_query(query: str) -> str:
    """쿼리 해시 생성"""
    return hashlib.md5(query.encode('utf-8')).hexdigest()


@lru_cache(maxsize=EMBEDDING_CACHE_SIZE)
def _get_cached_embedding_hash(query_hash: str, query: str, embedding_fn_id: int) -> tuple:
    """
    자주 사용되는 질문의 임베딩 캐싱

    Args:
        query_hash: 쿼리 해시 (캐시 키)
        query: 원본 쿼리 (실제 임베딩 생성용)
        embedding_fn_id: 임베딩 함수 ID (캐시 무효화용)

    Returns:
        임베딩 벡터 (tuple로 변환하여 hashable)
    """
    # 순환 임포트 방지를 위해 함수 내에서 임포트
    from rag.vector_store import _get_embedding_function

    embedding_fn = _get_embedding_function()
    # E5 모델은 query: 프리픽스 필요
    embedding = embedding_fn([f"query: {query}"])[0]
    return tuple(embedding)


def warmup() -> dict:
    """
    봇 시작 시 모델 사전 로드

    첫 요청 시 발생하는 3-5초 지연을 제거합니다.

    Returns:
        dict: Warm-up 결과 통계
    """
    global _is_warmed_up

    # 순환 임포트 방지
    from rag.vector_store import _get_collection, _get_embedding_function, search_similar, EMBEDDING_MODEL, _build_bm25_index
    from rag.reranker import _get_reranker

    start_time = time.time()

    # 1. Chroma 컬렉션 초기화
    collection = _get_collection()
    collection_count = collection.count()

    # 2. 임베딩 모델 로드 (더미 검색으로)
    if collection_count > 0:
        search_similar("테스트 질문", top_k=1)
    else:
        # 컬렉션이 비어있어도 임베딩 함수만 초기화
        _get_embedding_function()

    # 3. 리랭커 로드 (선택적)
    try:
        _get_reranker()
        reranker_loaded = True
    except ImportError:
        reranker_loaded = False
        logger.warning("리랭커 로드 실패: sentence-transformers CrossEncoder 필요")

    # 4. BM25 인덱스 빌드
    bm25_index, bm25_examples = _build_bm25_index()
    bm25_loaded = bm25_index is not None
    bm25_count = len(bm25_examples) if bm25_examples else 0
    if bm25_loaded:
        logger.info(f"BM25 인덱스 로드: {bm25_count}개 문서")

    elapsed = time.time() - start_time
    _is_warmed_up = True

    result = {
        "elapsed_seconds": round(elapsed, 2),
        "collection_count": collection_count,
        "embedding_model": EMBEDDING_MODEL,
        "reranker_loaded": reranker_loaded,
        "bm25_loaded": bm25_loaded,
        "bm25_count": bm25_count,
        "cache_size": EMBEDDING_CACHE_SIZE
    }

    logger.info(f"Warm-up 완료: {elapsed:.2f}초 (데이터셋 {collection_count}개, BM25 {bm25_count}개)")
    return result


def is_warmed_up() -> bool:
    """Warm-up 상태 확인"""
    return _is_warmed_up


def get_cache_info() -> dict:
    """캐시 통계 조회"""
    cache_info = _get_cached_embedding_hash.cache_info()
    return {
        "hits": cache_info.hits,
        "misses": cache_info.misses,
        "maxsize": cache_info.maxsize,
        "currsize": cache_info.currsize,
        "hit_rate": round(cache_info.hits / max(cache_info.hits + cache_info.misses, 1) * 100, 1)
    }


def clear_cache():
    """임베딩 캐시 클리어"""
    _get_cached_embedding_hash.cache_clear()
    logger.info("임베딩 캐시 클리어됨")
