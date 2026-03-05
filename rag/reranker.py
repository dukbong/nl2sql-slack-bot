"""
RAG 리랭킹 모듈

Cross-Encoder를 사용한 재순위화 기능을 제공합니다.
"""
import logging
from typing import Optional

from config.ab_test import ABTestConfig

logger = logging.getLogger('nl2sql.rag')

# 리랭킹 설정
# 다국어 SOTA 모델 (한국어 지원)
RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"
DEFAULT_RERANK_K = 10  # 리랭킹 전 후보 수

# 싱글톤 리랭커
_reranker = None


def _get_reranker():
    """리랭커(Cross-Encoder) 초기화 (싱글톤)"""
    global _reranker
    if _reranker is None:
        try:
            from sentence_transformers import CrossEncoder
            _reranker = CrossEncoder(RERANKER_MODEL)
            logger.info(f"리랭커 로드: {RERANKER_MODEL}")
        except ImportError:
            logger.warning("리랭커 사용 불가: sentence-transformers 설치 필요")
            raise
    return _reranker


def search_similar_with_rerank(
    question: str,
    top_k: int = 3,
    rerank_k: int = DEFAULT_RERANK_K,
    category: str = None,
    min_score: float = None,
    auto_category: bool = True
) -> list:
    """
    리랭킹을 적용한 유사 데이터셋 검색

    1단계: 벡터 검색으로 rerank_k개 후보 추출
    2단계: Cross-encoder로 재순위화
    3단계: 상위 top_k개 반환

    Args:
        question: 검색할 질문
        top_k: 반환할 결과 수
        rerank_k: 리랭킹 전 후보 수
        category: 카테고리 필터 (선택)
        min_score: 최소 유사도 임계값 (선택)
        auto_category: 카테고리 자동 추론 여부

    Returns:
        유사한 데이터셋 리스트 (리랭킹 점수 포함)
    """
    # 순환 임포트 방지
    from rag.vector_store import search_similar, DEFAULT_MIN_SCORE
    from rag.category import infer_category

    # 카테고리 자동 추론
    if category is None and auto_category:
        category = infer_category(question)

    # 1단계: 벡터 검색으로 후보 추출
    candidates = search_similar(
        question=question,
        top_k=rerank_k,
        category=category,
        min_score=0.5  # 1단계 후보 선정 임계값
    )

    if len(candidates) <= 1:
        # 후보가 1개 이하면 리랭킹 불필요
        return candidates[:top_k]

    # 2단계: Cross-encoder로 재순위화
    try:
        reranker = _get_reranker()

        # 질문-후보 쌍 생성
        pairs = [(question, c['question']) for c in candidates]
        scores = reranker.predict(pairs)

        # 점수 추가 및 재정렬
        for i, candidate in enumerate(candidates):
            candidate['rerank_score'] = float(scores[i])

        candidates.sort(key=lambda x: x['rerank_score'], reverse=True)
        logger.info(f"리랭킹 완료: {len(candidates)}개 후보 -> 상위 {top_k}개 선택")

    except Exception as e:
        logger.warning(f"리랭킹 실패, 원본 순서 유지: {e}")

    # 3단계: 최소 유사도 임계값 적용 후 반환
    effective_min_score = min_score if min_score is not None else DEFAULT_MIN_SCORE
    result = [c for c in candidates if c.get('score', 0) >= effective_min_score]

    return result[:top_k]


def search_hybrid_with_rerank(
    question: str,
    top_k: int = None,
    rerank_k: int = DEFAULT_RERANK_K,
    category: str = None,
    min_score: float = None,
    auto_category: bool = True,
    bm25_weight: float = 0.3,
    vector_weight: float = 0.7,
    dynamic_top_k: bool = None  # None이면 A/B 테스트 설정 따름
) -> list:
    """
    Hybrid Search + 리랭킹을 적용한 검색

    1단계: Hybrid Search (BM25 + 벡터)로 rerank_k개 후보 추출
    2단계: Cross-encoder로 재순위화
    3단계: 상위 top_k개 반환

    Args:
        question: 검색할 질문
        top_k: 반환할 결과 수 (None이면 dynamic_top_k 사용)
        rerank_k: 리랭킹 전 후보 수
        category: 카테고리 필터 (선택)
        min_score: 최소 유사도 임계값 (선택)
        auto_category: 카테고리 자동 추론 여부
        bm25_weight: BM25 점수 가중치
        vector_weight: 벡터 검색 점수 가중치
        dynamic_top_k: 질문 복잡도에 따라 top_k 자동 조정 (None이면 A/B 테스트 설정 따름)

    Returns:
        유사한 데이터셋 리스트 (리랭킹 점수 포함)
    """
    # 순환 임포트 방지
    from rag.vector_store import search_hybrid, DEFAULT_MIN_SCORE
    from rag.category import infer_category
    from rag.complexity import get_top_k_for_question

    # 카테고리 자동 추론
    if category is None and auto_category:
        category = infer_category(question)

    # A/B 테스트 설정 적용
    if dynamic_top_k is None:
        dynamic_top_k = ABTestConfig.is_week2_enabled()

    # Dynamic top_k: 질문 복잡도에 따라 자동 조정
    if top_k is None:
        if dynamic_top_k:
            # Week B: 동적 조정 (3-7개)
            top_k = get_top_k_for_question(question)
            logger.debug(f"Dynamic top_k enabled: {top_k} (based on query complexity)")
        else:
            # Week A: 고정 5개
            top_k = 5
            logger.debug(f"Dynamic top_k disabled: fixed at {top_k}")

    # 1단계: Hybrid Search로 후보 추출
    candidates = search_hybrid(
        question=question,
        top_k=rerank_k,
        bm25_weight=bm25_weight,
        vector_weight=vector_weight,
        category=category,
        min_score=0.5  # 1단계 후보 선정 임계값
    )

    if len(candidates) <= 1:
        # 후보가 1개 이하면 리랭킹 불필요
        return candidates[:top_k]

    # 2단계: Cross-encoder로 재순위화
    try:
        reranker = _get_reranker()

        # 질문-후보 쌍 생성
        pairs = [(question, c['question']) for c in candidates]
        scores = reranker.predict(pairs)

        # 점수 추가 및 재정렬
        for i, candidate in enumerate(candidates):
            candidate['rerank_score'] = float(scores[i])

        candidates.sort(key=lambda x: x['rerank_score'], reverse=True)
        logger.info(f"Hybrid+리랭킹 완료: {len(candidates)}개 후보 -> 상위 {top_k}개 선택")

    except Exception as e:
        logger.warning(f"리랭킹 실패, hybrid 점수 순서 유지: {e}")

    # 3단계: 최소 유사도 임계값 적용 후 반환
    effective_min_score = min_score if min_score is not None else DEFAULT_MIN_SCORE
    result = [c for c in candidates if c.get('score', 0) >= effective_min_score]

    return result[:top_k]
