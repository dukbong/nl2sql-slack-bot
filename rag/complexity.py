"""
Query Complexity Classifier

사용자 질문의 복잡도를 분석하여 적절한 예제 개수를 결정합니다.
"""

from typing import Literal

ComplexityLevel = Literal["simple", "medium", "complex"]


# Complexity indicators
SIMPLE_KEYWORDS = [
    "총", "전체", "얼마", "몇", "개수", "합계",
    "오늘", "어제", "이번 달", "지난 달",
    "있어", "보여줘", "알려줘"
]

MEDIUM_KEYWORDS = [
    "별", "상품별", "셀러별", "날짜별", "카테고리별", "회원별",
    "찾아줘", "검색", "필터",
    "최근", "이번 주", "지난 주",
    "ORDER ID", "order id", "주문번호"
]

COMPLEX_KEYWORDS = [
    "순위", "TOP", "랭킹", "상위", "하위",
    "전환율", "비율", "퍼센트", "%",
    "평균", "중간값", "분산",
    "비교", "차이", "증가율", "감소율",
    "분석", "통계", "추세", "패턴"
]


def classify_query_complexity(question: str, examples: list = None) -> ComplexityLevel:
    """
    질문의 복잡도를 분류

    Args:
        question: 사용자 질문
        examples: 검색된 유사 예제 (선택)

    Returns:
        "simple" | "medium" | "complex"
    """
    question_lower = question.lower()

    # 1. Keyword-based classification
    complex_score = sum(1 for kw in COMPLEX_KEYWORDS if kw.lower() in question_lower)
    medium_score = sum(1 for kw in MEDIUM_KEYWORDS if kw.lower() in question_lower)
    simple_score = sum(1 for kw in SIMPLE_KEYWORDS if kw.lower() in question_lower)

    # 2. Example-based classification (if provided)
    if examples:
        # Count unique tables across examples
        all_tables = set()
        for ex in examples[:3]:  # Check top 3 examples
            query = ex.get("query", "").upper()

            # Extract table names (simple heuristic)
            # Look for "FROM table" and "JOIN table" patterns
            import re
            from_tables = re.findall(r'FROM\s+`?(\w+)`?', query)
            join_tables = re.findall(r'JOIN\s+`?(\w+)`?', query)
            all_tables.update(from_tables + join_tables)

        table_count = len(all_tables)

        # Adjust score based on table count
        if table_count >= 4:
            complex_score += 2
        elif table_count >= 2:
            medium_score += 1

    # 3. Question length heuristic
    word_count = len(question.split())
    if word_count > 15:
        complex_score += 1
    elif word_count > 8:
        medium_score += 1

    # 4. Decision logic
    # Priority 1: Complex keywords are strong indicators
    # Even a single complex keyword (전환율, 비율, TOP, 순위) indicates complexity
    if complex_score >= 2:
        return "complex"
    elif complex_score >= 1:
        # Complex keyword present - override simple keywords
        # Only stay medium/simple if there's clear evidence it's simpler
        if simple_score >= 4 and medium_score == 0:
            return "simple"  # e.g., "오늘 어제 지난주 이번달 총 매출 비율" (unusual case)
        elif medium_score >= 1:
            return "complex"  # Has both complex and medium indicators
        else:
            return "complex"  # Has complex keyword, default to complex

    # Priority 2: Medium keywords
    elif medium_score >= 2:
        return "medium"
    elif medium_score >= 1 and simple_score == 0:
        return "medium"

    # Priority 3: Default to simple
    else:
        return "simple"


def get_optimal_top_k(complexity: ComplexityLevel) -> int:
    """
    복잡도에 따른 최적 예제 개수 반환

    Args:
        complexity: Query complexity level

    Returns:
        Optimal number of examples to retrieve
    """
    mapping = {
        "simple": 3,   # 단순 집계: 3개면 충분
        "medium": 5,   # 조인 1-2개: 5개
        "complex": 7   # 복잡한 쿼리: 7개
    }
    return mapping[complexity]


def get_top_k_for_question(question: str, examples: list = None) -> int:
    """
    질문에 대한 최적 예제 개수를 직접 반환 (편의 함수)

    Args:
        question: 사용자 질문
        examples: 검색된 유사 예제 (선택)

    Returns:
        Optimal number of examples
    """
    complexity = classify_query_complexity(question, examples)
    return get_optimal_top_k(complexity)


# Debug helper
def explain_complexity(question: str, examples: list = None) -> dict:
    """
    복잡도 분류 근거를 설명 (디버깅용)

    Returns:
        {
            "complexity": "simple|medium|complex",
            "top_k": int,
            "reasons": [str],
            "scores": {"simple": int, "medium": int, "complex": int}
        }
    """
    question_lower = question.lower()

    # Calculate scores
    complex_keywords_found = [kw for kw in COMPLEX_KEYWORDS if kw.lower() in question_lower]
    medium_keywords_found = [kw for kw in MEDIUM_KEYWORDS if kw.lower() in question_lower]
    simple_keywords_found = [kw for kw in SIMPLE_KEYWORDS if kw.lower() in question_lower]

    complex_score = len(complex_keywords_found)
    medium_score = len(medium_keywords_found)
    simple_score = len(simple_keywords_found)

    reasons = []

    # Keyword reasons
    if complex_keywords_found:
        reasons.append(f"복잡 키워드: {', '.join(complex_keywords_found[:3])}")
    if medium_keywords_found:
        reasons.append(f"중간 키워드: {', '.join(medium_keywords_found[:3])}")
    if simple_keywords_found:
        reasons.append(f"단순 키워드: {', '.join(simple_keywords_found[:3])}")

    # Example-based
    if examples:
        all_tables = set()
        for ex in examples[:3]:
            query = ex.get("query", "").upper()
            import re
            from_tables = re.findall(r'FROM\s+`?(\w+)`?', query)
            join_tables = re.findall(r'JOIN\s+`?(\w+)`?', query)
            all_tables.update(from_tables + join_tables)

        table_count = len(all_tables)
        if table_count > 0:
            reasons.append(f"예제 테이블 수: {table_count}")

        if table_count >= 4:
            complex_score += 2
        elif table_count >= 2:
            medium_score += 1

    # Length heuristic
    word_count = len(question.split())
    if word_count > 15:
        reasons.append(f"긴 질문: {word_count}단어")
        complex_score += 1
    elif word_count > 8:
        reasons.append(f"중간 길이 질문: {word_count}단어")
        medium_score += 1

    # Final classification
    complexity = classify_query_complexity(question, examples)
    top_k = get_optimal_top_k(complexity)

    return {
        "complexity": complexity,
        "top_k": top_k,
        "reasons": reasons,
        "scores": {
            "simple": simple_score,
            "medium": medium_score,
            "complex": complex_score
        }
    }
