"""
RAG 데이터셋 관리 UI - Streamlit 기반

실행: python3 -m streamlit run rag/admin.py
"""

import logging
import os
from datetime import datetime
from logging.handlers import RotatingFileHandler

import streamlit as st
from rag.vector_store import (
    search_similar,
    list_all_examples,
    get_collection_stats,
)

# ============================================================
# 감사 로그 설정
# ============================================================
from config.constants import RAG_AUDIT_LOG_FILE, LOGS_DIR

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_DIR = os.path.join(PROJECT_ROOT, LOGS_DIR)
os.makedirs(LOG_DIR, exist_ok=True)
AUDIT_LOG_FILE = os.path.join(PROJECT_ROOT, RAG_AUDIT_LOG_FILE)

audit_logger = logging.getLogger("rag_audit")
audit_logger.setLevel(logging.INFO)

if not audit_logger.handlers:
    handler = RotatingFileHandler(
        AUDIT_LOG_FILE,
        maxBytes=5 * 1024 * 1024,  # 5MB
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter(
        "%(asctime)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    audit_logger.addHandler(handler)


def get_client_ip() -> str:
    """클라이언트 IP 추출 (프록시/로컬 환경 대응)"""
    try:
        # Streamlit >= 1.37: st.context.headers 사용
        headers = st.context.headers
        # 프록시 뒤에서는 X-Forwarded-For 헤더 확인
        forwarded = headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        # 직접 연결 시
        return headers.get("X-Real-Ip") or headers.get("Host", "unknown").split(":")[0]
    except Exception:
        return "unknown"


def log_access():
    """페이지 접속 로그 (세션당 1회)"""
    if "access_logged" not in st.session_state:
        ip = get_client_ip()
        audit_logger.info(f"ACCESS | ip={ip}")
        st.session_state.access_logged = True


st.set_page_config(
    page_title="NL2SQL Admin",
    page_icon="🤖",
    layout="wide",
)

# 접속 로그 기록
log_access()

st.title("NL2SQL Bot")

tab1, tab2, tab3 = st.tabs(["검색 테스트", "데이터셋 목록", "통계"])

# ============================================================
# 탭 1: 검색 테스트
# ============================================================
with tab1:
    st.header("검색 테스트")
    st.write("질문을 입력하면 유사한 데이터셋을 검색합니다.")

    search_query = st.text_input("질문 입력", placeholder="예: 오늘 매출 얼마야?")
    top_k = st.slider("검색 결과 수", min_value=1, max_value=10, value=3)

    if st.button("검색", key="search_btn"):
        if search_query.strip():
            with st.spinner("검색 중..."):
                results = search_similar(search_query, top_k=top_k)

            if results:
                st.success(f"{len(results)}개 결과 발견")
                for i, r in enumerate(results, 1):
                    with st.expander(f"[{i}] {r['question'][:50]}... (유사도: {r['score']:.1%})"):
                        st.markdown(f"**질문:** {r['question']}")
                        st.markdown(f"**카테고리:** {r['category']}")
                        st.markdown(f"**ID:** `{r['id']}`")
                        st.markdown("**SQL:**")
                        st.code(r['query'], language="sql")
                        if r['tables']:
                            st.markdown(f"**테이블:** {', '.join(r['tables'])}")
            else:
                st.warning("검색 결과가 없습니다. 데이터셋을 추가해주세요.")
        else:
            st.error("질문을 입력해주세요.")

# ============================================================
# 탭 2: 데이터셋 목록
# ============================================================
with tab2:
    st.header("데이터셋 목록")

    if st.button("목록 새로고침", key="refresh_list"):
        st.rerun()

    examples = list_all_examples()

    if not examples:
        st.info("저장된 데이터셋이 없습니다.")
    else:
        st.write(f"총 {len(examples)}개 데이터셋")

        # 카테고리 필터
        categories = sorted(set(ex['category'] for ex in examples if ex['category']))
        selected_category = st.selectbox(
            "카테고리 필터",
            ["전체"] + categories,
        )

        filtered = examples
        if selected_category != "전체":
            filtered = [ex for ex in examples if ex['category'] == selected_category]

        for ex in filtered:
            with st.expander(f"[{ex['id']}] {ex['question'][:60]}..."):
                st.markdown(f"**카테고리:** {ex['category']}")
                st.markdown("**SQL:**")
                st.code(ex['query'], language="sql")
                if ex['tables']:
                    st.markdown(f"**테이블:** {', '.join(ex['tables'])}")

# ============================================================
# 탭 3: 통계
# ============================================================
with tab3:
    st.header("통계")

    stats = get_collection_stats()

    col1, col2 = st.columns(2)

    with col1:
        st.metric("총 데이터셋 수", stats['total_examples'])
        st.metric("컬렉션 이름", stats['collection_name'])

    with col2:
        st.info(f"**DB 경로:** `{stats['db_path']}`")
        st.info(f"**임베딩 모델:** `{stats['embedding_model']}`")

    st.divider()

    # 카테고리별 통계
    examples = list_all_examples()
    if examples:
        category_counts = {}
        for ex in examples:
            cat = ex['category'] or "기타"
            category_counts[cat] = category_counts.get(cat, 0) + 1

        st.subheader("카테고리별 데이터셋 수")
        for cat, count in sorted(category_counts.items(), key=lambda x: -x[1]):
            st.write(f"- **{cat}**: {count}개")
