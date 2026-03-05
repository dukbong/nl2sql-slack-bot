#!/usr/bin/env python3
"""
데이터셋 추가 CLI

사용법:
    python -m rag.add_example "오늘 매출 얼마야?" "SELECT SUM(total_amount) FROM orders WHERE DATE(created_at) = CURDATE() AND status='paid'"
    python -m rag.add_example "오늘 매출" "SELECT ..." --category 매출 --tables orders
"""

import argparse
import sys


def main():
    parser = argparse.ArgumentParser(
        description="RAG 벡터 DB에 질문-쿼리 데이터셋 추가",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
예시:
  python -m rag.add_example "오늘 매출 얼마야?" "SELECT SUM(total_amount) FROM orders WHERE status='paid'"
  python -m rag.add_example "상품 조회" "SELECT * FROM products" --category 상품 --tables products
        """
    )
    parser.add_argument("question", help="자연어 질문")
    parser.add_argument("query", help="SQL 쿼리")
    parser.add_argument("--category", "-c", default="", help="카테고리 (선택)")
    parser.add_argument("--tables", "-t", nargs="*", default=[], help="관련 테이블 목록 (선택)")
    parser.add_argument("--id", default=None, help="데이터셋 ID (선택, 자동 생성)")

    args = parser.parse_args()

    # 지연 임포트 (임베딩 모델 로딩 시간 절약)
    from rag.vector_store import add_example, get_collection_stats

    print(f"데이터셋 추가 중...")
    print(f"  질문: {args.question}")
    print(f"  쿼리: {args.query[:100]}{'...' if len(args.query) > 100 else ''}")

    example_id = add_example(
        question=args.question,
        query=args.query,
        category=args.category,
        tables=args.tables,
        example_id=args.id
    )

    print(f"\n✓ 데이터셋 추가 완료: {example_id}")

    stats = get_collection_stats()
    print(f"  총 데이터셋 수: {stats['total_examples']}개")


if __name__ == "__main__":
    main()
