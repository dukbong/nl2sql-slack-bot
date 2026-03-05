"""
벡터 스토어 모듈 - Chroma + Sentence Transformers + BM25 Hybrid Search

자연어 질문과 SQL 쿼리 쌍을 저장하고 유사한 데이터셋을 검색합니다.

개선사항:
- 코사인 거리 사용 (L2 -> cosine)
- 카테고리 필터링 지원
- 유사도 임계값 적용 (min_score)
- Hybrid Search (BM25 + 벡터 검색)
"""
from __future__ import annotations

import os
import logging
from typing import TYPE_CHECKING, Optional

import chromadb
from chromadb.utils import embedding_functions
import numpy as np

# BM25 옵션 임포트 (없으면 Hybrid Search 비활성화)
try:
    from rank_bm25 import BM25Okapi
    BM25_AVAILABLE = True
except ImportError:
    BM25_AVAILABLE = False
    BM25Okapi = None

# Kiwi 한국어 형태소 분석기 (BM25 토크나이저용)
try:
    from kiwipiepy import Kiwi
    KIWI_AVAILABLE = True
except ImportError:
    KIWI_AVAILABLE = False
    Kiwi = None

if TYPE_CHECKING:
    from chromadb.api.models.Collection import Collection
    from chromadb.utils.embedding_functions import EmbeddingFunction

logger = logging.getLogger('nl2sql.rag')

# 설정
EMBEDDING_MODEL = "intfloat/multilingual-e5-large"
COLLECTION_NAME = "nl2sql_data_sets_v1"  # 코사인 거리용 컬렉션
DEFAULT_TOP_K = 3
DEFAULT_MIN_SCORE = 0.5  # 최소 유사도 임계값 (코사인: 0~1, 높을수록 유사)

# 프로젝트 루트 기준 DB 경로
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROMA_DB_PATH = os.path.join(_PROJECT_ROOT, "chroma_db")

# 싱글톤 클라이언트
_client: Optional[chromadb.PersistentClient] = None
_collection = None
_embedding_fn = None

# BM25 인덱스 (싱글톤)
_bm25_index: Optional[BM25Okapi] = None
_bm25_examples: Optional[list] = None

# Kiwi 인스턴스 (싱글톤)
_kiwi_tokenizer: Optional[Kiwi] = None


class BM25KoreanTokenizer:
    """
    한국어 형태소 분석 기반 BM25 토크나이저

    Kiwi를 사용하여 명사(NNG, NNP), 동사(VV), 형용사(VA)를 추출합니다.
    실패 시 whitespace split으로 fallback합니다.
    """

    def __init__(self):
        global _kiwi_tokenizer
        if KIWI_AVAILABLE and _kiwi_tokenizer is None:
            _kiwi_tokenizer = Kiwi()
            logger.info("Kiwi 한국어 형태소 분석기 초기화 완료")
        self.kiwi = _kiwi_tokenizer

    def tokenize(self, text: str) -> list[str]:
        """
        한국어 텍스트를 형태소 분석하여 토큰 리스트 반환

        Args:
            text: 토큰화할 텍스트

        Returns:
            토큰 리스트 (명사, 동사, 형용사, 부사, 수사)
        """
        if not text or not text.strip():
            return []

        # Kiwi 사용 가능하면 형태소 분석
        if self.kiwi is not None:
            try:
                tokens = []
                for token in self.kiwi.tokenize(text):
                    # 의미있는 형태소만 추출:
                    # - NNG, NNP: 일반명사, 고유명사
                    # - VV, VA: 동사, 형용사
                    # - MAG: 부사 (오늘, 최근, 많이, 자주 등)
                    # - NR: 수사 (숫자)
                    # - SL, SH, SN: 외국어, 한자, 숫자
                    if token.tag in ['NNG', 'NNP', 'VV', 'VA', 'MAG', 'NR', 'SL', 'SH', 'SN']:
                        tokens.append(token.form)

                # 토큰이 없으면 fallback
                if tokens:
                    return tokens
            except Exception as e:
                logger.warning(f"Kiwi 토큰화 실패, fallback 사용: {e}")

        # Fallback: whitespace split
        return text.split()


def _get_embedding_function() -> EmbeddingFunction:
    """임베딩 함수 초기화 (싱글톤)"""
    global _embedding_fn
    if _embedding_fn is None:
        _embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=EMBEDDING_MODEL
        )
        logger.info(f"임베딩 모델 로드: {EMBEDDING_MODEL}")
    return _embedding_fn


