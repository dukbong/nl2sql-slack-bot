"""
RAG 인터페이스 모듈

임베딩 및 리랭킹 모델의 Protocol을 정의합니다.
커스텀 모델 주입을 위한 인터페이스로 사용됩니다.
"""
from typing import Protocol, List, Tuple, runtime_checkable


@runtime_checkable
class EmbeddingProvider(Protocol):
    """임베딩 모델 인터페이스

    텍스트를 벡터로 변환하는 모델이 구현해야 하는 인터페이스입니다.

    Example:
        class CustomEmbedding:
            def embed(self, texts: List[str]) -> List[List[float]]:
                # 커스텀 임베딩 로직
                return [[0.1, 0.2, ...] for _ in texts]

        from rag.vector_store import set_embedding_provider
        set_embedding_provider(CustomEmbedding())
    """

    def embed(self, texts: List[str]) -> List[List[float]]:
        """텍스트를 벡터로 변환

        Args:
            texts: 임베딩할 텍스트 리스트

        Returns:
            각 텍스트에 대한 임베딩 벡터 리스트
        """
        ...


@runtime_checkable
class Reranker(Protocol):
    """리랭킹 모델 인터페이스

    질문-문서 쌍의 관련도 점수를 계산하는 모델이 구현해야 하는 인터페이스입니다.

    Example:
        class CustomReranker:
            def predict(self, pairs: List[Tuple[str, str]]) -> List[float]:
                # 커스텀 리랭킹 로직
                return [0.9, 0.7, 0.3]

        from rag.reranker import set_reranker
        set_reranker(CustomReranker())
    """

    def predict(self, pairs: List[Tuple[str, str]]) -> List[float]:
        """질문-문서 쌍의 관련도 점수 계산

        Args:
            pairs: (질문, 문서) 튜플 리스트

        Returns:
            각 쌍에 대한 관련도 점수 리스트 (높을수록 관련성 높음)
        """
        ...


class SentenceTransformerEmbedding:
    """Sentence Transformers 기반 임베딩 구현체

    기본 임베딩 모델로 사용됩니다.
    """

    def __init__(self, model_name: str = "intfloat/multilingual-e5-large"):
        """
        Args:
            model_name: Hugging Face 모델 이름
        """
        self.model_name = model_name
        self._model = None

    def _load_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self.model_name)

    def embed(self, texts: List[str]) -> List[List[float]]:
        """텍스트를 벡터로 변환"""
        self._load_model()
        embeddings = self._model.encode(texts, convert_to_numpy=True)
        return embeddings.tolist()


class CrossEncoderReranker:
    """Cross-Encoder 기반 리랭커 구현체

    기본 리랭킹 모델로 사용됩니다.
    """

    def __init__(self, model_name: str = "BAAI/bge-reranker-v2-m3"):
        """
        Args:
            model_name: Hugging Face 모델 이름
        """
        self.model_name = model_name
        self._model = None

    def _load_model(self):
        if self._model is None:
            from sentence_transformers import CrossEncoder
            self._model = CrossEncoder(self.model_name)

    def predict(self, pairs: List[Tuple[str, str]]) -> List[float]:
        """질문-문서 쌍의 관련도 점수 계산"""
        self._load_model()
        scores = self._model.predict(pairs)
        return [float(s) for s in scores]
