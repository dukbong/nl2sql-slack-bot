# NL2SQL Slack Bot

> 자사에서 실제 운영 중인 NL2SQL 데이터 조회 시스템의 아키텍처와 기술을 그대로 적용한 프로젝트입니다.
> 프로덕션 환경에서 검증된 RAG 파이프라인, 피드백 루프, 보안 검증 체계를 포함합니다.
> 회사 내부 데이터는 E-Commerce 샘플 데이터로 대체되었습니다.

## Background

비개발 직군(영업, CS, 마케팅 등)이 데이터를 확인하려면 매번 개발팀에 쿼리를 요청해야 했습니다. 단순 조회 하나에도 최소 수십 분의 대기 시간이 발생하고, 개발팀은 반복적인 데이터 추출 업무에 리소스를 빼앗겼습니다.

이 병목을 해소하기 위해 Slack에서 자연어로 질문하면 AI가 SQL을 생성하여 직접 데이터를 조회하는 시스템을 구축했습니다. 비개발자도 "이번 달 매출 얼마야?"라고 물으면 즉시 답을 얻을 수 있습니다.

## Architecture

```
Slack (Socket Mode)
  |
  v
Bot Server (ThreadPoolExecutor, max 10 concurrent)
  |
  +---> Thread Context Manager (TTL 20min, max 3 turns)
  |
  +---> RAG Pipeline
  |       |
  |       +---> BM25 (Keyword Search)
  |       +---> ChromaDB + multilingual-e5-large (Vector Search)
  |       +---> Hybrid Merge (alpha=0.5)
  |       +---> bge-reranker-v2-m3 (Cross-Encoder Reranking)
  |       +---> Top-K Examples for Prompt
  |
  +---> Claude CLI (NL2SQL Generation)
  |       |
  |       +---> SQL Security Validation
  |       +---> DB Execution (MariaDB, READ-ONLY)
  |       +---> Response Formatting
  |
  +---> Fallback (RAG-only, Claude CLI 장애 시 SPOF 해소)
          |
          +---> 고유사도 예제의 SQL 직접 실행
```

## Key Features

### 1. NL2SQL Pipeline
Claude CLI에 DB 스키마, 비즈니스 로직, 유사 쿼리 예제를 주입하여 자연어를 SQL로 변환합니다. SKILL.md 기반 프롬프트 구조로 도메인 특화 정확도를 확보합니다.

### 2. Hybrid Search + Reranking
BM25(키워드)와 Vector Search(의미)를 결합한 Hybrid Search로 후보를 추출하고, Cross-Encoder(bge-reranker-v2-m3)로 리랭킹하여 최종 유사 예제를 선별합니다. 키워드 매칭과 의미 검색의 상호 보완으로 단일 방식 대비 Recall@3이 20% 이상 향상됩니다.

### 3. Thread Context
Slack 스레드 내 대화 맥락을 최대 3턴까지 유지합니다. "오늘 매출 얼마야?" 이후 "어제는?"이라고 물으면 맥락을 이해하고 어제 매출을 조회합니다.

### 4. Graceful Degradation
Claude CLI 장애(타임아웃, API 오류 등) 시 RAG에서 고유사도 예제를 찾아 해당 SQL을 직접 실행합니다. LLM 의존성이라는 SPOF를 해소하여 핵심 조회 기능의 가용성을 보장합니다.

### 5. Auto Feedback Loop
사용자가 봇 응답에 Slack 반응(emoji)을 남기면 해당 질문-SQL 쌍을 자동으로 queries.yaml에 수집합니다. 수집된 데이터는 RAG 데이터셋에 반영되어 검색 품질이 지속적으로 개선됩니다.

### 6. SQL Security
2단계 보안 검증을 적용합니다. 1차로 SLEEP, DROP, DELETE 등 위험 패턴을 차단하고, 2차로 화이트리스트 기반 함수 검증, 테이블 블랙리스트, 서브쿼리 깊이 제한을 수행합니다. 읽기 전용 DB 계정과 결합하여 데이터 변조를 원천 차단합니다.

## Evolution

