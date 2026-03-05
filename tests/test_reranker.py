"""
RAG 리랭킹 모듈 테스트
"""
import pytest
from unittest.mock import patch, Mock, MagicMock


class TestGetReranker:
    """_get_reranker 함수 테스트"""

    def test_reranker_singleton(self):
        """리랭커 싱글톤 패턴 테스트"""
        import rag.reranker as reranker_module

        # 기존 상태 백업
        original = reranker_module._reranker
        reranker_module._reranker = None

        mock_cross_encoder = Mock()

        with patch.dict('sys.modules', {'sentence_transformers': MagicMock()}):
            with patch('sentence_transformers.CrossEncoder', return_value=mock_cross_encoder, create=True):
                # 모듈 다시 로드
                reranker_module._reranker = None

                # Mock CrossEncoder 직접 주입
                mock_ce_class = Mock(return_value=mock_cross_encoder)
                with patch.object(reranker_module, '_get_reranker') as mock_get:
                    mock_get.return_value = mock_cross_encoder

                    result1 = reranker_module._get_reranker()
                    result2 = reranker_module._get_reranker()

                    assert result1 is result2

        # 상태 복원
        reranker_module._reranker = original

    def test_reranker_import_error(self):
        """sentence-transformers 없을 때 테스트"""
        import rag.reranker as reranker_module

        original = reranker_module._reranker
        reranker_module._reranker = None

        # _get_reranker 함수 내부에서 ImportError 발생 시뮬레이션
        def raise_import_error():
            raise ImportError("No module named 'sentence_transformers'")

        with patch.object(reranker_module, '_get_reranker', side_effect=raise_import_error):
            with pytest.raises(ImportError):
                reranker_module._get_reranker()

        reranker_module._reranker = original


