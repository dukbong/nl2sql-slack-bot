"""RAG (Retrieval-Augmented Generation) 모듈

벡터 검색, 리랭킹, 캐싱, 카테고리 추론 기능을 제공합니다.
"""

# 공개 API
__all__ = [
    # 핵심 기능 (vector_store)
    'add_example',
    'search_similar',
    'get_collection_stats',
    'list_all_examples',
    'delete_example',
    'update_example',
    'get_categories',
    'delete_all_examples',
    # 포맷팅 (formatter)
    'format_examples_for_prompt',
    # 리랭킹 (reranker)
    'search_similar_with_rerank',
    # 캐싱 (cache)
    'warmup',
    'is_warmed_up',
    'get_cache_info',
    'clear_cache',
    # 카테고리 (category)
    'infer_category',
    'infer_category_embedding',
    'CATEGORY_KEYWORDS',
]


def __getattr__(name):
    """지연 임포트: chromadb가 설치되지 않은 환경에서도 모듈 로드 가능"""
    if name in __all__:
        if name in ('add_example', 'search_similar', 'get_collection_stats',
                    'list_all_examples', 'delete_example', 'update_example',
                    'get_categories', 'delete_all_examples'):
            from . import vector_store
            return getattr(vector_store, name)
        elif name == 'format_examples_for_prompt':
            from . import formatter
            return getattr(formatter, name)
        elif name == 'search_similar_with_rerank':
            from . import reranker
            return getattr(reranker, name)
        elif name in ('warmup', 'is_warmed_up', 'get_cache_info', 'clear_cache'):
            from . import cache
            return getattr(cache, name)
        elif name in ('infer_category', 'infer_category_embedding', 'CATEGORY_KEYWORDS'):
            from . import category
            return getattr(category, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
