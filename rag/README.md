# RAG 시스템 (Retrieval-Augmented Generation)

자연어 질문에 대해 유사한 SQL 쿼리 예제를 검색하여 Claude에게 컨텍스트로 제공합니다.

## 아키텍처

```
┌─────────────────────────────────────────────────────────────────────────┐
│                              RAG 파이프라인                               │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│   [사용자 질문]                                                          │
│        │                                                                │
│        ▼                                                                │
│   ┌─────────────────────────────────────────────────────┐              │
│   │              1단계: Hybrid Search                    │              │
│   │  ┌─────────────────┐    ┌─────────────────┐        │              │
│   │  │   BM25 검색     │    │   벡터 검색      │        │              │
│   │  │  (키워드 매칭)   │    │ (의미적 유사도)  │        │              │
│   │  │   가중치: 0.3   │    │   가중치: 0.7   │        │              │
│   │  └────────┬────────┘    └────────┬────────┘        │              │
│   │           │                      │                  │              │
│   │           └──────────┬───────────┘                  │              │
│   │                      ▼                              │              │
│   │              점수 통합 (RRF)                         │              │
│   │              min_score >= 0.5                       │              │
│   └─────────────────────┬───────────────────────────────┘              │
│                         │                                               │
│                         ▼                                               │
│   ┌─────────────────────────────────────────────────────┐              │
│   │              2단계: Cross-Encoder Reranking          │              │
│   │                                                     │              │
│   │  질문-후보 쌍을 Cross-Encoder로 재평가               │              │
│   │  모델: BAAI/bge-reranker-v2-m3 (다국어)             │              │
│   │  min_score >= 0.7                                   │              │
│   └─────────────────────┬───────────────────────────────┘              │
│                         │                                               │
│                         ▼                                               │
│                  [상위 K개 결과]                                         │
│                         │                                               │
│                         ▼                                               │
│                 [Claude 프롬프트에 삽입]                                 │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

## 핵심 구성요소

### 1. 벡터 스토어 (ChromaDB)

| 항목 | 값 |
|------|-----|
| DB 경로 | `chroma_db/` |
| 임베딩 모델 | `intfloat/multilingual-e5-large` |
| 거리 함수 | Cosine Similarity |
| 컬렉션 이름 | `nl2sql_data_sets_v1` |

### 2. Hybrid Search

BM25(키워드 기반)와 벡터 검색(의미 기반)을 결합하여 검색 품질을 향상시킵니다.

```python
hybrid_score = (bm25_weight * bm25_score) + (vector_weight * vector_score)
# 기본값: bm25_weight=0.3, vector_weight=0.7
```

**장점:**
- BM25: 정확한 키워드 매칭 (테이블명, 컬럼명 등)
- 벡터: 의미적 유사성 (동의어, 유사 표현)

### 3. Cross-Encoder Reranking

#### 왜 리랭킹이 필요한가?

**Bi-Encoder (1단계 검색)의 한계:**
- 질문과 문서를 **독립적으로** 임베딩
- 빠르지만 정밀도가 떨어짐
- "오늘 매출"과 "금일 수익"의 미묘한 차이를 놓칠 수 있음

**Cross-Encoder (2단계 리랭킹)의 장점:**
- 질문과 문서를 **함께** 입력하여 상호작용 분석
- 느리지만 정밀도가 높음
- 의미적 뉘앙스를 더 잘 포착

```
┌─────────────────────────────────────────────────────────┐
│  Bi-Encoder (1단계)           Cross-Encoder (2단계)      │
│                                                         │
│  질문 ──▶ [임베딩] ──┐         질문 ──┬──▶ [BERT] ──▶ 점수│
│                     ├─▶ 유사도       │                  │
│  문서 ──▶ [임베딩] ──┘         문서 ──┘                  │
│                                                         │
│  ✓ 빠름 (벡터 비교)           ✓ 정확함 (전체 분석)        │
│  ✗ 독립 임베딩               ✗ 느림 (쌍별 계산)          │
└─────────────────────────────────────────────────────────┘
```

#### 리랭킹 파이프라인

```
1단계: 벡터/Hybrid 검색으로 10개 후보 추출 (rerank_k=10)
        ↓
2단계: Cross-Encoder로 각 (질문, 후보) 쌍 점수 계산
        ↓
3단계: 점수순 정렬 후 상위 3개 반환 (top_k=3)
```

#### 설정

| 항목 | 값 |
|------|-----|
| 모델 | `BAAI/bge-reranker-v2-m3` |
| 특징 | 다국어 SOTA (한국어, 영어, 일본어 등) |
| 후보 수 | 10개 (rerank_k) |
| 최종 반환 | 3개 (top_k) |

#### 사용 함수

```python
# 벡터 검색 + 리랭킹
from rag.reranker import search_similar_with_rerank
results = search_similar_with_rerank("오늘 매출", top_k=3, rerank_k=10)

