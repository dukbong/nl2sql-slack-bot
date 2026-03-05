"""
RAG 프롬프트 포맷팅 모듈

검색된 데이터셋을 프롬프트에 삽입할 형식으로 변환합니다.
"""

from config.ab_test import ABTestConfig

# =============================================================================
# Critical Rules (Always Shown)
# =============================================================================

CRITICAL_RULES = """<critical_rules>
## 필수 확인사항 (항상 적용)

1. **SELECT 문만 실행** - INSERT, UPDATE, DELETE, DROP 절대 금지
2. **LIMIT 기본 적용** - 명시 없으면 LIMIT 100 자동 추가
3. **결제 완료 조건** - 매출/결제 관련 쿼리는 `status = 'paid' AND refund_status != 'full_refund'` 필수
</critical_rules>
"""

SQL_VERIFICATION = """<sql_verification>
## SQL 의미 검증 (필수)

SQL 작성 후 실행 전, 반드시 확인:

1. **컬럼-의미 일치 확인**: 이 SQL을 한국어로 읽었을 때 "___를 조회합니다"가 사용자 질문과 일치하는가?
   - 불일치 시 TERM_MAPPING.md에서 정확한 컬럼 재확인
   - 계산이 필요한 용어(리드타임, 전환율 등)는 단순 컬럼이 아닌 계산식이 필요할 수 있음

2. **결과 건수 상식 점검**: 예상 결과 규모가 질문의 맥락과 맞는가?
   - "카테고리별 평균" → 수십 행 예상 (수백 행이면 GROUP BY 재확인)
</sql_verification>
"""

# =============================================================================
# Context-Specific Rules (Conditionally Shown)
# =============================================================================

CONTEXT_RULES = {
    "order_id": {
        "keywords": ["ORDER ID", "item_id", "주문 ID"],
        "tables": ["orders", "order_items"],
        "rule": "- **주문 ID** = `orders.order_id` (order_items.item_id와 혼동 주의!)"
    },
    "product_name": {
        "keywords": ["상품명", "product name"],
        "tables": ["products"],
        "rule": "- **상품명** = `products.name`"
    },
    "shipping": {
        "keywords": ["배송", "shipping", "택배"],
        "tables": ["shipments"],
        "rule": "- **배송 조회** 시 `shipments` 테이블 JOIN 필요"
    },
    "inventory": {
        "keywords": ["재고", "inventory", "stock"],
        "tables": ["inventory"],
        "rule": "- **재고 조회**: `inventory` 테이블에서 `quantity` 확인"
    },
    "exists": {
        "keywords": ["EXISTS", "존재", "서브쿼리"],
        "tables": [],
        "rule": "- **존재 여부 확인**: `EXISTS (서브쿼리)` 사용 (IN보다 성능 우수)"
    },
    "margin": {
        "keywords": ["마진", "margin", "수익률"],
        "tables": [],
        "rule": "- **마진율 계산**: `(판매가 - 공급가) / 판매가 * 100`"
    },
    "null_handling": {
        "keywords": ["NULL", "IFNULL", "null"],
        "tables": [],
        "rule": "- **NULL 처리**: `IFNULL(계산식, 0)` 필수 (division by zero 방지)"
    },
    "category": {
        "keywords": ["카테고리", "category"],
        "tables": ["product_categories"],
        "rule": "- **카테고리 조회**: `product_categories` 테이블 JOIN 사용"
    }
}


def is_rule_relevant(rule_config: dict, question: str, examples: list) -> bool:
    """
    규칙이 현재 질문 및 예제와 관련이 있는지 판단

    Args:
        rule_config: 규칙 설정 (keywords, tables, rule)
        question: 사용자 질문
        examples: 검색된 예제 리스트

    Returns:
        True if relevant, False otherwise
    """
    question_lower = question.lower()

    # Check keywords in question
    for keyword in rule_config["keywords"]:
        if keyword.lower() in question_lower:
            return True

    # Check tables in examples
    if rule_config["tables"]:
        for example in examples:
            example_query = example.get("query", "").lower()
            for table in rule_config["tables"]:
                if table.lower() in example_query:
                    return True

    return False


def format_context_specific_rules(question: str, examples: list) -> str:
    """
    질문과 예제에 관련된 context-specific 규칙만 선택

    Args:
        question: 사용자 질문
        examples: 검색된 예제 리스트

    Returns:
        Context-specific rules string
    """
    relevant_rules = []

    for rule_name, rule_config in CONTEXT_RULES.items():
        if is_rule_relevant(rule_config, question, examples):
            relevant_rules.append(rule_config["rule"])

    if not relevant_rules:
        return ""

    lines = [
        "",
        "<context_specific_rules>",
        "## 이 질문에 관련된 패턴",
        ""
    ]
    lines.extend(relevant_rules)
    lines.append("</context_specific_rules>")
    lines.append("")

    return "\n".join(lines)


def format_examples_for_prompt(
    examples: list,
    include_guidelines: bool = True,
    question: str = "",
    include_antipatterns: bool = None  # None이면 A/B 테스트 설정 따름
) -> str:
    """
    검색된 데이터셋을 프롬프트에 삽입할 형식으로 변환

    Args:
        examples: search_similar()의 반환값
        include_guidelines: SQL 생성 가이드라인 포함 여부
        question: 사용자 질문 (context-specific rules 판단용)
        include_antipatterns: Anti-pattern 포함 여부 (None이면 A/B 테스트 설정 따름)

    Returns:
        프롬프트에 삽입할 문자열
    """
    # A/B 테스트 설정 적용
    if include_antipatterns is None:
        include_antipatterns = ABTestConfig.is_week2_enabled()

    # Context-specific rules용 question 처리
    # Week A (베이스라인)에서는 context-specific rules 비활성화
    context_question = question if ABTestConfig.is_week2_enabled() else ""

    lines = []

    # SQL 생성 가이드라인
    if include_guidelines:
        # Always show critical rules
        lines.append(CRITICAL_RULES)
        lines.append(SQL_VERIFICATION)

        # Week 2: Context-specific rules
        if context_question and examples:
            context_rules = format_context_specific_rules(context_question, examples)
            if context_rules:
                lines.append(context_rules)

        # Week 2: Anti-patterns
        if include_antipatterns and question and examples:
            from rag.antipatterns import format_antipatterns
            antipatterns = format_antipatterns(question, examples, max_count=2)
            if antipatterns:
                lines.append(antipatterns)

    if not examples:
        return "\n".join(lines) if lines else ""

    lines.extend([
        "<similar_query_examples>",
        "아래는 유사한 질문에 대한 SQL 쿼리 데이터셋입니다. 참고하여 답변하세요.",
        ""
    ])

    for i, ex in enumerate(examples, 1):
        score_info = f"유사도: {ex['score']:.1%}"
        if ex.get('rerank_score'):
            score_info += f", 리랭크: {ex['rerank_score']:.3f}"
        lines.append(f"[예제 {i}] ({score_info})")
        lines.append(f"질문: {ex['question']}")
        lines.append(f"SQL:")
        lines.append("```sql")
        lines.append(ex['query'])
        lines.append("```")
        if ex.get('category'):
            lines.append(f"카테고리: {ex['category']}")
        lines.append("")

    lines.append("</similar_query_examples>")
    lines.append("")

    return "\n".join(lines)