| Version | 핵심 변경 | 해결한 문제 |
|---------|----------|------------|
| **v1** | Claude CLI 직접 호출 | 자연어 → SQL 기본 파이프라인 구축 |
| **v2** | RAG (Vector Search) 도입 | 유사 쿼리 참조로 정확도 향상, 도메인 용어 매핑 |
| **v3** | Hybrid Search + Reranking | 키워드 검색 보완, 리랭킹으로 검색 품질 향상 |
| **v4** | Thread Context + Fallback + Feedback Loop | 후속 질문 지원, SPOF 해소, 자동 품질 개선 |

## Tech Decisions

| 선택 | 대안 | 선택 이유 |
|------|------|----------|
| **ChromaDB** | Pinecone, Weaviate | 로컬 실행 가능, 외부 의존성 없음, 소규모 데이터셋에 적합 |
| **multilingual-e5-large** | OpenAI Embeddings, ko-sroberta | 한국어+영어 혼합 쿼리 지원, 로컬 추론 가능, API 비용 없음 |
| **bge-reranker-v2-m3** | ms-marco-MiniLM | 다국어 지원, Cross-Encoder 기반 정밀 재순위화 |
| **BM25 + Vector Hybrid** | Vector-only | 테이블명/컬럼명 등 키워드 매칭 보완, 의미+키워드 상호 보완 |
| **Claude CLI** | API 직접 호출 | CLAUDE.md/SKILL.md 기반 프롬프트 관리, 도구 사용 내장 |
| **Socket Mode** | HTTP Webhook | 방화벽/포트포워딩 불필요, 로컬 개발 환경에서 즉시 사용 |

## Production Insights

### 비즈니스 용어와 DB 컬럼의 불일치
사용자는 "매출", "취소", "환불"이라고 말하지만 DB에는 `status`, `refund_status` 같은 컬럼이 존재합니다. TERM_MAPPING.md에 비즈니스 용어 - DB 컬럼 매핑을 정의하고, RAG 예제에 실제 사용 패턴을 축적하여 이 간극을 해소합니다.

### 피드백 루프의 효과
초기에는 개발자가 수동으로 queries.yaml을 관리했으나, 자동 피드백 수집 도입 후 데이터셋이 자연스럽게 성장합니다. 실제 사용자의 질문 패턴이 반영되므로 시간이 지날수록 RAG 검색 정확도가 개선됩니다.

### Fallback의 실효성
Claude CLI는 간헐적으로 타임아웃이 발생합니다. Fallback 도입 전에는 사용자가 재시도해야 했지만, RAG 기반 폴백으로 자주 묻는 질문은 LLM 없이도 즉시 응답합니다. 이는 동시에 응답 속도 향상 효과도 가져옵니다.

## Project Structure

