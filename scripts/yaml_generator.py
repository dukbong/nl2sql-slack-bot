#!/usr/bin/env python3
"""
YAML 생성기

수집된 피드백을 queries.yaml에 추가합니다.
- Enriched YAML 형식 생성
- 날짜 헤더 자동 추가
- 백업 자동 생성

사용법:
    python -m scripts.yaml_generator feedback.json
    python -m scripts.yaml_generator feedback.json --dry-run
    python -m scripts.yaml_generator feedback.json --no-backup
"""

import argparse
import hashlib
import json
import logging
import os
import re
import shutil
import sys
from datetime import datetime
from typing import List, Dict, Any, Optional, Set, Tuple

# 프로젝트 루트를 path에 추가
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import yaml

from config.constants import FEEDBACK_BACKUP_ENABLED
from utils.text_utils import clean_escape_sequences


def _stable_hash(text: str) -> str:
    """세션 간 일관된 해시값 생성"""
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


# Custom YAML Dumper for consistent formatting
class LiteralBlockDumper(yaml.SafeDumper):
    """멀티라인 문자열을 | (literal block scalar)로 출력"""
    pass


def _str_representer(dumper, data):
    """멀티라인 문자열은 literal block scalar로, 그 외는 기본 처리"""
    if '\n' in data:
        # trailing newline 추가하여 | 스타일로 출력 (|-가 아닌 |)
        if not data.endswith('\n'):
            data = data + '\n'
        return dumper.represent_scalar('tag:yaml.org,2002:str', data, style='|')
    return dumper.represent_scalar('tag:yaml.org,2002:str', data)


def _list_representer(dumper, data):
    """짧은 리스트는 flow style [a, b]로 출력"""
    if len(data) <= 5 and all(isinstance(item, str) and len(item) < 30 for item in data):
        return dumper.represent_sequence('tag:yaml.org,2002:seq', data, flow_style=True)
    return dumper.represent_sequence('tag:yaml.org,2002:seq', data, flow_style=False)


LiteralBlockDumper.add_representer(str, _str_representer)
LiteralBlockDumper.add_representer(list, _list_representer)

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(name)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('yaml_generator')