def _get_collection() -> Collection:
    """Chroma 컬렉션 초기화 (싱글톤) - 코사인 거리 사용"""
    global _client, _collection
    if _collection is None:
        os.makedirs(CHROMA_DB_PATH, exist_ok=True)
        _client = chromadb.PersistentClient(path=CHROMA_DB_PATH)
        _collection = _client.get_or_create_collection(
            name=COLLECTION_NAME,
            embedding_function=_get_embedding_function(),
            metadata={
                "description": "SQL 쿼리 데이터셋",
                "hnsw:space": "cosine"  # L2 -> 코사인 거리
            }
        )
        logger.info(f"Chroma 컬렉션 초기화: {COLLECTION_NAME} (경로: {CHROMA_DB_PATH}, 거리: cosine)")
    return _collection


def add_example(
    question: str,
    query: str,
    category: str = "",
    tables: list = None,
    example_id: str = None
) -> str:
    """
    데이터셋 추가

    Args:
        question: 자연어 질문 (임베딩 대상)
        query: SQL 쿼리
        category: 카테고리 (선택)
        tables: 관련 테이블 목록 (선택)
        example_id: 고유 ID (선택, 없으면 자동 생성)

    Returns:
        생성된 데이터셋 ID
    """
    collection = _get_collection()

    if example_id is None:
        # 기존 문서 수 기반으로 ID 생성
        existing_count = collection.count()
        example_id = f"ex_{existing_count + 1:04d}"

    metadata = {
        "query": query,
        "category": category or "기타",
        "tables": ",".join(tables) if tables else ""
    }

    # upsert로 중복 방지
    # E5 모델은 passage: 프리픽스 필요
    document = f"passage: {question}"
    collection.upsert(
        ids=[example_id],
        documents=[document],
        metadatas=[metadata]
    )

    # BM25 인덱스 무효화
    invalidate_bm25_index()

    logger.info(f"데이터셋 추가: {example_id} - {question[:50]}...")
    return example_id


def search_similar(
    question: str,
    top_k: int = DEFAULT_TOP_K,
    category: str = None,
    min_score: float = None
) -> list:
    """
    유사한 데이터셋 검색

    Args:
        question: 검색할 질문
        top_k: 반환할 결과 수
        category: 카테고리 필터 (선택)
        min_score: 최소 유사도 임계값 (선택, 0~1)

    Returns:
        유사한 데이터셋 리스트 [{"question": ..., "query": ..., "score": ..., "category": ...}, ...]
    """
    collection = _get_collection()

    if collection.count() == 0:
        logger.warning("벡터 DB가 비어있습니다")
        return []

    # 카테고리 필터 설정
    where_filter = None
    if category:
        where_filter = {"category": category}

    # E5 모델은 query: 프리픽스 필요
    results = collection.query(
        query_texts=[f"query: {question}"],
        n_results=min(top_k * 2, collection.count()),  # 임계값 적용 후 줄어들 수 있으므로 여유있게
        where=where_filter
    )

    examples = []
    effective_min_score = min_score if min_score is not None else DEFAULT_MIN_SCORE

    if results and results['documents'] and results['documents'][0]:
        for i, doc in enumerate(results['documents'][0]):
            metadata = results['metadatas'][0][i] if results['metadatas'] else {}
            distance = results['distances'][0][i] if results['distances'] else 0

            # 코사인 거리를 유사도 점수로 변환
            # 코사인 거리: 0 = 동일, 2 = 반대 (Chroma의 cosine은 1-cosine_similarity)
            # 유사도 = 1 - 코사인거리
            similarity = 1 - distance

            # 최소 유사도 임계값 적용
            if similarity < effective_min_score:
                continue

            # passage: 프리픽스 제거
            question_text = doc[9:] if doc.startswith("passage: ") else doc
            examples.append({
                "question": question_text,
                "query": metadata.get("query", ""),
                "category": metadata.get("category", ""),
                "tables": metadata.get("tables", "").split(",") if metadata.get("tables") else [],
                "score": round(similarity, 3),
                "id": results['ids'][0][i] if results['ids'] else ""
            })

            # top_k 개수 제한
            if len(examples) >= top_k:
                break

    logger.info(f"검색 완료: '{question[:30]}...' -> {len(examples)}개 결과 (category={category}, min_score={effective_min_score})")
    return examples


def get_categories() -> list[str]:
    """
    모든 카테고리 목록 조회

    Returns:
        카테고리 목록
    """
    collection = _get_collection()
    result = collection.get()

    categories = set()
    for metadata in result.get('metadatas', []):
        if metadata and metadata.get('category'):
            categories.add(metadata['category'])

    return sorted(list(categories))


def get_collection_stats() -> dict[str, str | int]:
    """컬렉션 통계 조회"""
    collection = _get_collection()
    return {
        "total_examples": collection.count(),
        "collection_name": COLLECTION_NAME,
        "db_path": CHROMA_DB_PATH,
        "embedding_model": EMBEDDING_MODEL
    }