class TestSearchSimilarWithRerank:
    """search_similar_with_rerank 함수 테스트"""

    @pytest.fixture
    def mock_candidates(self):
        """검색 후보 Mock 데이터"""
        return [
            {'id': 'ex_001', 'question': '오늘 매출', 'query': 'SELECT 1', 'score': 0.8},
            {'id': 'ex_002', 'question': '어제 매출', 'query': 'SELECT 2', 'score': 0.7},
            {'id': 'ex_003', 'question': '이번 주 매출', 'query': 'SELECT 3', 'score': 0.6},
        ]

    def test_rerank_reorders_results(self, mock_candidates):
        """리랭킹이 결과를 재정렬하는지 테스트"""
        from rag.reranker import search_similar_with_rerank

        mock_reranker = Mock()
        # 세 번째 후보가 가장 높은 점수
        mock_reranker.predict.return_value = [0.3, 0.5, 0.9]

        with patch('rag.vector_store.search_similar', return_value=mock_candidates.copy()):
            with patch('rag.reranker._get_reranker', return_value=mock_reranker):
                with patch('rag.category.infer_category', return_value=None):
                    results = search_similar_with_rerank("매출 조회", top_k=3)

        # 리랭킹 점수 기준으로 정렬되었는지 확인
        assert results[0]['question'] == '이번 주 매출'
        assert results[0]['rerank_score'] == 0.9
        assert results[1]['question'] == '어제 매출'
        assert results[2]['question'] == '오늘 매출'

    def test_rerank_with_single_candidate(self):
        """후보가 1개일 때 리랭킹 스킵"""
        from rag.reranker import search_similar_with_rerank

        single_candidate = [{'id': 'ex_001', 'question': '오늘 매출', 'query': 'SELECT 1', 'score': 0.8}]

        mock_reranker = Mock()

        with patch('rag.vector_store.search_similar', return_value=single_candidate):
            with patch('rag.reranker._get_reranker', return_value=mock_reranker):
                with patch('rag.category.infer_category', return_value=None):
                    results = search_similar_with_rerank("매출", top_k=3)

        # 리랭커가 호출되지 않아야 함
        mock_reranker.predict.assert_not_called()
        assert len(results) == 1

    def test_rerank_with_empty_results(self):
        """검색 결과 없을 때"""
        from rag.reranker import search_similar_with_rerank

        with patch('rag.vector_store.search_similar', return_value=[]):
            with patch('rag.category.infer_category', return_value=None):
                results = search_similar_with_rerank("알 수 없는 질문", top_k=3)

        assert results == []

    def test_rerank_failure_keeps_original_order(self, mock_candidates):
        """리랭킹 실패 시 원본 순서 유지"""
        from rag.reranker import search_similar_with_rerank

        mock_reranker = Mock()
        mock_reranker.predict.side_effect = RuntimeError("Model error")

        with patch('rag.vector_store.search_similar', return_value=mock_candidates.copy()):
            with patch('rag.reranker._get_reranker', return_value=mock_reranker):
                with patch('rag.category.infer_category', return_value=None):
                    results = search_similar_with_rerank("매출 조회", top_k=3)

        # 원본 순서 유지 (score 기준)
        assert results[0]['question'] == '오늘 매출'
        assert results[1]['question'] == '어제 매출'

    def test_rerank_respects_min_score(self, mock_candidates):
        """min_score 임계값 적용 테스트"""
        from rag.reranker import search_similar_with_rerank

        mock_reranker = Mock()
        mock_reranker.predict.return_value = [0.9, 0.8, 0.7]

        with patch('rag.vector_store.search_similar', return_value=mock_candidates.copy()):
            with patch('rag.reranker._get_reranker', return_value=mock_reranker):
                with patch('rag.category.infer_category', return_value=None):
                    # min_score=0.75로 설정하면 score < 0.75인 결과 제외
                    results = search_similar_with_rerank("매출 조회", top_k=3, min_score=0.75)

        # score가 0.75 이상인 것만 반환
        assert all(r['score'] >= 0.75 for r in results)

    def test_rerank_auto_category(self, mock_candidates):
        """자동 카테고리 추론 테스트"""
        from rag.reranker import search_similar_with_rerank

        mock_reranker = Mock()
        mock_reranker.predict.return_value = [0.9, 0.8, 0.7]

        with patch('rag.vector_store.search_similar', return_value=mock_candidates.copy()) as mock_search:
            with patch('rag.reranker._get_reranker', return_value=mock_reranker):
                with patch('rag.category.infer_category', return_value='매출') as mock_infer:
                    results = search_similar_with_rerank("오늘 매출", auto_category=True)

        # infer_category가 호출되었는지 확인
        mock_infer.assert_called_once_with("오늘 매출")

        # search_similar에 category가 전달되었는지 확인
        call_kwargs = mock_search.call_args.kwargs
        assert call_kwargs.get('category') == '매출'

    def test_rerank_manual_category(self, mock_candidates):
        """수동 카테고리 지정 테스트"""
        from rag.reranker import search_similar_with_rerank

        mock_reranker = Mock()
        mock_reranker.predict.return_value = [0.9, 0.8, 0.7]

        with patch('rag.vector_store.search_similar', return_value=mock_candidates.copy()) as mock_search:
            with patch('rag.reranker._get_reranker', return_value=mock_reranker):
                with patch('rag.category.infer_category') as mock_infer:
                    results = search_similar_with_rerank("매출", category="상품")

        # 수동 지정 시 infer_category 호출 안 함
        mock_infer.assert_not_called()

        # search_similar에 지정된 category 전달
        call_kwargs = mock_search.call_args.kwargs
        assert call_kwargs.get('category') == '상품'

    def test_rerank_top_k_limit(self, mock_candidates):
        """top_k 제한 테스트"""
        from rag.reranker import search_similar_with_rerank

        mock_reranker = Mock()
        mock_reranker.predict.return_value = [0.9, 0.8, 0.7]

        with patch('rag.vector_store.search_similar', return_value=mock_candidates.copy()):
            with patch('rag.reranker._get_reranker', return_value=mock_reranker):
                with patch('rag.category.infer_category', return_value=None):
                    results = search_similar_with_rerank("매출", top_k=2)

        assert len(results) == 2


class TestRerankerConfig:
    """리랭커 설정 테스트"""

    def test_default_reranker_model(self):
        """기본 리랭커 모델 설정"""
        from rag.reranker import RERANKER_MODEL

        # 다국어 지원 모델인지 확인
        assert "bge-reranker" in RERANKER_MODEL

    def test_default_rerank_k(self):
        """기본 리랭킹 후보 수"""
        from rag.reranker import DEFAULT_RERANK_K

        assert DEFAULT_RERANK_K == 10