class YAMLGenerator:
    """피드백을 queries.yaml 형식으로 변환 및 추가"""

    def __init__(self, queries_path: Optional[str] = None):
        """
        Args:
            queries_path: queries.yaml 경로 (없으면 기본 경로 사용)
        """
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.queries_path = queries_path or os.path.join(
            project_root, ".claude/skills/mariadb-cli/queries.yaml"
        )
        self.backup_dir = os.path.join(project_root, ".claude/skills/mariadb-cli/backups")

    def _extract_tables_from_sql(self, sql: str) -> List[str]:
        """SQL에서 테이블명 추출"""
        tables = set()

        # FROM 절
        from_pattern = r'\bFROM\s+([a-zA-Z_][a-zA-Z0-9_]*)'
        tables.update(re.findall(from_pattern, sql, re.IGNORECASE))

        # JOIN 절
        join_pattern = r'\bJOIN\s+([a-zA-Z_][a-zA-Z0-9_]*)'
        tables.update(re.findall(join_pattern, sql, re.IGNORECASE))

        # 예약어 제외
        reserved = {'SELECT', 'FROM', 'WHERE', 'AND', 'OR', 'ON', 'AS', 'IN', 'NOT', 'NULL'}
        tables = {t for t in tables if t.upper() not in reserved}

        return sorted(tables)

    def _extract_columns_from_sql(self, sql: str) -> List[str]:
        """SQL에서 주요 컬럼명 추출 (SELECT, WHERE 절)"""
        columns = set()

        # SELECT 절 (별칭 제외)
        select_match = re.search(r'SELECT\s+(.+?)\s+FROM', sql, re.IGNORECASE | re.DOTALL)
        if select_match:
            select_part = select_match.group(1)
            # 컬럼명 추출 (table.column 또는 column)
            col_pattern = r'(?:[a-zA-Z_][a-zA-Z0-9_]*\.)?([a-zA-Z_][a-zA-Z0-9_]*)'
            for match in re.findall(col_pattern, select_part):
                if match.upper() not in ('AS', 'DISTINCT', 'COUNT', 'SUM', 'AVG', 'MAX', 'MIN', 'IFNULL', 'CASE', 'WHEN', 'THEN', 'ELSE', 'END'):
                    columns.add(match)

        # WHERE 절
        where_match = re.search(r'WHERE\s+(.+?)(?:GROUP|ORDER|LIMIT|$)', sql, re.IGNORECASE | re.DOTALL)
        if where_match:
            where_part = where_match.group(1)
            col_pattern = r'(?:[a-zA-Z_][a-zA-Z0-9_]*\.)?([a-zA-Z_][a-zA-Z0-9_]*)\s*[=<>!]'
            for match in re.findall(col_pattern, where_part):
                columns.add(match)

        return sorted(columns)[:10]  # 상위 10개만

    def _remove_korean_postpositions(self, word: str) -> str:
        """한국어 조사 및 접미사 제거"""
        # 2글자 조사/접미사 먼저 체크 (순서 중요)
        postpositions_2 = ['에서', '으로', '에게', '한테', '처럼', '만큼', '부터', '까지', '에는', '에도']
        for pp in postpositions_2:
            if word.endswith(pp) and len(word) > len(pp):
                return word[:-len(pp)]

        # 1글자 조사/접미사 (별, 당 등 포함)
        postpositions_1 = ['은', '는', '이', '가', '을', '를', '의', '에', '로', '와', '과', '도', '별', '당']
        for pp in postpositions_1:
            if word.endswith(pp) and len(word) > len(pp):
                return word[:-len(pp)]

        return word

    def _generate_keywords(self, question: str, sql: str) -> List[str]:
        """질문과 SQL에서 키워드 생성"""
        keywords = set()

        # 한글 단어 추출 (2글자 이상)
        korean_words = re.findall(r'[가-힣]{2,}', question)

        for word in korean_words:
            # 조사 제거
            clean_word = self._remove_korean_postpositions(word)
            # 2글자 이상만 추가
            if len(clean_word) >= 2:
                keywords.add(clean_word)

        # 영어 단어 (3글자 이상, 테이블명 및 구성요소 제외)
        tables = set(self._extract_tables_from_sql(sql))
        # 테이블명의 구성요소도 제외 (order_items -> order, items)
        table_parts = set()
        for table in tables:
            table_parts.update(part.lower() for part in table.split('_') if len(part) >= 3)

        english_words = re.findall(r'[a-zA-Z]{3,}', question)
        for w in english_words:
            w_lower = w.lower()
            # 테이블명이나 테이블명 구성요소가 아닌 경우만 추가
            if w_lower not in tables and w not in tables and w_lower not in table_parts:
                keywords.add(w_lower)

        # 불용어 제거
        stopwords = {
            # 동사/어미
            '있는', '없는', '하는', '되는', '했는', '됐는', '인지', '인가',
            # 요청 표현
            '알려줘', '보여줘', '찾아줘', '뭐야', '줘요', '주세요', '해줘',
            # 수량 표현
            '몇개', '몇개나', '얼마나', '얼마', '몇명', '몇건',
            # 접속사/조사 (단독으로 남은 경우)
            '이면서', '그리고', '또는', '혹은', '에서', '으로', '부터', '까지',
            # 기타 불용어
            '이거인', '테이블', '데이터', '조회', '목록',
        }
        keywords -= stopwords

        # 어미가 붙은 단어 제거 (을까, 는지, 나요 등으로 끝나는 경우)
        ending_patterns = ['을까', '는지', '나요', '해서', '하지', '했는', '됐는']
        keywords = {k for k in keywords if not any(k.endswith(ep) for ep in ending_patterns)}

        return sorted(keywords)[:8]  # 최대 8개

    def _guess_category(self, question: str, sql: str) -> str:
        """질문/SQL 기반 카테고리 추정"""
        question_lower = question.lower()
        sql_lower = sql.lower()

        # 카테고리 키워드 매핑
        category_keywords = {
            "매출": ["매출", "결제", "주문", "price", "pay", "orders"],
            "상품": ["상품", "옵션", "카테고리", "products", "product_options", "product"],
            "회원": ["회원", "고객", "사용자", "users", "user", "customer"],
            "배송": ["배송", "shipping", "delivery", "shipment"],
            "매핑": ["매핑", "변환", "조회", "order id", "결제번호"],
            "통계": ["통계", "분석", "집계", "count", "sum", "avg", "group by"],
            "카테고리": ["카테고리", "분류", "category"],
        }

        for category, keywords in category_keywords.items():
            for keyword in keywords:
                if keyword in question_lower or keyword in sql_lower:
                    return category

        return "기타"

    def _format_yaml_entry(self, entry: Dict[str, Any]) -> str:
        """
        엔트리를 YAML 문자열로 직접 포맷팅

        PyYAML의 dumper가 특수문자(!=, <>, 등)를 포함한 문자열을
        quoted string으로 변환하는 문제를 피하기 위해 수동 포맷팅 사용
        """
        lines = []

        # question (literal block)
        lines.append("- question: |")
        for line in entry["question"].split('\n'):
            lines.append(f"    {line}")

        # category
        lines.append(f"  category: {entry['category']}")

        # tables (flow style list)
        tables_str = ', '.join(entry['tables'])
        lines.append(f"  tables: [{tables_str}]")

        # query (literal block) - 항상 | 스타일 사용
        lines.append("  query: |")
        for line in entry["query"].rstrip().split('\n'):
            lines.append(f"    {line}")

        return '\n'.join(lines)

    def feedback_to_yaml_entry(self, feedback: Dict[str, Any]) -> Dict[str, Any]:
        """
        피드백을 YAML 엔트리로 변환

        Args:
            feedback: 수집된 피드백 딕셔너리

        Returns:
            queries.yaml 형식의 딕셔너리
        """
        question = feedback["user_question"]
        sql = feedback["sql_query"]

        # DEFENSIVE CHECK: Clean any literal escape sequences that got through
        original_question = question
        question = clean_escape_sequences(question)
        if original_question != question:
            logger.warning(f"Escape sequences found in feedback question (defensive clean): {original_question[:50]}...")

        # 메타데이터 추출
        tables = self._extract_tables_from_sql(sql)
        columns = self._extract_columns_from_sql(sql)
        keywords = self._generate_keywords(question, sql)
        category = self._guess_category(question, sql)

        # Enriched 형식 질문 생성
        enriched_question = question
        if tables:
            enriched_question += f"\n[테이블: {', '.join(tables)}]"
        if columns:
            enriched_question += f" [컬럼: {', '.join(columns)}]"
        if keywords:
            enriched_question += f"\n[키워드: {', '.join(keywords)}]"

        return {
            "question": enriched_question,
            "category": category,
            "tables": tables,
            "query": sql
        }

    def datadog_to_yaml_entries(
        self,
        sql: str,
        questions: List[str],
        source: str = "datadog"
    ) -> List[Dict[str, Any]]:
        """
        Datadog에서 수집한 쿼리를 여러 질문으로 YAML 엔트리 생성

        기존 feedback_to_yaml_entry()와 유사하지만 질문이 외부에서 제공됨.
        동일한 SQL에 대해 여러 질문을 생성하여 RAG 커버리지를 향상시킵니다.

        Args:
            sql: SQL 쿼리
            questions: 생성된 질문 리스트 (2-3개)
            source: 소스 표시 (기본: "datadog")

        Returns:
            YAML 엔트리 리스트
        """
        entries = []

        # SQL에서 메타데이터 추출 (한 번만)
        tables = self._extract_tables_from_sql(sql)
        columns = self._extract_columns_from_sql(sql)

        for question in questions:
            # DEFENSIVE CHECK: Clean any literal escape sequences
            original_question = question
            question = clean_escape_sequences(question)
            if original_question != question:
                logger.warning(f"Escape sequences found in Datadog question (defensive clean): {original_question[:50]}...")

            # 각 질문에 대해 키워드 생성 (질문별로 다를 수 있음)
            keywords = self._generate_keywords(question, sql)
            category = self._guess_category(question, sql)

            # Enriched 형식 생성 (기존 패턴)
            enriched = question
            if tables:
                enriched += f"\n[테이블: {', '.join(tables)}]"
            if columns:
                enriched += f" [컬럼: {', '.join(columns[:5])}]"
            if keywords:
                enriched += f"\n[키워드: {', '.join(keywords)}]"

            entries.append({
                "question": enriched,
                "category": category,
                "tables": tables,
                "query": sql
            })

        return entries

    def create_backup(self) -> Optional[str]:
        """queries.yaml 백업 생성"""
        if not os.path.exists(self.queries_path):
            logger.warning(f"백업 대상 파일 없음: {self.queries_path}")
            return None

        # 백업 디렉토리 생성
        os.makedirs(self.backup_dir, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = os.path.join(
            self.backup_dir,
            f"queries.yaml.backup.{timestamp}"
        )

        shutil.copy2(self.queries_path, backup_path)
        logger.info(f"백업 생성: {backup_path}")
        return backup_path

    def load_existing_queries(self) -> List[Dict[str, Any]]:
        """기존 queries.yaml 로드"""
        if not os.path.exists(self.queries_path):
            return []

        with open(self.queries_path, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f)

        return data if data else []

    def _get_existing_sql_hashes(self, queries: List[Dict]) -> Set[str]:
        """기존 쿼리의 SQL 해시 집합 생성 (중복 방지용)"""
        hashes = set()
        for q in queries:
            sql = q.get("query", "").strip().lower()
            # 공백/줄바꿈 정규화
            sql_normalized = re.sub(r'\s+', ' ', sql)
            hashes.add(_stable_hash(sql_normalized))
        return hashes

    def _validate_sql_before_add(self, sql: str) -> Tuple[bool, str]:
        """
        SQL 추가 전 검증

        Args:
            sql: 검증할 SQL 쿼리

        Returns:
            (유효 여부, 에러 메시지)
        """
        try:
            from config.sql_security import quick_security_check
            is_safe, error_msg = quick_security_check(sql)
            if not is_safe:
                return False, f"보안 검증 실패: {error_msg}"
        except ImportError:
            pass  # 보안 모듈 없으면 스킵

        try:
            from utils.sql_validator import SQLValidator
            validator = SQLValidator()
            result = validator.validate(sql)
            if not result.is_valid:
                return False, f"검증 실패: {', '.join(result.errors)}"
        except ImportError:
            # 간단한 검증
            sql_upper = sql.upper().strip()
            if not (sql_upper.startswith('SELECT') or sql_upper.startswith('WITH')):
                return False, "SELECT 문이 아닙니다"
            if 'FROM' not in sql_upper:
                return False, "FROM 절이 없습니다"

        return True, ""

    def append_feedback_to_yaml(
        self,
        feedback_list: List[Dict[str, Any]],
        dry_run: bool = False,
        create_backup: bool = FEEDBACK_BACKUP_ENABLED,
        validate_sql: bool = True,
        source_comment: str = None
    ) -> Dict[str, Any]:
        """
        피드백을 queries.yaml에 추가

        Args:
            feedback_list: 피드백 리스트
            dry_run: True면 실제 저장 안 함
            create_backup: 백업 생성 여부
            validate_sql: SQL 검증 여부
            source_comment: 각 엔트리 앞에 추가할 주석 (예: "DataDog 20260205-12:23:11")

        Returns:
            {
                "added_count": int,
                "skipped_count": int,
                "skipped_invalid": int,
                "backup_path": str | None,
                "entries": List[Dict]
            }
        """
        # 기존 쿼리 로드
        existing_queries = self.load_existing_queries()
        existing_hashes = self._get_existing_sql_hashes(existing_queries)

        logger.info(f"기존 쿼리 수: {len(existing_queries)}")

        # 새 엔트리 생성
        new_entries = []
        skipped = 0
        skipped_invalid = 0

        for feedback in feedback_list:
            entry = self.feedback_to_yaml_entry(feedback)

            # SQL 검증
            if validate_sql:
                is_valid, error_msg = self._validate_sql_before_add(entry["query"])
                if not is_valid:
                    logger.warning(f"SQL 검증 실패 스킵: {feedback['user_question'][:30]}... - {error_msg}")
                    skipped_invalid += 1
                    continue

            # 중복 체크
            sql_normalized = re.sub(r'\s+', ' ', entry["query"].strip().lower())
            if _stable_hash(sql_normalized) in existing_hashes:
                logger.info(f"중복 스킵: {feedback['user_question'][:30]}...")
                skipped += 1
                continue

            new_entries.append(entry)
            existing_hashes.add(_stable_hash(sql_normalized))

        if not new_entries:
            logger.info("추가할 새 엔트리 없음")
            return {
                "added_count": 0,
                "skipped_count": skipped,
                "skipped_invalid": skipped_invalid,
                "backup_path": None,
                "entries": []
            }

        logger.info(f"추가할 새 엔트리: {len(new_entries)}개")
        if skipped_invalid > 0:
            logger.info(f"SQL 검증 실패 스킵: {skipped_invalid}개")

        if dry_run:
            logger.info("[DRY RUN] 실제 저장하지 않음")
            return {
                "added_count": len(new_entries),
                "skipped_count": skipped,
                "skipped_invalid": skipped_invalid,
                "backup_path": None,
                "entries": new_entries
            }

        # 백업 생성
        backup_path = None
        if create_backup:
            backup_path = self.create_backup()

        # 날짜 헤더와 함께 추가
        today = datetime.now().strftime("%Y-%m-%d")
        date_header = f"# === Auto-collected: {today} ==="

        # YAML 파일 읽기 (텍스트로)
        yaml_content = ""
        if os.path.exists(self.queries_path):
            with open(self.queries_path, 'r', encoding='utf-8') as f:
                yaml_content = f.read()

        # 날짜 헤더 + 새 엔트리 추가 (수동 포맷팅으로 특수문자 문제 방지)
        new_yaml_section = f"\n{date_header}\n"
        for entry in new_entries:
            if source_comment:
                new_yaml_section += f"# {source_comment}\n"
            new_yaml_section += self._format_yaml_entry(entry) + "\n"

        # 파일 끝에 추가
        with open(self.queries_path, 'a', encoding='utf-8') as f:
            f.write(new_yaml_section)

        logger.info(f"queries.yaml에 {len(new_entries)}개 엔트리 추가 완료")

        return {
            "added_count": len(new_entries),
            "skipped_count": skipped,
            "skipped_invalid": skipped_invalid,
            "backup_path": backup_path,
            "entries": new_entries
        }


def main():
    parser = argparse.ArgumentParser(description="YAML 생성기")
    parser.add_argument(
        "feedback_file",
        nargs='?',
        help="피드백 JSON 파일 경로 (없으면 stdin에서 읽기)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="실제 저장 없이 변환만 테스트"
    )
    parser.add_argument(
        "--no-backup",
        action="store_true",
        help="백업 생성 안 함"
    )
    parser.add_argument(
        "--no-validate",
        action="store_true",
        help="SQL 검증 건너뛰기"
    )
    parser.add_argument(
        "--queries-path",
        type=str,
        help="queries.yaml 경로 (기본: .claude/skills/mariadb-cli/queries.yaml)"
    )

    args = parser.parse_args()

    # 피드백 로드
    if args.feedback_file:
        with open(args.feedback_file, 'r', encoding='utf-8') as f:
            feedback_list = json.load(f)
    else:
        feedback_list = json.load(sys.stdin)

    if not feedback_list:
        logger.info("피드백이 없습니다.")
        return

    logger.info(f"피드백 {len(feedback_list)}개 로드")

    # YAML 생성
    generator = YAMLGenerator(queries_path=args.queries_path)
    result = generator.append_feedback_to_yaml(
        feedback_list,
        dry_run=args.dry_run,
        create_backup=not args.no_backup,
        validate_sql=not args.no_validate
    )

    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