```
nl2sql-slack-bot/
├── slack_claude_bot_v4.py          # 메인 진입점 (Socket Mode)
├── CLAUDE.md                        # Claude CLI 지시사항
├── docker-compose.yml               # MariaDB + 샘플 데이터
├── requirements.txt                 # Python 의존성
│
├── config/                          # 설정
│   ├── constants.py                 # 상수 (동시성, 타임아웃, RAG 설정)
│   ├── user_config.py               # 사용자 권한 관리
│   ├── sql_security.py              # SQL 보안 검증 (1차: 패턴 차단)
│   ├── runtime.py                   # 런타임 설정
│   └── allowed_users.json           # 허용 사용자 목록
│
├── handlers/                        # Slack 이벤트 핸들러
│   └── mention.py                   # @멘션 처리 (ThreadPoolExecutor)
│
├── claude/                          # Claude CLI 연동
│   └── runner.py                    # CLI 실행, 결과 파싱, Fallback
│
├── threads/                         # 스레드 컨텍스트 관리
│   ├── manager.py                   # TTL 기반 대화 히스토리
│   └── cache.py                     # 스레드 캐시
│
├── rag/                             # RAG 시스템
│   ├── vector_store.py              # ChromaDB + Hybrid Search
│   ├── reranker.py                  # Cross-Encoder 리랭킹
│   ├── category.py                  # 카테고리 기반 분류
│   ├── formatter.py                 # RAG 결과 포맷팅
│   ├── migrate_queries.py           # queries.yaml → Vector DB
│   ├── admin.py                     # Streamlit 관리 UI
│   └── antipatterns.py              # SQL 안티패턴 감지
│
├── scripts/                         # 유틸리티
│   ├── run_feedback_job.py          # Slack 피드백 자동 수집
│   ├── feedback_collector.py        # 피드백 수집 로직
│   ├── yaml_generator.py            # queries.yaml 생성기
│   ├── query_question_generator.py  # SQL → 자연어 질문 생성
│   └── analyze_requests.py          # 요청 패턴 분석
│
├── utils/                           # 유틸리티
│   ├── slack_blocks.py              # Slack Block Kit 헬퍼
│   ├── sql_validator.py             # 심층 SQL 검증 (2차: 화이트리스트)
│   ├── formatters.py                # 출력 포맷터
│   ├── text_utils.py                # 텍스트 유틸리티
│   └── file_handler.py             # 파일 처리
│
├── evaluation/                      # 평가 시스템
│   ├── golden_set.yaml              # Ground Truth 데이터셋
│   ├── nl2sql_eval.py               # NL2SQL 정확도 평가
│   ├── rag_eval.py                  # RAG 검색 품질 평가
│   ├── security_eval.py             # SQL 보안 검증 평가
│   ├── baseline_eval.py             # 베이스라인 비교 평가
│   └── run_all.py                   # 전체 평가 실행
│
├── tests/                           # 테스트
│   ├── test_mention.py              # 멘션 핸들러 테스트
│   ├── test_threads.py              # 스레드 컨텍스트 테스트
│   ├── test_vector_store.py         # 벡터 스토어 테스트
│   ├── test_hybrid_search.py        # 하이브리드 검색 테스트
│   ├── test_reranker.py             # 리랭커 테스트
│   └── ...
│
└── .claude/skills/mariadb-cli/      # DB 스킬 문서
    ├── SKILL.md                     # 스킬 사용법
    ├── SCHEMA.md                    # 핵심 테이블 스키마
    ├── TABLE_INDEX.md               # 테이블 인덱스
    ├── BUSINESS_LOGIC.md            # 비즈니스 로직
    ├── TERM_MAPPING.md              # 용어 매핑
    ├── queries.yaml                 # RAG 데이터셋
    └── ...
```

## Quick Start

### 1. DB 실행

```bash
docker-compose up -d
```

MariaDB와 E-Commerce 샘플 데이터가 자동으로 설정됩니다.

### 2. 환경 변수 설정

`.env` 파일 생성:

```bash
SLACK_BOT_TOKEN=xoxb-...
SLACK_APP_TOKEN=xapp-...

DB_HOST=127.0.0.1
DB_PORT=3306
DB_USER=nlbot
DB_PASSWORD=your-password
DB_DATABASE=ecommerce
```

### 3. 의존성 설치

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 4. RAG 초기화

```bash
python -m rag.migrate_queries --clear --warmup
```

### 5. 실행

```bash
python slack_claude_bot_v4.py
```

## Evaluation

`evaluation/` 디렉토리에 체계적인 평가 시스템을 갖추고 있습니다.

### NL2SQL 정확도 평가

```bash
# Golden Set 기반 평가 (Ground Truth)
python -m evaluation.nl2sql_eval --golden

# RAG + Claude 사용 (정확, 느림)
python -m evaluation.nl2sql_eval --with-claude
```

### RAG 검색 품질 평가

```bash
# Hybrid + Rerank 평가
python -m evaluation.rag_eval

# 검색 전략별 비교
python -m evaluation.rag_eval -s vector   # Vector-only
python -m evaluation.rag_eval -e weight   # 가중치 실험
```

### 평가 지표

| 지표 | 목표 | 설명 |
|------|------|------|
| Recall@3 | >= 80% | 상위 3개 중 관련 예제 포함 |
| MRR | >= 0.7 | 첫 관련 결과 평균 역순위 |
| Execution Accuracy | >= 75% | SQL 실행 결과 정확도 |

## Feedback Loop

봇 응답에 Slack 반응(emoji)이 달리면 해당 질문-SQL 쌍을 자동으로 수집합니다.

```bash
# 테스트 (저장하지 않음)
python scripts/run_feedback_job.py --dry-run

# 실행
python scripts/run_feedback_job.py --hours 13
```

수집된 피드백은 SQL 검증과 중복 체크를 거쳐 queries.yaml에 추가되고, Vector DB에 반영됩니다.

## License

MIT
