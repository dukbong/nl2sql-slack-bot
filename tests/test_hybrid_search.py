"""
Hybrid Search 테스트
"""
import pytest


class TestHybridSearchConfig:
    """Hybrid Search 설정 테스트"""

    def test_hybrid_config_exists(self):
        """Hybrid 설정이 constants에 존재하는지 확인"""
        from config.constants import (
            RAG_HYBRID_ENABLED,
            RAG_HYBRID_BM25_WEIGHT,
            RAG_HYBRID_VECTOR_WEIGHT,
        )

        assert isinstance(RAG_HYBRID_ENABLED, bool)
        assert 0 <= RAG_HYBRID_BM25_WEIGHT <= 1
        assert 0 <= RAG_HYBRID_VECTOR_WEIGHT <= 1
        # 가중치 합이 1
        assert RAG_HYBRID_BM25_WEIGHT + RAG_HYBRID_VECTOR_WEIGHT == 1.0

    def test_threshold_values(self):
        """임계값이 올바르게 설정되었는지 확인"""
        from config.constants import RAG_MIN_SCORE

        # 2단계 최종 임계값: 0.7
        assert RAG_MIN_SCORE == 0.7


class TestBM25Index:
    """BM25 인덱스 테스트"""

    def test_invalidate_bm25_index(self):
        """BM25 인덱스 무효화 테스트"""
        from rag.vector_store import invalidate_bm25_index

        # 무효화 호출 (에러 없이 실행되어야 함)
        invalidate_bm25_index()

        # 전역 변수가 None이어야 함
        from rag import vector_store
        assert vector_store._bm25_index is None
        assert vector_store._bm25_examples is None


class TestHybridSearch:
    """Hybrid Search 함수 테스트"""

    def test_search_hybrid_import(self):
        """search_hybrid 함수가 임포트 가능한지 확인"""
        from rag.vector_store import search_hybrid
        assert callable(search_hybrid)

    def test_search_hybrid_with_rerank_import(self):
        """search_hybrid_with_rerank 함수가 임포트 가능한지 확인"""
        from rag.reranker import search_hybrid_with_rerank
        assert callable(search_hybrid_with_rerank)

    def test_search_hybrid_returns_list(self):
        """search_hybrid가 리스트를 반환하는지 확인"""
        from rag.vector_store import search_hybrid

        # 빈 DB에서도 리스트를 반환해야 함
        results = search_hybrid("테스트 쿼리")
        assert isinstance(results, list)


class TestRerankerThreshold:
    """Reranker 임계값 테스트"""

    def test_reranker_first_stage_threshold(self):
        """1단계 후보 선정 임계값이 0.5인지 확인"""
        import ast
        from pathlib import Path

        # reranker.py 파일에서 min_score=0.5 확인
        reranker_path = Path(__file__).parent.parent / "rag" / "reranker.py"
        content = reranker_path.read_text()

        # min_score=0.5가 있는지 확인
        assert "min_score=0.5" in content