# Hybrid 검색 + 리랭킹 (권장)
from rag.reranker import search_hybrid_with_rerank
results = search_hybrid_with_rerank("오늘 매출", top_k=3, rerank_k=10)
```

### 4. 임계값 (Threshold)

2단계 필터링으로 저품질 결과를 제거합니다.

| 단계 | 임계값 | 설명 |
|------|--------|------|
| 1단계 | 0.5 | Hybrid Search 후보 선정 |
| 2단계 | 0.7 | 최종 결과 필터링 |

## 데이터 흐름

```
queries.yaml ──마이그레이션──▶ ChromaDB (벡터 DB)
                                    │
                                    │ 검색
                                    ▼
사용자 질문 ──────────────────▶ RAG 파이프라인 ──▶ 유사 예제
                                    │
                                    ▼
                            Claude 프롬프트에 삽입
                                    │
                                    ▼
                              SQL 쿼리 생성
```

## 설정

### `config/constants.py`

```python
# RAG 기본 설정
RAG_ENABLED = True              # RAG 활성화
RAG_TOP_K = 3                   # 프롬프트에 삽입할 예제 수
RAG_MIN_SCORE = 0.7             # 2단계 최종 임계값

# 리랭킹 설정
RAG_RERANK_ENABLED = True       # 리랭킹 사용
RAG_RERANK_K = 10               # 리랭킹 전 후보 수
RAG_RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"

# Hybrid Search 설정
RAG_HYBRID_ENABLED = True       # Hybrid Search 사용
RAG_HYBRID_BM25_WEIGHT = 0.3    # BM25 가중치
RAG_HYBRID_VECTOR_WEIGHT = 0.7  # 벡터 검색 가중치

# 카테고리 자동 추론
RAG_AUTO_CATEGORY = True        # 질문에서 카테고리 자동 추론
```

## 마이그레이션

### queries.yaml → 벡터 DB

```bash
# 기본 마이그레이션
python3 -m rag.migrate_queries

# 기존 데이터 삭제 후 마이그레이션
python3 -m rag.migrate_queries --clear

# 마이그레이션 + warm-up (권장)
python3 -m rag.migrate_queries --clear --warmup

# 통계만 확인
python3 -m rag.migrate_queries --stats

# Dry-run (실제 저장 없이 파싱만)
python3 -m rag.migrate_queries --dry-run
```

### queries.yaml 형식

```yaml
- question: |
    오늘 매출 얼마야?
    [테이블: orders] [컬럼: total_amount, created_at, status]
    [키워드: 매출, 결제, 일매출, 오늘, today]
  category: "매출"
  tables: [orders]
  query: |
    SELECT
      DATE(created_at) AS '날짜',
      SUM(total_amount) AS '총매출'
    FROM orders
    WHERE DATE(created_at) = CURDATE()
      AND status = 'Y';
```

**Enriched 태그:**
- `[테이블: ...]` - 관련 테이블 (BM25 검색에 활용)
- `[컬럼: ...]` - 관련 컬럼
- `[키워드: ...]` - 검색 키워드 (동의어 포함)
- `[경고: ...]` - 주의사항

## 관리 UI (Streamlit)

```bash
python3 -m streamlit run rag/admin.py
```

브라우저에서 `http://localhost:8501` 접속

**기능:**
- 검색 테스트: 질문 입력 후 유사 예제 검색
- 데이터셋 목록: 전체 데이터셋 조회 (카테고리 필터)
- 통계: 총 데이터셋 수, 카테고리별 분포

## API 레퍼런스

### 검색

```python
# 기본 벡터 검색
from rag.vector_store import search_similar
results = search_similar("오늘 매출", top_k=3)

# Hybrid Search
from rag.vector_store import search_hybrid
results = search_hybrid("오늘 매출", top_k=3, bm25_weight=0.3, vector_weight=0.7)

# Hybrid + Reranking (권장)
from rag.reranker import search_hybrid_with_rerank
results = search_hybrid_with_rerank("오늘 매출", top_k=3)
```

### 결과 형식

```python
[
    {
        "id": "query_001",
        "question": "오늘 매출 얼마야?",
        "query": "SELECT SUM(total_amount) FROM orders WHERE ...",
        "category": "매출",
        "tables": ["orders"],
        "score": 0.85,           # 벡터 유사도
        "bm25_score": 0.72,      # BM25 점수 (Hybrid Search)
        "hybrid_score": 0.81,    # 통합 점수 (Hybrid Search)
        "rerank_score": 0.91     # 리랭킹 점수 (Reranking)
    },
    ...
]
```

### 데이터 관리

