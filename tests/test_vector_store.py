"""
벡터 스토어 모듈 테스트
"""
import os
import pytest
import tempfile
import shutil
from unittest.mock import patch, Mock


class TestVectorStoreBasic:
    """벡터 스토어 기본 기능 테스트"""

    @pytest.fixture
    def temp_db_path(self):
        """임시 ChromaDB 디렉토리"""
        temp_dir = tempfile.mkdtemp(prefix="test_chroma_")
        yield temp_dir
        shutil.rmtree(temp_dir, ignore_errors=True)

    @pytest.fixture
    def mock_collection(self):
        """ChromaDB 컬렉션 Mock"""
        collection = Mock()
        collection.count.return_value = 0
        collection.get.return_value = {'ids': [], 'documents': [], 'metadatas': []}
        collection.query.return_value = {
            'ids': [[]],
            'documents': [[]],
            'metadatas': [[]],
            'distances': [[]]
        }
        return collection

    def test_add_example(self, mock_collection):
        """데이터셋 추가 테스트"""
        with patch('rag.vector_store._get_collection', return_value=mock_collection):
            from rag.vector_store import add_example

            example_id = add_example(
                question="오늘 매출 얼마야?",
                query="SELECT SUM(price) FROM orders",
                category="매출",
                tables=["orders"]
            )

            # upsert가 호출되었는지 확인
            mock_collection.upsert.assert_called_once()
            assert example_id.startswith("ex_")

    def test_search_similar_empty_db(self, mock_collection):
        """빈 DB 검색 테스트"""
        mock_collection.count.return_value = 0

        with patch('rag.vector_store._get_collection', return_value=mock_collection):
            from rag.vector_store import search_similar

            results = search_similar("테스트 질문")
            assert results == []

    def test_search_similar_with_results(self, mock_collection):
        """검색 결과 반환 테스트"""
        mock_collection.count.return_value = 3
        mock_collection.query.return_value = {
            'ids': [['ex_0001', 'ex_0002']],
            'documents': [['passage: 오늘 매출', 'passage: 어제 매출']],
            'metadatas': [[
                {'query': 'SELECT 1', 'category': '매출', 'tables': 'orders'},
                {'query': 'SELECT 2', 'category': '매출', 'tables': 'orders'}
            ]],
            'distances': [[0.1, 0.3]]  # 코사인 거리
        }

        with patch('rag.vector_store._get_collection', return_value=mock_collection):
            from rag.vector_store import search_similar

            results = search_similar("오늘 매출", top_k=2)

            assert len(results) == 2
            assert results[0]['question'] == '오늘 매출'
            assert results[0]['score'] == 0.9  # 1 - 0.1

    def test_delete_example(self, mock_collection):
        """데이터셋 삭제 테스트"""
        with patch('rag.vector_store._get_collection', return_value=mock_collection):
            from rag.vector_store import delete_example

            result = delete_example("ex_0001")

            mock_collection.delete.assert_called_once_with(ids=["ex_0001"])
            assert result is True


class TestVectorStoreCaching:
    """캐싱 기능 테스트"""

    def test_get_cache_info(self):
        """캐시 정보 조회 테스트"""
        from rag.cache import get_cache_info

        info = get_cache_info()

        assert 'hits' in info
        assert 'misses' in info
        assert 'maxsize' in info
        assert 'currsize' in info
        assert 'hit_rate' in info

    def test_clear_cache(self):
        """캐시 클리어 테스트"""
        from rag.cache import clear_cache, get_cache_info

        clear_cache()
        info = get_cache_info()

        assert info['currsize'] == 0


class TestCategory:
    """카테고리 추론 테스트"""

    def test_infer_category_revenue(self):
        """매출 카테고리 추론"""
        from rag.category import infer_category

        assert infer_category("오늘 매출 얼마야?") == "매출"
        assert infer_category("결제 금액 조회") == "매출"
        assert infer_category("환불 현황") == "매출"

    def test_infer_category_product(self):
        """상품 카테고리 추론"""
        from rag.category import infer_category

        assert infer_category("상품 정보 조회") == "상품"
        assert infer_category("재고 확인") == "상품"
        assert infer_category("가격 조회") == "상품"

    def test_infer_category_order(self):
        """주문 카테고리 추론"""
        from rag.category import infer_category

        assert infer_category("주문 조회") == "주문"
        assert infer_category("예약 확인") == "주문"

    def test_infer_category_none(self):
        """카테고리 추론 실패"""
        from rag.category import infer_category

        assert infer_category("안녕하세요") is None
        assert infer_category("날씨 어때?") is None


class TestFormatter:
    """포맷터 테스트"""

    def test_format_examples_empty(self):
        """빈 예제 포맷팅"""
        from rag.formatter import format_examples_for_prompt

        result = format_examples_for_prompt([])
        assert "<sql_generation_guidelines>" in result

    def test_format_examples_without_guidelines(self):
        """가이드라인 없이 포맷팅"""
        from rag.formatter import format_examples_for_prompt

        result = format_examples_for_prompt([], include_guidelines=False)
        assert result == ""

    def test_format_examples_with_data(self):
        """예제 데이터 포맷팅"""
        from rag.formatter import format_examples_for_prompt

        examples = [
            {
                'question': '오늘 매출',
                'query': 'SELECT SUM(price) FROM orders',
                'score': 0.9,
                'category': '매출'
            }
        ]

        result = format_examples_for_prompt(examples)

        assert "<similar_query_examples>" in result
        assert "오늘 매출" in result
        assert "SELECT SUM(price)" in result
        assert "유사도: 90.0%" in result
