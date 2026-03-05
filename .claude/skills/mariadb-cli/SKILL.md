name: mariadb-cli
description: "환경 변수에 설정된 MariaDB에서 데이터를 조회하고 결과를 반환합니다."
---

## When to Use

- 사용자가 데이터베이스 조회를 요청할 때
- SQL 쿼리 실행이 필요할 때
- 테이블 구조나 데이터 확인이 필요할 때

## Request Types

### 1. 구체적인 요청
사용자가 테이블명, 컬럼, 조건을 명시한 경우
**예시:** "orders 테이블에서 order_id가 10 이상인 것들 찾아줘"
**동작:**
1. 바로 쿼리 생성 및 실행
2. 결과 반환

### 2. SQL 쿼리 직접 제공
사용자가 실행할 쿼리를 직접 준 경우
**예시:** "SELECT * FROM customers WHERE status = 'active' 실행해줘"
**동작:**
1. 쿼리 검증 (SELECT만 허용 / INSERT, UPDATE, DELETE, DROP 등 쿼리 차단)
2. 쿼리 실행
3. 결과 반환

### 3. 애매한 요청
테이블이나 조건이 불명확한 경우
**예시:** "최근 주문 내역 좀 볼 수 있어?" / "매출 데이터 있어?"
**동작:**
1. 관련 테이블 목록 조회
2. 사용자에게 선택지 제시
3. 확인 후 쿼리 실행

## Instructions

### 환경 설정

```bash
# .env 파일에서 환경 변수 로드 (python-dotenv 사용)
# DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME
```

### 쿼리 실행

```bash
cd /Users/janghyeonseong/nl2sql-slack-bot && python -c "
from dotenv import load_dotenv; import os; load_dotenv()
import subprocess
cmd = f'/opt/homebrew/opt/mysql-client/bin/mysql -h \"{os.environ[\"DB_HOST\"]}\" -P \"{os.environ[\"DB_PORT\"]}\" -u \"{os.environ[\"DB_USER\"]}\" -p\"{os.environ[\"DB_PASSWORD\"]}\" \"{os.environ[\"DB_NAME\"]}\" -e \"YOUR_QUERY\"'
result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
print(result.stdout if result.returncode == 0 else result.stderr)
"
```

### 테이블 목록 조회 (애매한 요청 시)

```bash
mysql ... -e "SHOW TABLES;"
mysql ... -e "DESCRIBE table_name;"
```

### 2단계 스키마 조회 (권장)

복잡한 요청이나 생소한 테이블 조회 시:

**Step 1: 관련 테이블 식별**
- [TABLE_INDEX.md](./TABLE_INDEX.md)에서 질문과 관련된 테이블 찾기
- 카테고리별로 정리되어 있어 빠르게 검색 가능

**Step 2: 필요한 테이블만 스키마 조회**
```bash
# 테이블 구조 확인
mysql ... -e "DESCRIBE table_name;"

# 테이블 생성 DDL (FK, 인덱스 포함)
mysql ... -e "SHOW CREATE TABLE table_name;"
```

**Step 3: 스키마 기반 쿼리 작성**
- 조회된 컬럼명과 타입을 기반으로 정확한 쿼리 작성
- JOIN 관계 파악 (FK 확인)

## Safety Rules

1. **SELECT 문만 실행** - INSERT, UPDATE, DELETE, DROP 등 절대 금지
2. **LIMIT 기본 적용** - 명시 없으면 `LIMIT 100` 자동 추가
3. **민감 테이블 제외** - customers.password_hash, payments.card_number 등 조회 차단
4. **`\G` 사용 금지** - 인터랙티브 모드 전용 문법, `-e` 옵션에서 사용 불가
5. **문자열 이스케이프** - 쿼리 내 특수문자(`'`, `"`, `%`) SQL Injection 주의

## Response Format

### 성공 시 - CSV 파일 생성 필수

**중요:** 모든 조회 결과는 반드시 CSV 파일로 저장해야 합니다.

#### CSV 파일 생성 규칙
1. **파일 경로:** 환경변수 `NL2SQL_REQUEST_DIR`이 설정된 경우 해당 디렉토리 사용
2. **인코딩:** UTF-8 with BOM (엑셀 한글 깨짐 방지)
3. **구분자:** 콤마 (,)
4. **방법:** Python pandas 사용
5. **응답:** 파일 경로를 메시지에 표시하지 않음 (Slack 봇이 자동 감지)

#### Python 템플릿
```python
import pandas as pd
import subprocess
from datetime import datetime
from io import StringIO
from dotenv import load_dotenv
import os

load_dotenv()

# 1. MySQL 쿼리 실행
query = "SELECT column1, column2 FROM table LIMIT 100;"
cmd = f'''
/opt/homebrew/opt/mysql-client/bin/mysql \
-h "{os.environ['DB_HOST']}" -P "{os.environ['DB_PORT']}" \
-u "{os.environ['DB_USER']}" -p"{os.environ['DB_PASSWORD']}" \
"{os.environ['DB_NAME']}" -e "{query}"
'''

result = subprocess.run(cmd, shell=True, capture_output=True, text=True)

if result.returncode != 0:
    print(f"쿼리 실행 실패: {result.stderr}")
    exit(1)

# 2. TSV -> DataFrame 변환
df = pd.read_csv(StringIO(result.stdout), sep='\t')

# 3. CSV 파일 저장
timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
output_filename = f"query_result_{timestamp}.csv"
output_dir = os.environ.get('NL2SQL_REQUEST_DIR', os.path.join(os.getcwd(), 'tmp'))
output_path = f"{output_dir}/{output_filename}"
df.to_csv(output_path, index=False, encoding='utf-8-sig')
```

