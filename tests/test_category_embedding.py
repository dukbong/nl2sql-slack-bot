"""
임베딩 기반 카테고리 분류 테스트
"""
import pytest
import numpy as np
from unittest.mock import patch, Mock


class TestInferCategoryEmbedding:
    """infer_category_embedding 함수 테스트"""

    @pytest.fixture(autouse=True)
    def reset_cache(self):
        """각 테스트 전후로 캐시 초기화"""
        import rag.category as category_module
        original = category_module._category_centroids.copy()
        category_module._category_centroids = {}
        yield
        category_module._category_centroids = original

    @pytest.fixture
    def mock_embedding_fn(self):
        """임베딩 함수 Mock"""
        def embedding_fn(texts):
            # 텍스트에 따라 다른 벡터 반환
            embeddings = []
            for text in texts:
                if "매출" in text or "결제" in text:
                    embeddings.append([1.0, 0.0, 0.0])
                elif "상품" in text or "재고" in text:
                    embeddings.append([0.0, 1.0, 0.0])
                elif "주문" in text or "예약" in text:
                    embeddings.append([0.0, 0.0, 1.0])
                else:
                    embeddings.append([0.33, 0.33, 0.33])
            return embeddings
        return embedding_fn

    def test_infer_category_embedding_revenue(self, mock_embedding_fn):
        """매출 카테고리 임베딩 추론"""
        from rag.category import infer_category_embedding

        with patch('rag.vector_store._get_embedding_function', return_value=mock_embedding_fn):
            result = infer_category_embedding("오늘 매출 얼마야?")

        assert result == "매출"

    def test_infer_category_embedding_product(self, mock_embedding_fn):
        """상품 카테고리 임베딩 추론"""
        from rag.category import infer_category_embedding

        with patch('rag.vector_store._get_embedding_function', return_value=mock_embedding_fn):
            result = infer_category_embedding("상품 재고 확인")

        assert result == "상품"

    def test_infer_category_embedding_order(self, mock_embedding_fn):
        """주문 카테고리 임베딩 추론"""
        from rag.category import infer_category_embedding

        with patch('rag.vector_store._get_embedding_function', return_value=mock_embedding_fn):
            result = infer_category_embedding("주문 예약 확인")

        assert result == "주문"

    def test_infer_category_embedding_below_threshold(self):
        """임계값 미달 시 None 반환"""
        import rag.category as category_module
        from rag.category import infer_category_embedding

        # 캐시 강제 초기화
        category_module._category_centroids = {}

        call_count = [0]

        # centroid와 질문 임베딩이 직교하도록 설정
        def orthogonal_fn(texts):
            call_count[0] += 1
            # centroid 계산 시 (여러 카테고리 예제들)
            if call_count[0] <= 9:  # 9개 카테고리
                return [[1.0, 0.0, 0.0] for _ in texts]
            # 질문 임베딩 시 - centroid와 직교
            return [[0.0, 1.0, 0.0] for _ in texts]

        with patch('rag.vector_store._get_embedding_function', return_value=orthogonal_fn):
            result = infer_category_embedding("알 수 없는 질문", threshold=0.5)

        assert result is None

    def test_infer_category_embedding_custom_threshold(self):
        """커스텀 임계값 테스트"""
        import rag.category as category_module
        from rag.category import infer_category_embedding

        # 캐시 강제 초기화
        category_module._category_centroids = {}

        call_count = [0]

        def threshold_test_fn(texts):
            call_count[0] += 1
            # centroid 계산 시 - 각 카테고리별로 같은 벡터
            if call_count[0] <= 9:  # 9개 카테고리의 예제들
                return [[1.0, 0.0, 0.0] for _ in texts]
            # 질문 임베딩 시 - centroid와 50% 유사 (0.6 정도)
            return [[0.6, 0.8, 0.0] for _ in texts]

        with patch('rag.vector_store._get_embedding_function', return_value=threshold_test_fn):
            # 낮은 임계값으로 결과 반환 (유사도 0.6 > 0.1)
            result_low = infer_category_embedding("뭔가 질문", threshold=0.1)

        # 캐시 초기화 및 call_count 리셋
        category_module._category_centroids = {}
        call_count[0] = 0

        with patch('rag.vector_store._get_embedding_function', return_value=threshold_test_fn):
            # 높은 임계값으로 None 반환 (유사도 0.6 < 0.99)
            result_high = infer_category_embedding("뭔가 질문", threshold=0.99)

        assert result_low is not None
        assert result_high is None

    def test_category_centroid_caching(self, mock_embedding_fn):
        """카테고리 centroid 캐싱 테스트"""
        import rag.category as category_module
        from rag.category import infer_category_embedding

        with patch('rag.vector_store._get_embedding_function', return_value=mock_embedding_fn):
            # 첫 번째 호출: centroid 계산
            infer_category_embedding("매출")
            centroids_after_first = len(category_module._category_centroids)

            # 두 번째 호출: 캐시 사용
            infer_category_embedding("상품")
            centroids_after_second = len(category_module._category_centroids)

        # centroid 수가 동일해야 함 (재계산 없음)
        assert centroids_after_first == centroids_after_second
        assert centroids_after_first > 0


