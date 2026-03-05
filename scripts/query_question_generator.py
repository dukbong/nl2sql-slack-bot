#!/usr/bin/env python3
"""
SQL 쿼리 → 자연어 질문 생성기

Claude CLI를 사용하여 SQL 쿼리에서 2-3개의 다양한 자연어 질문을 생성합니다.
비즈니스 컨텍스트(TERM_MAPPING.md, SCHEMA.md)를 프롬프트에 주입합니다.

사용법:
    python scripts/query_question_generator.py "SELECT COUNT(*) FROM orders WHERE status='paid'"
    python scripts/query_question_generator.py --file queries.json
"""

import argparse
import json
import logging
import os
import re
import subprocess
import sys
import time
from typing import List, Optional

# 프로젝트 루트를 path에 추가
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from config.constants import LLM_QUESTIONS_PER_QUERY, LLM_RATE_LIMIT_DELAY
from utils.text_utils import clean_escape_sequences

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(name)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('question_generator')

# 비즈니스 컨텍스트 파일 경로
TERM_MAPPING_PATH = os.path.join(
    PROJECT_ROOT, ".claude/skills/mariadb-cli/TERM_MAPPING.md"
)
SCHEMA_PATH = os.path.join(
    PROJECT_ROOT, ".claude/skills/mariadb-cli/SCHEMA.md"
)


def load_business_context() -> str:
    """
    TERM_MAPPING.md + SCHEMA.md 요약 로드

    Returns:
        비즈니스 컨텍스트 문자열
    """
    context_parts = []

    # TERM_MAPPING.md 로드
    if os.path.exists(TERM_MAPPING_PATH):
        with open(TERM_MAPPING_PATH, 'r', encoding='utf-8') as f:
            term_mapping = f.read()
        # 핵심 매핑 테이블만 추출 (ID 관련, 이름/제목 관련, 상태/플래그 관련)
        context_parts.append("## 비즈니스 용어 매핑")
        context_parts.append(term_mapping[:2000])  # 너무 길면 truncate

    # 주요 테이블 설명 (SCHEMA.md 대신 직접 요약)
    context_parts.append("""
## 주요 테이블 설명
- orders: 주문 기본 정보 (order_id=주문ID, total_amount=총금액, status=주문상태)
- order_items: 주문 항목 정보 (item_id=항목ID, unit_price=단가, quantity=수량)
- products: 상품 기본 정보 (product_id=상품번호, name=상품명, price=가격)
- customers: 고객 정보 (customer_id=고객번호)
- payments: 결제 정보
- sellers: 판매자 정보 (seller_id=판매자번호)
- shipments: 배송 정보
""")

    return "\n\n".join(context_parts)


# 질문 생성 시스템 프롬프트
SYSTEM_PROMPT = """당신은 SQL 쿼리를 분석하여 사용자가 물어볼 법한 자연어 질문을 생성합니다.

규칙:
1. 한국어로 작성
2. 비즈니스 용어 사용 (orders→주문, products→상품, total_amount→매출/결제금액)
3. 하나의 SQL에 대해 2-3개의 다양한 표현 생성:
   - 격식체/반말 혼합 (예: "알려주세요" / "알려줘")
   - 다양한 어휘 (예: 매출/판매액/수익, 오늘/금일/당일)
4. 간결하게 (10-20자 내외)
5. 질문만 출력 (설명 없이)

출력 형식:
질문1: ...
질문2: ...
질문3: ..."""


def generate_questions(
    sql: str,
    context: str = None,
    num_questions: int = None
) -> List[str]:
    """
    Claude CLI로 SQL에서 자연어 질문 생성

    Args:
        sql: SQL 쿼리
        context: 비즈니스 컨텍스트 (없으면 자동 로드)
        num_questions: 생성할 질문 수 (기본: config 설정값)

    Returns:
        생성된 질문 리스트
    """
    if context is None:
        context = load_business_context()

    if num_questions is None:
        num_questions = LLM_QUESTIONS_PER_QUERY

    prompt = f"""{SYSTEM_PROMPT}

{context}

SQL:
{sql}

위 SQL 쿼리에 대해 {num_questions}개의 다양한 자연어 질문을 생성하세요."""

    try:
        result = subprocess.run(
            ['claude', '-p', prompt],
            capture_output=True,
            text=True,
            timeout=60
        )

        if result.returncode != 0:
            logger.error(f"Claude CLI 실패: {result.stderr}")
            return []

        return parse_questions(result.stdout)

    except subprocess.TimeoutExpired:
        logger.error("Claude CLI 타임아웃 (60초)")
        return []
    except FileNotFoundError:
        logger.error("Claude CLI를 찾을 수 없습니다. 설치를 확인하세요.")
        return []
    except Exception as e:
        logger.error(f"질문 생성 실패: {e}")
        return []


