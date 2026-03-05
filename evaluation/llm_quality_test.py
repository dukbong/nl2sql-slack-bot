#!/usr/bin/env python3
"""
LLM 생성 품질 실제 테스트

이전 시스템 vs 현재 시스템으로 실제 SQL 생성 후 비교
"""

import sys
import yaml
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from rag.reranker import search_hybrid_with_rerank
from rag.formatter import format_examples_for_prompt


def create_test_prompts():
    """테스트용 프롬프트 생성"""

    # 테스트 질문 (다양한 난이도)
    test_cases = [
        {
            "id": "easy_1",
            "question": "오늘 총 매출 얼마야?",
            "expected_tables": ["orders"],
            "expected_conditions": ["status = 'paid'", "refund_status != 'refunded'", "CURDATE()"]
        },
        {
            "id": "medium_1",
            "question": "주문 ID가 12345인 주문의 상품명 알려줘",
            "expected_tables": ["order_items", "products"],
            "expected_conditions": ["order_id = 12345"]
        },
        {
            "id": "hard_1",
            "question": "결제번호 PAY12345로 주문 찾기",
            "expected_tables": ["payments", "orders"],
            "expected_conditions": ["payment_id", "DISTINCT"]
        },
        {
            "id": "antipattern_1",
            "question": "상품별 마진율 높은 순으로 TOP 10",
            "expected_tables": ["order_items"],
            "expected_conditions": ["IFNULL", "NULLIF", "ORDER BY", "LIMIT 10"]
        }
    ]

    results = []

    for case in test_cases:
        question = case["question"]

        # OLD 시스템 프롬프트
        old_examples = search_hybrid_with_rerank(
            question,
            top_k=5,
            dynamic_top_k=False,
            auto_category=False
        )

        old_prompt = format_examples_for_prompt(
            old_examples[:5],
            include_guidelines=True,
            question="",
            include_antipatterns=False
        )

        # NEW 시스템 프롬프트
        new_examples = search_hybrid_with_rerank(
            question,
            top_k=None,
            dynamic_top_k=True,
            auto_category=False
        )

        new_prompt = format_examples_for_prompt(
            new_examples,
            include_guidelines=True,
            question=question,
            include_antipatterns=True
        )

        results.append({
            "case": case,
            "old_prompt": old_prompt,
            "new_prompt": new_prompt,
            "old_prompt_lines": len(old_prompt.split('\n')),
            "new_prompt_lines": len(new_prompt.split('\n'))
        })

    return results


def save_prompts_for_testing(results):
    """테스트용 프롬프트를 파일로 저장"""

    output_dir = Path(__file__).parent / "llm_test_prompts"
    output_dir.mkdir(exist_ok=True)

    for result in results:
        case_id = result["case"]["id"]
        question = result["case"]["question"]

        # OLD 프롬프트 저장
        old_file = output_dir / f"{case_id}_OLD.txt"
        with open(old_file, 'w', encoding='utf-8') as f:
            f.write(f"# Question: {question}\n")
            f.write(f"# System: OLD (Week 0)\n")
            f.write(f"# Prompt lines: {result['old_prompt_lines']}\n\n")
            f.write(result["old_prompt"])
            f.write(f"\n\n{'='*80}\n")
            f.write("# 위 정보를 바탕으로 SQL 쿼리를 생성하세요.\n")
            f.write(f"# Expected tables: {result['case']['expected_tables']}\n")
            f.write(f"# Expected conditions: {result['case']['expected_conditions']}\n")

        # NEW 프롬프트 저장
        new_file = output_dir / f"{case_id}_NEW.txt"
        with open(new_file, 'w', encoding='utf-8') as f:
            f.write(f"# Question: {question}\n")
            f.write(f"# System: NEW (Week 2)\n")
            f.write(f"# Prompt lines: {result['new_prompt_lines']}\n\n")
            f.write(result["new_prompt"])
            f.write(f"\n\n{'='*80}\n")
            f.write("# 위 정보를 바탕으로 SQL 쿼리를 생성하세요.\n")
            f.write(f"# Expected tables: {result['case']['expected_tables']}\n")
            f.write(f"# Expected conditions: {result['case']['expected_conditions']}\n")

    return output_dir


def main():
    print("\n" + "=" * 80)
    print("LLM 생성 품질 실제 테스트 - 프롬프트 준비")
    print("=" * 80)

    print("\n프롬프트 생성 중...")
    results = create_test_prompts()

    print(f"\n총 {len(results)}개 테스트 케이스 준비 완료:")
    for result in results:
        case = result["case"]
        print(f"\n  [{case['id']}] {case['question']}")
        print(f"    OLD: {result['old_prompt_lines']}줄")
        print(f"    NEW: {result['new_prompt_lines']}줄")
        print(f"    차이: {result['new_prompt_lines'] - result['old_prompt_lines']:+d}줄")

    print("\n프롬프트 파일 저장 중...")
    output_dir = save_prompts_for_testing(results)

    print(f"\n✅ 저장 완료: {output_dir}")
    print(f"   총 {len(results) * 2}개 파일 생성")

    print("\n" + "=" * 80)
    print("다음 단계: Claude에게 SQL 생성 요청")
    print("=" * 80)
    print("""
방법 1: 수동 테스트 (추천)
  1. llm_test_prompts/ 폴더의 파일 확인
  2. OLD 프롬프트로 SQL 생성
  3. NEW 프롬프트로 SQL 생성
  4. 결과 비교

방법 2: 자동 테스트 (Claude API 필요)
  - Claude API를 호출하여 자동 비교
  - 현재 세션에서는 수동 비교 필요
    """)

    print("\n첫 번째 테스트 케이스:")
    print(f"  Question: {results[0]['case']['question']}")
    print(f"  OLD 프롬프트: {output_dir / (results[0]['case']['id'] + '_OLD.txt')}")
    print(f"  NEW 프롬프트: {output_dir / (results[0]['case']['id'] + '_NEW.txt')}")

    print("\n" + "=" * 80)


if __name__ == "__main__":
    main()
