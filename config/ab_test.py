"""
A/B Test Configuration

Week A (베이스라인): Week 1만 적용
- BM25 Korean tokenizer
- Golden set 확장
- Question 정제
- Feedback 분류

Week B (최적화): Week 1+2 모두 적용
- Week 1의 모든 개선사항
- Anti-pattern library
- 계층적 가이드라인
- 동적 예제 개수 (3-7)

Usage:
    # 환경 변수 설정
    export AB_TEST_ENABLED=true
    export AB_TEST_VERSION=A  # 또는 B

    # 코드에서 사용
    from config.ab_test import ABTestConfig

    if ABTestConfig.is_week2_enabled():
        # Week 2 최적화 적용
        pass
    else:
        # Week 1만 적용
        pass
"""

import os
from typing import Dict


class ABTestConfig:
    """A/B 테스트 설정 관리"""

    # A/B 테스트 활성화 여부
    AB_TEST_ENABLED = os.getenv("AB_TEST_ENABLED", "false").lower() == "true"

    # 현재 버전 (A 또는 B)
    CURRENT_VERSION = os.getenv("AB_TEST_VERSION", "B")  # 기본값: B (Week 2)

    @classmethod
    def is_week2_enabled(cls) -> bool:
        """
        Week 2 최적화 활성화 여부 반환

        Returns:
            bool: True면 Week 2 적용, False면 Week 1만 적용
        """
        if not cls.AB_TEST_ENABLED:
            # A/B 테스트 비활성화 시 기본적으로 Week 2 적용
            return True

        return cls.CURRENT_VERSION == "B"

    @classmethod
    def get_config(cls) -> Dict[str, any]:
        """
        현재 A/B 테스트 설정 반환

        Returns:
            dict: 현재 설정 정보
                - version: 현재 버전 (A 또는 B)
                - antipatterns_enabled: Anti-pattern 활성화 여부
                - dynamic_topk_enabled: 동적 top-k 활성화 여부
                - context_rules_enabled: Context-specific rules 활성화 여부
                - description: 버전 설명
        """
        is_week2 = cls.is_week2_enabled()

        return {
            "version": cls.CURRENT_VERSION if cls.AB_TEST_ENABLED else "B (default)",
            "antipatterns_enabled": is_week2,
            "dynamic_topk_enabled": is_week2,
            "context_rules_enabled": is_week2,
            "description": "Week 1+2 (최적화)" if is_week2 else "Week 1 (베이스라인)",
            "ab_test_enabled": cls.AB_TEST_ENABLED,
        }

    @classmethod
    def get_version_name(cls) -> str:
        """
        현재 버전의 간단한 이름 반환

        Returns:
            str: "Week A (베이스라인)" 또는 "Week B (최적화)"
        """
        if not cls.AB_TEST_ENABLED:
            return "Week B (최적화, 기본값)"

        return f"Week {cls.CURRENT_VERSION} ({'베이스라인' if cls.CURRENT_VERSION == 'A' else '최적화'})"


# 설정 확인용 헬퍼 함수
def print_config():
    """현재 A/B 테스트 설정 출력 (디버깅용)"""
    config = ABTestConfig.get_config()

    print("=" * 60)
    print("A/B Test Configuration")
    print("=" * 60)
    print(f"버전:           {config['version']}")
    print(f"설명:           {config['description']}")
    print(f"A/B 테스트:     {'활성화' if config['ab_test_enabled'] else '비활성화'}")
    print(f"")
    print(f"Week 2 기능:")
    print(f"  - Anti-patterns:        {'✅' if config['antipatterns_enabled'] else '❌'}")
    print(f"  - Dynamic top-k:        {'✅' if config['dynamic_topk_enabled'] else '❌'}")
    print(f"  - Context-specific rules: {'✅' if config['context_rules_enabled'] else '❌'}")
    print("=" * 60)


if __name__ == "__main__":
    # 직접 실행 시 설정 출력
    print_config()
