#!/usr/bin/env python3
"""
실제 개선 효과 측정: End-to-End 테스트

이전 시스템 vs 현재 시스템 비교
"""

import sys
import yaml
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from rag.reranker import search_hybrid_with_rerank
from rag.formatter import format_examples_for_prompt


def load_golden_set():
    """Golden set 로드"""
    golden_path = Path(__file__).parent / "golden_set.yaml"
    with open(golden_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def test_old_system(question: str) -> dict:
    """
    이전 시스템 (Week 0) 시뮬레이션
    - 모든 가이드라인 표시 (47줄)
    - 고정 5개 예제
    - Anti-pattern 없음
    - 컨텍스트 없음
    """
    # RAG 검색 (기본 설정)
    examples = search_hybrid_with_rerank(
        question,
        top_k=5,  # 고정 5개
        dynamic_top_k=False,
        auto_category=False
    )

    # 이전 방식 프롬프트 (백업 파일에서 복원한 형식)
    prompt = format_examples_for_prompt(
        examples[:5],
        include_guidelines=True,
        question="",  # 컨텍스트 없음
        include_antipatterns=False  # Anti-pattern 없음
    )

    return {
        "examples_count": len(examples[:5]),
        "prompt_lines": len(prompt.split('\n')),
        "prompt_chars": len(prompt),
        "has_antipatterns": False,
        "has_context_rules": False,
        "top_rag_score": examples[0]['score'] if examples else 0,
        "prompt": prompt
    }


def test_new_system(question: str) -> dict:
    """
    현재 시스템 (Week 2)
    - 계층적 가이드라인 (8-18줄)
    - 동적 예제 개수 (3-7개)
    - Anti-pattern 포함
    - 컨텍스트 있음
    """
    # RAG 검색 (동적 설정)
    examples = search_hybrid_with_rerank(
        question,
        top_k=None,  # 동적
        dynamic_top_k=True,
        auto_category=False
    )

    # 현재 방식 프롬프트
    prompt = format_examples_for_prompt(
        examples,
        include_guidelines=True,
        question=question,  # 컨텍스트 있음
        include_antipatterns=True  # Anti-pattern 포함
    )

    has_antipatterns = "<anti_patterns>" in prompt
    has_context_rules = "<context_specific_rules>" in prompt

    return {
        "examples_count": len(examples),
        "prompt_lines": len(prompt.split('\n')),
        "prompt_chars": len(prompt),
        "has_antipatterns": has_antipatterns,
        "has_context_rules": has_context_rules,
        "top_rag_score": examples[0]['score'] if examples else 0,
        "prompt": prompt
    }


def analyze_prompt_quality(old_prompt: str, new_prompt: str, question: str) -> dict:
    """프롬프트 품질 분석"""

    # 관련성 분석 (질문 키워드가 프롬프트에 얼마나 반영되는지)
    question_keywords = set(question.lower().split())

    old_prompt_lower = old_prompt.lower()
    new_prompt_lower = new_prompt.lower()

    old_keyword_matches = sum(1 for kw in question_keywords if kw in old_prompt_lower)
    new_keyword_matches = sum(1 for kw in question_keywords if kw in new_prompt_lower)

    # 중복 비율 (같은 내용이 반복되는지)
    old_lines = old_prompt.split('\n')
    new_lines = new_prompt.split('\n')

    old_unique_ratio = len(set(old_lines)) / len(old_lines) if old_lines else 0
    new_unique_ratio = len(set(new_lines)) / len(new_lines) if new_lines else 0

    return {
        "old_keyword_coverage": old_keyword_matches / len(question_keywords) if question_keywords else 0,
        "new_keyword_coverage": new_keyword_matches / len(question_keywords) if question_keywords else 0,
        "old_unique_ratio": old_unique_ratio,
        "new_unique_ratio": new_unique_ratio
    }


def main():
    print("\n" + "=" * 80)
    print("실제 개선 효과 측정: End-to-End 테스트")
    print("=" * 80)

    # Golden set 로드
    golden_set = load_golden_set()

    # 샘플 테스트 (대표적인 10개)
    test_cases = [
        golden_set[0],   # easy: 오늘 총 매출
        golden_set[6],   # medium: 주문번호 상세
        golden_set[11],  # hard: 복잡한 조회
        golden_set[20],  # 새로운 유형
        golden_set[50],  # 복잡한 조인
        golden_set[70],  # 애매한 표현
    ]

    results = {
        "old_system": [],
        "new_system": [],
        "comparisons": []
    }

    print("\n테스트 진행 중...")

    for i, case in enumerate(test_cases, 1):
        question = case['question']
        difficulty = case.get('difficulty', 'unknown')
        failure_type = case.get('failure_type', 'unknown')

        print(f"\n[{i}/{len(test_cases)}] {question[:50]}...")

        # 이전 시스템 테스트
        old_result = test_old_system(question)

        # 현재 시스템 테스트
        new_result = test_new_system(question)

        # 품질 분석
        quality = analyze_prompt_quality(
            old_result['prompt'],
            new_result['prompt'],
            question
        )

        # 비교 결과
        comparison = {
            "question": question,
            "difficulty": difficulty,
            "failure_type": failure_type,
            "old_lines": old_result['prompt_lines'],
            "new_lines": new_result['prompt_lines'],
            "lines_change_pct": ((new_result['prompt_lines'] - old_result['prompt_lines']) / old_result['prompt_lines'] * 100),
            "old_examples": old_result['examples_count'],
            "new_examples": new_result['examples_count'],
            "has_antipatterns": new_result['has_antipatterns'],
            "has_context_rules": new_result['has_context_rules'],
            "old_rag_score": old_result['top_rag_score'],
            "new_rag_score": new_result['top_rag_score'],
            "keyword_coverage_improvement": quality['new_keyword_coverage'] - quality['old_keyword_coverage'],
            "unique_ratio_improvement": quality['new_unique_ratio'] - quality['old_unique_ratio']
        }

        results["old_system"].append(old_result)
        results["new_system"].append(new_result)
        results["comparisons"].append(comparison)

    # 결과 분석
    print("\n" + "=" * 80)
    print("테스트 결과 분석")
    print("=" * 80)

    avg_old_lines = sum(r['prompt_lines'] for r in results['old_system']) / len(results['old_system'])
    avg_new_lines = sum(r['prompt_lines'] for r in results['new_system']) / len(results['new_system'])

    avg_old_examples = sum(r['examples_count'] for r in results['old_system']) / len(results['old_system'])
    avg_new_examples = sum(r['examples_count'] for r in results['new_system']) / len(results['new_system'])

    antipattern_count = sum(1 for c in results['comparisons'] if c['has_antipatterns'])
    context_rules_count = sum(1 for c in results['comparisons'] if c['has_context_rules'])

    avg_keyword_improvement = sum(c['keyword_coverage_improvement'] for c in results['comparisons']) / len(results['comparisons'])

    print(f"\n### 프롬프트 크기")
    print(f"이전 평균: {avg_old_lines:.1f}줄")
    print(f"현재 평균: {avg_new_lines:.1f}줄")
    change_pct = ((avg_new_lines - avg_old_lines) / avg_old_lines * 100)
    print(f"변화: {change_pct:+.1f}%")

    if change_pct > 0:
        print(f"  ⚠️  프롬프트가 {abs(change_pct):.1f}% 증가했습니다 (예상과 반대)")
    else:
        print(f"  ✅ 프롬프트가 {abs(change_pct):.1f}% 감소했습니다")

    print(f"\n### 예제 개수")
    print(f"이전 평균: {avg_old_examples:.1f}개 (고정)")
    print(f"현재 평균: {avg_new_examples:.1f}개 (동적)")

    print(f"\n### 새로운 기능 활용")
    print(f"Anti-pattern 표시: {antipattern_count}/{len(test_cases)}건")
    print(f"Context-specific rules: {context_rules_count}/{len(test_cases)}건")

    print(f"\n### 품질 지표")
    print(f"키워드 커버리지 개선: {avg_keyword_improvement:+.2%}")

    # 상세 결과
    print("\n" + "=" * 80)
    print("상세 비교 (케이스별)")
    print("=" * 80)

    for i, comp in enumerate(results['comparisons'], 1):
        print(f"\n[{i}] {comp['question'][:60]}")
        print(f"  난이도: {comp['difficulty']}, 유형: {comp['failure_type']}")
        print(f"  프롬프트: {comp['old_lines']}줄 → {comp['new_lines']}줄 ({comp['lines_change_pct']:+.1f}%)")
        print(f"  예제: {comp['old_examples']}개 → {comp['new_examples']}개")
        print(f"  Anti-pattern: {'✅' if comp['has_antipatterns'] else '❌'}")
        print(f"  Context rules: {'✅' if comp['has_context_rules'] else '❌'}")
        print(f"  키워드 커버리지: {comp['keyword_coverage_improvement']:+.2%}")

    # 최종 결론
    print("\n" + "=" * 80)
    print("최종 결론")
    print("=" * 80)

    if change_pct > 10:
        print("\n❌ 프롬프트 크기가 증가했습니다")
        print(f"   이유: Anti-pattern 추가 + 복잡한 쿼리에 더 많은 예제")
        print(f"   토큰 '절약' 주장은 틀렸습니다.")
    elif change_pct < -10:
        print("\n✅ 프롬프트 크기가 감소했습니다")
        print(f"   {abs(change_pct):.1f}% 토큰 절약 달성")
    else:
        print("\n⚖️  프롬프트 크기는 비슷합니다")

    if antipattern_count > 0:
        print(f"\n✅ Anti-pattern이 {antipattern_count}건에서 활용됨")
        print(f"   → LLM이 실수를 덜 할 가능성 증가 (측정 필요)")

    if context_rules_count > 0:
        print(f"\n✅ Context-specific rules가 {context_rules_count}건에서 활용됨")
        print(f"   → 관련 없는 규칙 제거로 집중도 향상")

    if avg_keyword_improvement > 0.1:
        print(f"\n✅ 키워드 커버리지가 {avg_keyword_improvement:.1%} 향상")
        print(f"   → 프롬프트가 질문과 더 관련성 높음")

    print("\n⚠️  주의: LLM 실제 생성 품질은 아직 측정 안 함!")
    print("   → Claude API를 호출해서 SQL 생성 후 실행 결과를 비교해야 확실함")

    print("\n" + "=" * 80)


if __name__ == "__main__":
    main()
