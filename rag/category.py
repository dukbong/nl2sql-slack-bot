"""
RAG 카테고리 모듈

질문에서 카테고리를 추론하는 기능을 제공합니다.
키워드 매칭과 임베딩 기반 분류를 지원합니다.
"""
import logging
from typing import Optional, List, Dict, TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

logger = logging.getLogger('nl2sql.rag')

# 카테고리별 키워드 매핑 (순서 중요: 구체적인 키워드가 있는 카테고리를 먼저)
CATEGORY_KEYWORDS = {
    "배송": ["배송", "shipping", "택배", "운송", "배달", "tracking", "송장"],
    "재고": ["재고", "inventory", "stock", "입고", "출고", "수량"],
    "리뷰": ["리뷰", "후기", "평점", "review", "rating", "별점"],
    "결제": ["환불", "refund", "결제", "payment", "취소", "결제수단별"],
    "프로모션": ["쿠폰", "할인", "프로모션", "coupon", "discount", "promotion"],
    "매출": ["매출", "revenue", "sales", "정산", "수익"],
    "상품": ["상품", "옵션", "가격", "상품명", "product", "item", "price", "카테고리"],
    "주문": ["주문", "order", "구매", "purchase", "주문번호"],
    "고객": ["고객", "회원", "customer", "member", "가입", "탈퇴", "user", "포인트"],
    "판매자": ["판매자", "셀러", "seller", "공급자", "supplier"],
}

# 카테고리별 대표 질문 (임베딩 기반 분류용)
CATEGORY_EXAMPLES = {
    "배송": ["배송 상태 조회", "택배 추적", "송장번호 검색", "배송 현황"],
    "재고": ["재고 확인", "입고 내역", "출고 수량", "재고 부족 상품"],
    "리뷰": ["상품 리뷰 목록", "평점 높은 상품", "리뷰 통계", "별점 분포"],
    "결제": ["환불 이력 조회", "결제 수단별 통계", "취소 내역", "결제 현황"],
    "프로모션": ["쿠폰 조회", "할인 적용", "프로모션 현황", "쿠폰 사용률"],
    "매출": ["오늘 매출", "결제 금액", "정산 금액", "수익 조회"],
    "상품": ["상품 정보", "가격 조회", "상품명 찾기", "옵션 목록", "카테고리별 상품"],
    "주문": ["주문 조회", "구매 내역", "주문 번호 검색", "주문 상태"],
    "고객": ["고객 정보", "회원 조회", "가입 현황", "탈퇴 회원", "포인트 조회"],
    "판매자": ["판매자 정보", "셀러 조회", "공급자 목록"],
}

# 카테고리 centroid 캐싱
_category_centroids: Dict[str, "np.ndarray"] = {}


def infer_category(question: str) -> Optional[str]:
    """
    질문에서 카테고리 자동 추론 (키워드 기반)

    Args:
        question: 사용자 질문

    Returns:
        추론된 카테고리 또는 None
    """
    question_lower = question.lower()

    # 각 카테고리별 매칭 점수 계산
    scores = {}
    for category, keywords in CATEGORY_KEYWORDS.items():
        score = sum(1 for kw in keywords if kw.lower() in question_lower)
        if score > 0:
            scores[category] = score

    if not scores:
        return None

    # 가장 높은 점수의 카테고리 반환
    best_category = max(scores, key=scores.get)
    logger.debug(f"카테고리 추론: '{question[:30]}...' -> {best_category} (점수: {scores[best_category]})")
    return best_category


def _compute_category_centroids():
    """카테고리별 임베딩 중심점 계산"""
    global _category_centroids
    import numpy as np

    # 순환 임포트 방지
    from rag.vector_store import _get_embedding_function

    embedding_fn = _get_embedding_function()

    for cat, examples in CATEGORY_EXAMPLES.items():
        # E5 모델은 query: 프리픽스 필요
        prefixed_examples = [f"query: {ex}" for ex in examples]
        embeddings = embedding_fn(prefixed_examples)
        _category_centroids[cat] = np.mean(embeddings, axis=0)

    logger.info(f"카테고리 centroid 계산 완료: {len(_category_centroids)}개")


def _cosine_similarity(a: "np.ndarray", b: "np.ndarray") -> float:
    """코사인 유사도 계산"""
    import numpy as np
    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return float(np.dot(a, b) / (norm_a * norm_b))


def infer_category_embedding(question: str, threshold: float = 0.5) -> Optional[str]:
    """
    임베딩 기반 카테고리 추론

    질문의 임베딩과 각 카테고리 centroid 간의 코사인 유사도를 비교합니다.

    Args:
        question: 사용자 질문
        threshold: 최소 유사도 임계값 (기본 0.5)

    Returns:
        추론된 카테고리 또는 None
    """
    global _category_centroids
    import numpy as np

    # centroid가 없으면 계산
    if not _category_centroids:
        _compute_category_centroids()

    # 순환 임포트 방지
    from rag.vector_store import _get_embedding_function

    embedding_fn = _get_embedding_function()

    # 질문 임베딩
    q_emb = np.array(embedding_fn([f"query: {question}"])[0])

    # 각 카테고리와의 유사도 계산
    similarities = {
        cat: _cosine_similarity(q_emb, centroid)
        for cat, centroid in _category_centroids.items()
    }

    # 가장 높은 유사도의 카테고리 선택
    best = max(similarities, key=similarities.get)
    best_score = similarities[best]

    if best_score >= threshold:
        logger.debug(f"임베딩 카테고리 추론: '{question[:30]}...' -> {best} (유사도: {best_score:.3f})")
        return best

    logger.debug(f"임베딩 카테고리 추론 실패: 최고 유사도 {best_score:.3f} < 임계값 {threshold}")
    return None


def clear_category_cache():
    """카테고리 centroid 캐시 클리어"""
    global _category_centroids
    _category_centroids = {}
    logger.info("카테고리 centroid 캐시 클리어됨")
