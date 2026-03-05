"""
Anti-Pattern Library

Known SQL 생성 실패 패턴을 수집하고, 관련 질문에 부정 예제로 제공합니다.
"""

from typing import List, Dict

# Anti-pattern definitions
# Each anti-pattern includes:
# - keywords: 질문에 이 키워드가 있으면 관련성 있음
# - tables: 예제에 이 테이블이 있으면 관련성 있음
# - wrong_sql: 잘못된 SQL 예제
# - correct_sql: 올바른 SQL 예제
# - explanation: 무엇이 잘못되었는지 설명

ANTI_PATTERNS = [
    {
        "name": "wrong_order_id_table",
        "keywords": ["ORDER ID", "item_id", "주문 ID", "주문번호"],
        "tables": ["order_items", "orders"],
        "wrong_sql": """
-- ❌ 잘못된 예: order_items.item_id를 주문 ID로 혼동
SELECT *
FROM order_items
WHERE item_id = 12345
""",
        "correct_sql": """
-- ✅ 올바른 예: orders.order_id가 실제 주문 ID
SELECT *
FROM orders
WHERE order_id = 12345
""",
        "explanation": "주문 ID는 `orders.order_id`입니다. `order_items.item_id`는 주문 항목 ID이므로 혼동하지 마세요!"
    },
    {
        "name": "missing_distinct_for_join",
        "keywords": ["리뷰", "review", "JOIN"],
        "tables": ["order_items", "reviews"],
        "wrong_sql": """
-- ❌ 잘못된 예: DISTINCT 없이 1:N JOIN (중복 발생)
SELECT oi.*, r.rating
FROM order_items oi
JOIN reviews r ON oi.item_id = r.item_id
""",
        "correct_sql": """
-- ✅ 올바른 예: DISTINCT로 중복 제거
SELECT DISTINCT oi.*, r.rating
FROM order_items oi
JOIN reviews r ON oi.item_id = r.item_id
""",
        "explanation": "1:N 관계 테이블 JOIN 시 `DISTINCT` 필수입니다."
    },
    {
        "name": "wrong_category_search",
        "keywords": ["카테고리", "category"],
        "tables": ["product_categories"],
        "wrong_sql": """
-- ❌ 잘못된 예: 카테고리를 문자열로 검색
SELECT *
FROM products
WHERE category LIKE '%전자%'
""",
        "correct_sql": """
-- ✅ 올바른 예: product_categories 테이블 JOIN
SELECT p.*
FROM products p
JOIN product_categories pc ON p.category_id = pc.category_id
WHERE pc.name = '전자제품'
""",
        "explanation": "카테고리 조회는 정규화된 `product_categories` 테이블을 JOIN하여 사용하세요."
    },
    {
        "name": "missing_payment_conditions",
        "keywords": ["매출", "결제", "수익", "매출액"],
        "tables": ["orders"],
        "wrong_sql": """
-- ❌ 잘못된 예: 결제 완료 조건 누락
SELECT SUM(total_amount) AS total_sales
FROM orders
WHERE DATE(created_at) = CURDATE()
""",
        "correct_sql": """
-- ✅ 올바른 예: status='paid' AND refund_status!='full_refund' 필수
SELECT SUM(total_amount) AS total_sales
FROM orders
WHERE DATE(created_at) = CURDATE()
  AND status = 'paid'
  AND refund_status != 'full_refund'
""",
        "explanation": "매출/결제 관련 쿼리는 `status = 'paid' AND refund_status != 'full_refund'` 조건이 필수입니다."
    },
    {
        "name": "using_in_instead_of_exists",
        "keywords": ["존재", "있는지", "포함"],
        "tables": ["orders", "customers"],
        "wrong_sql": """
-- ❌ 비효율: IN 서브쿼리 (느림)
SELECT *
FROM orders o
WHERE o.customer_id IN (
    SELECT customer_id
    FROM customers
    WHERE created_at >= '2024-01-01'
)
""",
        "correct_sql": """
-- ✅ 효율적: EXISTS 사용 (빠름)
SELECT *
FROM orders o
WHERE EXISTS (
    SELECT 1
    FROM customers c
    WHERE c.customer_id = o.customer_id
      AND c.created_at >= '2024-01-01'
)
""",
        "explanation": "존재 여부 확인은 `EXISTS (서브쿼리)`를 사용하세요. IN보다 성능이 좋습니다."
    },
    {
        "name": "missing_null_handling",
        "keywords": ["마진", "비율", "퍼센트", "나누기"],
        "tables": ["order_items"],
        "wrong_sql": """
-- ❌ 잘못된 예: NULL 처리 없음 (division by zero)
SELECT
    (unit_price - cost_price) / unit_price * 100 AS margin_rate
FROM order_items
""",
        "correct_sql": """
-- ✅ 올바른 예: IFNULL로 NULL 처리
SELECT
    IFNULL((unit_price - cost_price) / NULLIF(unit_price, 0) * 100, 0) AS margin_rate
FROM order_items
""",
        "explanation": "나눗셈 계산 시 `IFNULL(계산식, 0)`과 `NULLIF(unit_price, 0)`로 division by zero 방지가 필수입니다."
    }
]


