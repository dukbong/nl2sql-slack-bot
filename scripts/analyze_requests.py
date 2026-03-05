#!/usr/bin/env python3
"""
요청 패턴 분석 스크립트

request_log.jsonl과 query_log.jsonl을 분석하여
무관 요청 비율과 패턴을 추출합니다.

사용법:
    python scripts/analyze_requests.py
    python scripts/analyze_requests.py --days 14
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path


def load_jsonl(file_path: str) -> list[dict]:
    """JSONL 파일 로드"""
    if not os.path.exists(file_path):
        return []

    entries = []
    with open(file_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return entries


def filter_by_date(entries: list[dict], days: int) -> list[dict]:
    """최근 N일 데이터만 필터링"""
    if days <= 0:
        return entries

    cutoff = datetime.now() - timedelta(days=days)
    filtered = []
    for entry in entries:
        try:
            ts = datetime.fromisoformat(entry.get('timestamp', ''))
            if ts >= cutoff:
                filtered.append(entry)
        except (ValueError, TypeError):
            continue
    return filtered


def analyze_requests(request_log: list[dict], query_log: list[dict]) -> dict:
    """
    요청 패턴 분석

    Returns:
        분석 결과 딕셔너리
    """
    # 기본 통계
    total_requests = len(request_log)

    if total_requests == 0:
        return {
            "total_requests": 0,
            "message": "분석할 요청이 없습니다."
        }

    # query_log에서 request_id 기준 RAG 매칭 정보 추출
    query_by_request_id = {
        entry.get('request_id'): entry
        for entry in query_log
        if entry.get('request_id')
    }

    # RAG 매칭 분석
    rag_matched_count = 0
    rag_not_matched_count = 0
    rag_scores = []

    for req in request_log:
        request_id = req.get('request_id')
        if request_id in query_by_request_id:
            query_entry = query_by_request_id[request_id]
            if query_entry.get('rag_matched'):
                rag_matched_count += 1
                score = query_entry.get('rag_top_score')
                if score is not None:
                    rag_scores.append(score)
            else:
                rag_not_matched_count += 1
        else:
            # query_log에 없는 경우 (에러 또는 빈 응답)
            rag_not_matched_count += 1

    # 잠재적 무관 요청: RAG 매칭 실패한 요청
    potential_irrelevant = rag_not_matched_count
    irrelevant_ratio = potential_irrelevant / total_requests * 100 if total_requests > 0 else 0

    # 쿼리 길이 분포
    query_lengths = [req.get('query_length', 0) for req in request_log]
    avg_query_length = sum(query_lengths) / len(query_lengths) if query_lengths else 0

    # 파일 첨부 비율
    with_files = sum(1 for req in request_log if req.get('has_files'))
    files_ratio = with_files / total_requests * 100 if total_requests > 0 else 0

    # 사용자별 요청 수
    user_counts = Counter(req.get('user_id') for req in request_log)
    top_users = user_counts.most_common(10)

    # RAG 미매칭 쿼리 샘플 (잠재적 무관 요청)
    unmatched_queries = []
    for req in request_log:
        request_id = req.get('request_id')
        if request_id not in query_by_request_id:
            unmatched_queries.append(req.get('query', '')[:100])
        elif not query_by_request_id[request_id].get('rag_matched'):
            unmatched_queries.append(req.get('query', '')[:100])

    # 자주 나타나는 미매칭 패턴 (단어 기반)
    word_counter = Counter()
    for query in unmatched_queries:
        words = query.split()
        for word in words:
            if len(word) > 1:  # 1글자 제외
                word_counter[word] += 1

    return {
        "total_requests": total_requests,
        "rag_matched_count": rag_matched_count,
        "rag_not_matched_count": rag_not_matched_count,
        "potential_irrelevant_ratio": round(irrelevant_ratio, 2),
        "avg_query_length": round(avg_query_length, 1),
        "files_ratio": round(files_ratio, 2),
        "avg_rag_score": round(sum(rag_scores) / len(rag_scores), 4) if rag_scores else None,
        "unique_users": len(user_counts),
        "top_users": top_users,
        "unmatched_query_samples": unmatched_queries[:20],
        "common_unmatched_words": word_counter.most_common(20),
        "recommendation": (
            "필터링 구현 권장" if irrelevant_ratio >= 10 else "현상 유지 권장"
        )
    }


def print_report(result: dict) -> None:
    """분석 결과 출력"""
    print("\n" + "=" * 60)
    print("📊 요청 패턴 분석 리포트")
    print("=" * 60)

    if result.get("message"):
        print(f"\n{result['message']}")
        return

    print(f"\n📈 기본 통계")
    print(f"  - 총 요청 수: {result['total_requests']:,}건")
    print(f"  - 고유 사용자 수: {result['unique_users']}명")
    print(f"  - 평균 쿼리 길이: {result['avg_query_length']}자")
    print(f"  - 파일 첨부 비율: {result['files_ratio']}%")

    print(f"\n🔍 RAG 매칭 분석")
    print(f"  - RAG 매칭 성공: {result['rag_matched_count']:,}건")
    print(f"  - RAG 매칭 실패: {result['rag_not_matched_count']:,}건")
    print(f"  - 잠재적 무관 요청 비율: {result['potential_irrelevant_ratio']}%")
    if result['avg_rag_score']:
        print(f"  - 평균 RAG 점수: {result['avg_rag_score']}")

    print(f"\n👥 상위 사용자")
    for user_id, count in result['top_users'][:5]:
        print(f"  - {user_id}: {count}건")

    if result['common_unmatched_words']:
        print(f"\n🔤 미매칭 쿼리에서 자주 등장하는 단어")
        for word, count in result['common_unmatched_words'][:10]:
            print(f"  - '{word}': {count}회")

    if result['unmatched_query_samples']:
        print(f"\n📝 미매칭 쿼리 샘플 (상위 10개)")
        for i, query in enumerate(result['unmatched_query_samples'][:10], 1):
            print(f"  {i}. {query}")

    print(f"\n💡 권장 사항: {result['recommendation']}")
    if result['potential_irrelevant_ratio'] >= 10:
        print("    → 무관 요청 비율이 10% 이상이므로 필터링 구현을 고려하세요.")
    else:
        print("    → 무관 요청 비율이 낮으므로 현재 상태를 유지해도 됩니다.")

    print("\n" + "=" * 60)


def main():
    parser = argparse.ArgumentParser(description='요청 패턴 분석')
    parser.add_argument('--days', type=int, default=14, help='분석할 기간 (일)')
    parser.add_argument('--json', action='store_true', help='JSON 형식으로 출력')
    args = parser.parse_args()

    # 프로젝트 루트 경로
    project_root = Path(__file__).parent.parent

    # 로그 파일 경로
    request_log_path = project_root / "logs" / "request_log.jsonl"
    query_log_path = project_root / "logs" / "query_log.jsonl"

    # 데이터 로드
    request_log = load_jsonl(str(request_log_path))
    query_log = load_jsonl(str(query_log_path))

    print(f"📂 로드된 데이터: request_log {len(request_log)}건, query_log {len(query_log)}건")

    # 날짜 필터링
    if args.days > 0:
        request_log = filter_by_date(request_log, args.days)
        query_log = filter_by_date(query_log, args.days)
        print(f"📅 최근 {args.days}일 데이터: request_log {len(request_log)}건, query_log {len(query_log)}건")

    # 분석 수행
    result = analyze_requests(request_log, query_log)

    # 결과 출력
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_report(result)

    # 권장 사항에 따른 종료 코드
    if result.get('potential_irrelevant_ratio', 0) >= 10:
        sys.exit(1)  # 필터링 필요
    sys.exit(0)  # 현상 유지


if __name__ == "__main__":
    main()