```python
from rag.vector_store import (
    add_example,
    delete_example,
    update_example,
    list_all_examples,
    get_collection_stats,
    invalidate_bm25_index  # BM25 인덱스 갱신
)

# 예제 추가
add_example(
    question="이번 달 취소 건수",
    query="SELECT COUNT(*) FROM orders WHERE ...",
    category="주문",
    tables=["orders"],
    example_id="query_100"  # 선택사항
)

# 통계 조회
stats = get_collection_stats()
# {'total_examples': 95, 'collection_name': 'nl2sql_data_sets_v1', ...}
```

## 디렉토리 구조

```
rag/
├── __init__.py
├── vector_store.py      # 벡터 DB + Hybrid Search
├── reranker.py          # Cross-Encoder Reranking
├── category.py          # 카테고리 자동 추론
├── formatter.py         # 프롬프트 포맷터
├── cache.py             # 임베딩 캐시 + warm-up
├── migrate_queries.py   # YAML → 벡터 DB 마이그레이션
├── admin.py             # Streamlit 관리 UI
└── README.md

chroma_db/               # 벡터 DB 저장소 (자동 생성)

.claude/skills/mariadb-cli/
└── queries.yaml         # 쿼리 데이터셋 원본
```

## 검색 모드 우선순위

`claude/runner.py`에서 설정에 따라 자동 선택:

| 우선순위 | 조건 | 검색 방식 |
|----------|------|-----------|
| 1 | `HYBRID_ENABLED` + `RERANK_ENABLED` | Hybrid + Reranking |
| 2 | `HYBRID_ENABLED` | Hybrid Search만 |
| 3 | `RERANK_ENABLED` | 벡터 + Reranking |
| 4 | 기본 | 벡터 검색만 |

## 성능 팁

### 1. Warm-up 실행

봇 시작 전 임베딩 모델과 리랭커를 미리 로드:

```bash
python3 -m rag.migrate_queries --warmup
```

### 2. BM25 인덱스 갱신

데이터 추가/삭제 시 자동으로 무효화됨. 수동 갱신:

```python
from rag.vector_store import invalidate_bm25_index
invalidate_bm25_index()
```

### 3. 캐시 관리

```python
from rag.cache import get_cache_info, clear_cache

# 캐시 상태 확인
info = get_cache_info()
print(f"캐시 크기: {info['embedding_cache_size']}")

# 캐시 초기화
clear_cache()
```

## 트러블슈팅

### 검색 결과 없음

```bash
# 1. 데이터셋 확인
python3 -c "from rag.vector_store import get_collection_stats; print(get_collection_stats())"

# 2. 데이터셋이 없으면 마이그레이션
python3 -m rag.migrate_queries --clear --warmup

# 3. 임계값 확인 (너무 높으면 결과 없을 수 있음)
python3 -c "from config.constants import RAG_MIN_SCORE; print(f'임계값: {RAG_MIN_SCORE}')"
```

### rank-bm25 모듈 없음

```bash
pip install rank-bm25
```

Hybrid Search는 rank-bm25가 없어도 벡터 검색으로 자동 폴백됩니다.

### 리랭커 로드 느림

첫 실행 시 모델 다운로드로 인해 느릴 수 있습니다. warm-up으로 미리 로드하세요:

```bash
python3 -m rag.migrate_queries --warmup
```

---

## 실험 기록

### [2025-02-03] BM25 MeCab 토크나이저 실험

**목적:** BM25 검색의 토크나이저를 공백 분리 → MeCab 형태소 분석기로 변경 시 성능 향상 여부 확인

**배경:**
- 현재 BM25는 단순 공백 분리 토크나이저 사용
- 한국어 특성상 "오늘매출" 같은 붙여쓰기나 "예약에서" 같은 조사 처리에 한계

**테스트 결과:**

| 항목 | 공백 분리 | MeCab | 차이 |
|------|-----------|-------|------|
| 붙여쓴 쿼리 처리 | 50% | 88% | **+38%p** |
| 조사 포함 쿼리 처리 | 83% | 67% | **-16%p** |
| 전체 정규화 일치율 | 64% | 79% | +14%p |
| 시간 오버헤드 | - | +5.1% | - |

**결론: 롤백 (적용 안 함)**

**롤백 이유:**
1. **벡터 검색이 이미 충분히 좋음** - 점수 0.82~0.85로 의미적 유사도 잘 포착
2. **조사 처리가 오히려 나빠지는 케이스 발생** - `예약에서`, `오늘은` 등
3. **외부 의존성(MeCab) 추가 대비 이득이 작음** - mecab-ko-dic 설치 필요
4. **BM25 가중치가 0.3뿐이라 실제 체감 차이 미미** - 벡터 검색이 0.7로 주도

**참고:**
- MeCab: 일본 교토대학에서 개발한 형태소 분석기
- mecab-ko-dic: 한국어 사전 (은전한닢 프로젝트)
- 한국어 전용 대안: Khaiii(카카오), Komoran, Okt(트위터)