def is_antipattern_relevant(pattern: dict, question: str, examples: List[dict]) -> bool:
    """
    Anti-pattern이 현재 질문 및 예제와 관련이 있는지 판단

    Args:
        pattern: Anti-pattern 설정
        question: 사용자 질문
        examples: 검색된 예제 리스트

    Returns:
        True if relevant, False otherwise
    """
    question_lower = question.lower()

    # Check keywords in question
    for keyword in pattern["keywords"]:
        if keyword.lower() in question_lower:
            return True

    # Check tables in examples
    if pattern["tables"]:
        for example in examples:
            example_query = example.get("query", "").lower()
            for table in pattern["tables"]:
                if table.lower() in example_query:
                    return True

    return False


def get_relevant_antipatterns(question: str, examples: List[dict], max_count: int = 2) -> List[Dict]:
    """
    질문과 예제에 관련된 anti-pattern 선택

    Args:
        question: 사용자 질문
        examples: 검색된 예제 리스트
        max_count: 최대 반환할 anti-pattern 개수

    Returns:
        관련 anti-pattern 리스트 (우선순위순)
    """
    # Score each pattern: keyword match = 2, table match = 1
    scored_patterns = []

    question_lower = question.lower()

    for pattern in ANTI_PATTERNS:
        score = 0

        # Check keyword match (higher priority)
        has_keyword_match = False
        for keyword in pattern["keywords"]:
            if keyword.lower() in question_lower:
                score += 2
                has_keyword_match = True
                break

        # Check table match (lower priority)
        if pattern["tables"]:
            for example in examples:
                example_query = example.get("query", "").lower()
                for table in pattern["tables"]:
                    if table.lower() in example_query:
                        score += 1
                        break
                if score > (2 if has_keyword_match else 0):
                    break  # Already found table match

        if score > 0:
            scored_patterns.append((score, pattern))

    # Sort by score (descending) and take top max_count
    scored_patterns.sort(key=lambda x: x[0], reverse=True)
    relevant = [pattern for score, pattern in scored_patterns[:max_count]]

    return relevant


def format_antipatterns(question: str, examples: List[dict], max_count: int = 2) -> str:
    """
    Anti-pattern을 프롬프트에 삽입할 형식으로 변환

    Args:
        question: 사용자 질문
        examples: 검색된 예제 리스트
        max_count: 최대 포함할 anti-pattern 개수

    Returns:
        프롬프트에 삽입할 문자열
    """
    relevant = get_relevant_antipatterns(question, examples, max_count)

    if not relevant:
        return ""

    lines = [
        "",
        "<anti_patterns>",
        "## 흔한 실수 (이렇게 하지 마세요)",
        ""
    ]

    for i, pattern in enumerate(relevant, 1):
        lines.append(f"### 실수 {i}: {pattern['explanation']}")
        lines.append("")
        lines.append(pattern["wrong_sql"].strip())
        lines.append("")
        lines.append(pattern["correct_sql"].strip())
        lines.append("")

    lines.append("</anti_patterns>")
    lines.append("")

    return "\n".join(lines)


# Debug helper
def explain_antipattern_selection(question: str, examples: List[dict]) -> Dict:
    """
    Anti-pattern 선택 근거를 설명 (디버깅용)

    Returns:
        {
            "total_patterns": int,
            "relevant_patterns": [str],
            "reasons": {pattern_name: [str]}
        }
    """
    relevant_names = []
    reasons = {}

    for pattern in ANTI_PATTERNS:
        if is_antipattern_relevant(pattern, question, examples):
            relevant_names.append(pattern["name"])

            pattern_reasons = []

            # Check keywords
            question_lower = question.lower()
            for keyword in pattern["keywords"]:
                if keyword.lower() in question_lower:
                    pattern_reasons.append(f"Keyword matched: {keyword}")

            # Check tables
            for example in examples:
                example_query = example.get("query", "").lower()
                for table in pattern["tables"]:
                    if table.lower() in example_query:
                        pattern_reasons.append(f"Table matched: {table}")
                        break

            reasons[pattern["name"]] = pattern_reasons

    return {
        "total_patterns": len(ANTI_PATTERNS),
        "relevant_patterns": relevant_names,
        "reasons": reasons
    }