class TestComputeCategoryCentroids:
    """_compute_category_centroids 함수 테스트"""

    @pytest.fixture(autouse=True)
    def reset_cache(self):
        """각 테스트 전후로 캐시 초기화"""
        import rag.category as category_module
        original = category_module._category_centroids.copy()
        category_module._category_centroids = {}
        yield
        category_module._category_centroids = original

    def test_compute_centroids_for_all_categories(self):
        """모든 카테고리에 대해 centroid 계산"""
        import rag.category as category_module
        from rag.category import _compute_category_centroids, CATEGORY_EXAMPLES

        def mock_embedding_fn(texts):
            return [[0.5, 0.5, 0.5] for _ in texts]

        with patch('rag.vector_store._get_embedding_function', return_value=mock_embedding_fn):
            _compute_category_centroids()

        # 모든 카테고리에 대해 centroid가 계산되었는지 확인
        assert len(category_module._category_centroids) == len(CATEGORY_EXAMPLES)

    def test_centroid_is_mean_of_embeddings(self):
        """centroid가 임베딩의 평균인지 확인"""
        import rag.category as category_module
        from rag.category import _compute_category_centroids

        call_count = [0]

        def mock_embedding_fn(texts):
            call_count[0] += 1
            # 매출 카테고리의 경우 특정 벡터 반환
            if call_count[0] == 1:  # 첫 번째 카테고리
                return [
                    [1.0, 0.0, 0.0],
                    [0.0, 1.0, 0.0],
                    [0.0, 0.0, 1.0],
                    [1.0, 1.0, 0.0],
                    [0.0, 1.0, 1.0]
                ]
            return [[0.5, 0.5, 0.5] for _ in texts]

        with patch('rag.vector_store._get_embedding_function', return_value=mock_embedding_fn):
            _compute_category_centroids()

        # 첫 번째 카테고리의 centroid가 평균인지 확인
        first_cat = list(category_module._category_centroids.keys())[0]
        centroid = category_module._category_centroids[first_cat]

        # 평균 계산: [0.4, 0.6, 0.4]
        expected = np.array([0.4, 0.6, 0.4])
        np.testing.assert_array_almost_equal(centroid, expected, decimal=5)


class TestCosineSimilarity:
    """_cosine_similarity 함수 테스트"""

    def test_identical_vectors(self):
        """동일 벡터의 유사도는 1.0"""
        from rag.category import _cosine_similarity

        a = np.array([1.0, 2.0, 3.0])
        b = np.array([1.0, 2.0, 3.0])

        similarity = _cosine_similarity(a, b)
        assert abs(similarity - 1.0) < 0.0001

    def test_orthogonal_vectors(self):
        """직교 벡터의 유사도는 0.0"""
        from rag.category import _cosine_similarity

        a = np.array([1.0, 0.0, 0.0])
        b = np.array([0.0, 1.0, 0.0])

        similarity = _cosine_similarity(a, b)
        assert abs(similarity - 0.0) < 0.0001

    def test_opposite_vectors(self):
        """반대 벡터의 유사도는 -1.0"""
        from rag.category import _cosine_similarity

        a = np.array([1.0, 0.0, 0.0])
        b = np.array([-1.0, 0.0, 0.0])

        similarity = _cosine_similarity(a, b)
        assert abs(similarity - (-1.0)) < 0.0001

    def test_zero_vector(self):
        """영벡터가 있으면 0.0 반환"""
        from rag.category import _cosine_similarity

        a = np.array([0.0, 0.0, 0.0])
        b = np.array([1.0, 2.0, 3.0])

        similarity = _cosine_similarity(a, b)
        assert similarity == 0.0


class TestClearCategoryCache:
    """clear_category_cache 함수 테스트"""

    def test_clear_cache(self):
        """캐시 클리어 테스트"""
        import rag.category as category_module
        from rag.category import clear_category_cache

        # 캐시에 데이터 추가
        category_module._category_centroids = {'test': np.array([1.0, 2.0, 3.0])}

        clear_category_cache()

        assert len(category_module._category_centroids) == 0