def delete_all_examples() -> int:
    """모든 데이터셋 삭제 (마이그레이션용)"""
    global _collection
    collection = _get_collection()
    count = collection.count()

    if count > 0:
        # 모든 ID 조회 후 삭제
        all_ids = collection.get()['ids']
        if all_ids:
            collection.delete(ids=all_ids)
            logger.info(f"모든 데이터셋 삭제: {count}개")

    return count


def _build_bm25_index() -> tuple:
    """
    전체 문서로 BM25 인덱스 빌드 (싱글톤)

    Returns:
        (BM25 인덱스, 전체 예제 리스트) 튜플
    """
    global _bm25_index, _bm25_examples

    if not BM25_AVAILABLE:
        logger.warning("BM25 인덱스 빌드 실패: rank_bm25 모듈 미설치")
        return None, []

    # 전체 예제 가져오기
    examples = list_all_examples()
    if not examples:
        logger.warning("BM25 인덱스 빌드 실패: 데이터셋 없음")
        return None, []

    # 한국어 형태소 분석 토크나이저 사용
    tokenizer = BM25KoreanTokenizer()
    tokenized_corpus = [tokenizer.tokenize(ex['question']) for ex in examples]
    _bm25_index = BM25Okapi(tokenized_corpus)
    _bm25_examples = examples

    logger.info(f"BM25 인덱스 빌드 완료: {len(examples)}개 문서 (한국어 형태소 분석 적용)")
    return _bm25_index, _bm25_examples


def _get_bm25_index() -> tuple:
    """BM25 인덱스 반환 (없으면 빌드)"""
    global _bm25_index, _bm25_examples

    if _bm25_index is None:
        return _build_bm25_index()
    return _bm25_index, _bm25_examples


def invalidate_bm25_index():
    """BM25 인덱스 무효화 (데이터 변경 시 호출)"""
    global _bm25_index, _bm25_examples
    _bm25_index = None
    _bm25_examples = None
    logger.info("BM25 인덱스 무효화")


def search_hybrid(
    question: str,
    top_k: int = DEFAULT_TOP_K,
    bm25_weight: float = 0.3,
    vector_weight: float = 0.7,
    category: str = None,
    min_score: float = None
) -> list:
    """
    BM25 + 벡터 검색을 결합한 Hybrid Search

    Args:
        question: 검색할 질문
        top_k: 반환할 결과 수
        bm25_weight: BM25 점수 가중치 (기본 0.3)
        vector_weight: 벡터 검색 점수 가중치 (기본 0.7)
        category: 카테고리 필터 (선택)
        min_score: 최소 유사도 임계값 (선택)

    Returns:
        유사한 데이터셋 리스트 (hybrid_score 포함)
    """
    # 1. BM25 점수 계산
    bm25_index, bm25_examples = _get_bm25_index()

    if bm25_index is None or not bm25_examples:
        # BM25 인덱스 없으면 벡터 검색만 사용
        logger.warning("BM25 인덱스 없음, 벡터 검색만 사용")
        return search_similar(question, top_k=top_k, category=category, min_score=min_score)

    # BM25 점수 계산 (한국어 형태소 분석 사용)
    tokenizer = BM25KoreanTokenizer()
    tokenized_query = tokenizer.tokenize(question)
    bm25_scores = bm25_index.get_scores(tokenized_query)

    # BM25 점수 정규화 (0~1)
    max_bm25 = max(bm25_scores) if max(bm25_scores) > 0 else 1
    bm25_scores_normalized = bm25_scores / max_bm25

    # 2. 벡터 검색 (전체 결과)
    # 카테고리 필터 적용
    filtered_examples = bm25_examples
    if category:
        filtered_examples = [ex for ex in bm25_examples if ex['category'] == category]

    if not filtered_examples:
        logger.info(f"카테고리 필터 결과 없음: {category}")
        return []

    # 벡터 검색 (충분한 후보 확보)
    vector_results = search_similar(
        question=question,
        top_k=len(filtered_examples),  # 전체 후보
        category=category,
        min_score=0.0  # 임계값 미적용 (hybrid 점수로 필터링)
    )

    # 벡터 결과를 ID로 매핑
    vector_scores_by_id = {r['id']: r['score'] for r in vector_results}

    # 3. Hybrid 점수 계산
    hybrid_results = []
    effective_min_score = min_score if min_score is not None else DEFAULT_MIN_SCORE

    for i, ex in enumerate(bm25_examples):
        # 카테고리 필터
        if category and ex['category'] != category:
            continue

        # BM25 점수
        bm25_score = float(bm25_scores_normalized[i])

        # 벡터 점수 (없으면 0)
        vector_score = vector_scores_by_id.get(ex['id'], 0.0)

        # Hybrid 점수 계산
        hybrid_score = (bm25_weight * bm25_score) + (vector_weight * vector_score)

        # 최소 임계값 적용 (vector_score 기준)
        if vector_score < effective_min_score:
            continue

        hybrid_results.append({
            "id": ex['id'],
            "question": ex['question'],
            "query": ex['query'],
            "category": ex['category'],
            "tables": ex['tables'],
            "score": vector_score,  # 벡터 유사도 점수 유지
            "bm25_score": round(bm25_score, 3),
            "hybrid_score": round(hybrid_score, 3)
        })

    # Hybrid 점수로 정렬
    hybrid_results.sort(key=lambda x: x['hybrid_score'], reverse=True)

    logger.info(f"Hybrid 검색 완료: '{question[:30]}...' -> {len(hybrid_results[:top_k])}개 결과")
    return hybrid_results[:top_k]