def parse_questions(output: str) -> List[str]:
    """
    Claude 출력에서 질문 추출

    Args:
        output: Claude CLI 출력

    Returns:
        질문 리스트
    """
    questions = []

    # "질문N:" 패턴 매칭
    pattern = r'질문\d+[:\s]+(.+?)(?=질문\d+|$)'
    matches = re.findall(pattern, output, re.DOTALL)

    for match in matches:
        question = match.strip()

        # 리터럴 이스케이프 시퀀스 제거 (PRIMARY DEFENSE)
        original = question
        question = clean_escape_sequences(question)

        # Log warning if escape sequences were found
        if original != question:
            logger.warning(f"Literal escape sequences detected and cleaned: {original[:50]}...")

        if question:
            questions.append(question)

    # 패턴 매칭 실패 시 줄 단위로 시도
    if not questions:
        lines = output.strip().split('\n')
        for line in lines:
            line = line.strip()
            # 숫자로 시작하거나 '-'로 시작하는 라인 처리
            if re.match(r'^[\d\-\*]', line):
                # 번호/기호 제거
                question = re.sub(r'^[\d\.\-\*\s]+', '', line).strip()

                # 리터럴 이스케이프 시퀀스 제거
                question = clean_escape_sequences(question)

                if question and len(question) >= 5:
                    questions.append(question)

    logger.info(f"파싱된 질문 수: {len(questions)}")
    return questions


def generate_questions_batch(
    sql_list: List[str],
    context: str = None,
    rate_limit_delay: float = None
) -> List[dict]:
    """
    여러 SQL에 대해 배치로 질문 생성

    Args:
        sql_list: SQL 쿼리 리스트
        context: 비즈니스 컨텍스트
        rate_limit_delay: 요청 간 지연(초)

    Returns:
        [{"sql": ..., "questions": [...]}, ...]
    """
    if context is None:
        context = load_business_context()

    if rate_limit_delay is None:
        rate_limit_delay = LLM_RATE_LIMIT_DELAY

    results = []

    for i, sql in enumerate(sql_list):
        logger.info(f"질문 생성 중 ({i+1}/{len(sql_list)}): {sql[:50]}...")

        questions = generate_questions(sql, context)
        results.append({
            "sql": sql,
            "questions": questions
        })

        # Rate limiting
        if i < len(sql_list) - 1:
            time.sleep(rate_limit_delay)

    return results


def main():
    parser = argparse.ArgumentParser(description="SQL → 자연어 질문 생성기")
    parser.add_argument(
        "sql",
        nargs='?',
        help="SQL 쿼리 (직접 입력)"
    )
    parser.add_argument(
        "--file",
        type=str,
        help="SQL 쿼리가 담긴 JSON 파일 (리스트 형식)"
    )
    parser.add_argument(
        "--num-questions",
        type=int,
        default=LLM_QUESTIONS_PER_QUERY,
        help=f"생성할 질문 수 (기본값: {LLM_QUESTIONS_PER_QUERY})"
    )
    parser.add_argument(
        "--output",
        type=str,
        help="결과를 저장할 JSON 파일"
    )

    args = parser.parse_args()

    # 컨텍스트 로드
    context = load_business_context()

    if args.file:
        # 파일에서 SQL 리스트 로드
        with open(args.file, 'r', encoding='utf-8') as f:
            data = json.load(f)

        if isinstance(data, list):
            sql_list = [item if isinstance(item, str) else item.get('sql', '') for item in data]
        else:
            sql_list = [data.get('sql', '')]

        results = generate_questions_batch(sql_list, context)

        if args.output:
            with open(args.output, 'w', encoding='utf-8') as f:
                json.dump(results, f, ensure_ascii=False, indent=2)
            logger.info(f"결과 저장: {args.output}")
        else:
            print(json.dumps(results, ensure_ascii=False, indent=2))

    elif args.sql:
        # 단일 SQL 처리
        questions = generate_questions(args.sql, context, args.num_questions)

        if args.output:
            with open(args.output, 'w', encoding='utf-8') as f:
                json.dump({"sql": args.sql, "questions": questions}, f, ensure_ascii=False, indent=2)
        else:
            print("\n생성된 질문:")
            for i, q in enumerate(questions, 1):
                print(f"  {i}. {q}")

    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