#### 응답 메시지 형식

**중요:** 건수는 **최종 CSV 파일의 행 수** 기준으로 표기

```
조회 완료 (N개):
```sql
SELECT column1, column2 FROM table WHERE condition LIMIT 100;
```
```

**건수 표기 규칙:**
- **데이터 변환 없음**: 조회된 레코드 수 그대로
- **데이터 변환 있음 (pivot/group by 등)**: 최종 결과 행 수
- **단위 명확히**: "건", "개 상품", "개 주문" 등 구체적으로 표기

**절대 하지 말 것:**
- XLSX 파일 생성 (사용자가 "엑셀로 주세요"라고 해도 CSV만 생성)
- 결과를 테이블 형태로만 출력 (파일 없이)
- TSV 파일 생성
- JSON 형식 출력
- 응답 메시지에 파일 경로 표시

### 애매한 요청 시
```
어떤 데이터를 찾으시는 건가요?

관련 테이블:
- orders: 주문 기본 정보
- order_items: 주문 상세 내역
- payments: 결제 정보

테이블명이나 찾고 싶은 내용을 알려주세요.
```

### 에러 시
```
조회 실패

원인: [에러 메시지]
확인 사항: [해결 방법 제안]
```

## Output Rules

1. **CSV 파일 필수 생성** - 상세 규칙은 Response Format 섹션 참조
2. **응답 메시지는 간결하게** - 파일 경로 표시 금지 (Slack 봇 자동 감지)
3. **실행 쿼리 필수 표시** - 모든 응답에 SQL 쿼리 포함
4. 건수와 요약 정보 함께 제공

---

## 참조 문서

| 문서 | 용도 |
|------|------|
| [BUSINESS_LOGIC.md](./BUSINESS_LOGIC.md) | **비즈니스 로직 규칙 (주문 상태, 환불 등)** |
| [TABLE_INDEX.md](./TABLE_INDEX.md) | **테이블 인덱스 (15개 테이블 목록)** |
| [SCHEMA.md](./SCHEMA.md) | E-Commerce 스키마 핵심 테이블 상세 |
| [TERM_MAPPING.md](./TERM_MAPPING.md) | 비즈니스 용어 -> 컬럼 매핑 |
| [queries.yaml](./queries.yaml) | **실전 쿼리 모음** (벡터 DB로 자동 검색됨) |
| [EXAMPLES.md](./EXAMPLES.md) | 쿼리 사례집 (상세 설명 포함) |
| [LESSONS.md](./LESSONS.md) | 실수 복기 & Anti-patterns |

### queries.yaml vs EXAMPLES.md 차이

| 구분 | queries.yaml | EXAMPLES.md |
|------|------------|-------------|
| **목적** | 빠른 참조 (요청->쿼리) | 학습/상세 설명 |
| **형식** | 간결 (요청, 쿼리, 주의) | 상세 (배경, 난이도, 기법, 학습 포인트) |
| **사용 시점** | 비슷한 요청이 들어왔을 때 | 새로운 패턴 학습 시 |

**쿼리 작성 순서**:
1. **RAG 시스템이 유사 쿼리 자동 검색** (slack_claude_bot이 처리)
2. TERM_MAPPING.md에서 용어 확인
3. **TABLE_INDEX.md에서 관련 테이블 식별**
4. SCHEMA.md 또는 **DB 직접 조회**로 테이블 구조 확인
5. 필요시 EXAMPLES.md에서 상세 사례 참고
6. LESSONS.md의 Anti-patterns 회피하며 쿼리 작성

---

## Table Discovery (테이블 탐색)

### 테이블 검색
```sql
-- 키워드로 테이블 찾기
SHOW TABLES LIKE '%order%';
SHOW TABLES LIKE '%product%';

-- 테이블 구조 확인
DESCRIBE orders;
DESCRIBE products;
```

### 컬럼 검색 (information_schema)
```sql
-- 특정 컬럼명이 있는 테이블 찾기
SELECT TABLE_NAME, COLUMN_NAME
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND COLUMN_NAME LIKE '%price%'
LIMIT 50;
```

---

## Auto-Feedback System (자동 피드백 수집)

봇 응답에 반응(emoji)이 달리면 자동으로 queries.yaml에 추가됩니다.

### 작동 방식

1. **수집 대상**: 봇 응답 메시지에 반응이 1개 이상 달린 경우
2. **수집 내용**: 사용자 질문 + SQL 쿼리 (마지막 SQL 블록)
3. **실행 시간**: 매일 13:00, 00:00 (cron, 하루 2회)
4. **저장 형식**: Enriched YAML 형식 (테이블, 컬럼, 키워드 자동 추출)
5. **중복 처리**: SQL 해시 기반 자동 중복 제거