def list_all_examples() -> list[dict[str, str | list[str]]]:
    """
    모든 데이터셋 목록 조회

    Returns:
        전체 데이터셋 리스트 [{"id": ..., "question": ..., "category": ..., "tables": ...}, ...]
    """
    collection = _get_collection()
    result = collection.get()

    examples = []
    for i, id in enumerate(result['ids']):
        metadata = result['metadatas'][i] if result['metadatas'] else {}
        # passage: 프리픽스 제거
        doc = result['documents'][i]
        question_text = doc[9:] if doc.startswith("passage: ") else doc
        examples.append({
            "id": id,
            "question": question_text,
            "query": metadata.get('query', ''),
            "category": metadata.get('category', ''),
            "tables": metadata.get('tables', '').split(',') if metadata.get('tables') else []
        })

    logger.info(f"전체 데이터셋 조회: {len(examples)}개")
    return examples


def delete_example(example_id: str) -> bool:
    """
    특정 데이터셋 삭제

    Args:
        example_id: 삭제할 데이터셋 ID

    Returns:
        삭제 성공 여부
    """
    collection = _get_collection()
    try:
        collection.delete(ids=[example_id])
        # BM25 인덱스 무효화
        invalidate_bm25_index()
        logger.info(f"데이터셋 삭제: {example_id}")
        return True
    except Exception as e:
        logger.error(f"데이터셋 삭제 실패: {example_id} - {e}")
        return False


def update_example(
    example_id: str,
    question: str = None,
    query: str = None,
    category: str = None,
    tables: list = None
) -> bool:
    """
    기존 데이터셋 수정

    Args:
        example_id: 수정할 데이터셋 ID
        question: 새 질문 (None이면 유지)
        query: 새 SQL 쿼리 (None이면 유지)
        category: 새 카테고리 (None이면 유지)
        tables: 새 테이블 목록 (None이면 유지)

    Returns:
        수정 성공 여부
    """
    collection = _get_collection()

    # 기존 예제 조회
    result = collection.get(ids=[example_id])
    if not result['ids']:
        logger.error(f"데이터셋을 찾을 수 없음: {example_id}")
        return False

    # 기존 값 가져오기 (passage: 프리픽스 제거)
    old_doc = result['documents'][0]
    old_question = old_doc[9:] if old_doc.startswith("passage: ") else old_doc
    old_metadata = result['metadatas'][0] if result['metadatas'] else {}

    # 새 값으로 업데이트 (None이면 기존 값 유지)
    new_question = question if question is not None else old_question
    new_metadata = {
        "query": query if query is not None else old_metadata.get("query", ""),
        "category": category if category is not None else old_metadata.get("category", "기타"),
        "tables": ",".join(tables) if tables is not None else old_metadata.get("tables", "")
    }

    # E5 모델은 passage: 프리픽스 필요
    collection.update(
        ids=[example_id],
        documents=[f"passage: {new_question}"],
        metadatas=[new_metadata]
    )

    # BM25 인덱스 무효화
    invalidate_bm25_index()

    logger.info(f"데이터셋 수정: {example_id}")
    return True


# 하위 호환성을 위한 re-export
from rag.formatter import format_examples_for_prompt
from rag.category import infer_category, CATEGORY_KEYWORDS
from rag.reranker import search_similar_with_rerank, search_hybrid_with_rerank
from rag.cache import warmup, is_warmed_up, get_cache_info, clear_cache


if __name__ == "__main__":
    # 테스트
    print("=== 벡터 스토어 테스트 ===")

    # 예제 추가
    add_example(
        question="오늘 매출 얼마야?",
        query="SELECT SUM(total_amount) FROM orders WHERE DATE(created_at) = CURDATE() AND status = 'paid'",
        category="매출",
        tables=["orders"]
    )

    # 검색 테스트
    results = search_similar("오늘 총 매출")
    print(f"\n검색 결과: {len(results)}개")
    for r in results:
        print(f"  - {r['question']} (유사도: {r['score']})")

    # 통계
    stats = get_collection_stats()
    print(f"\n통계: {stats}")
