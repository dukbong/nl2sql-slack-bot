#!/usr/bin/env python3
"""
피드백 자동 수집 Job

Slack에서 반응이 달린 nl2sql 응답을 수집하여 queries.yaml에 추가하고
Vector DB를 동기화합니다.

실행 흐름:
1. OAuth 스코프 확인
2. Slack API로 지정 시간 내 @nl2sql 멘션 수집
3. 반응 있는 응답만 필터링
4. 질문 + SQL 쿼리 추출
5. queries.yaml 백업 생성
6. Enriched YAML 형식으로 추가
7. Vector DB 마이그레이션 실행
8. 결과 로깅

사용법:
    python scripts/run_feedback_job.py
    python scripts/run_feedback_job.py --hours 48
    python scripts/run_feedback_job.py --dry-run
    python scripts/run_feedback_job.py --skip-migrate

Cron 설정:
    59 23 * * * cd /path/to/nl2sql-slack-bot && .venv/bin/python scripts/run_feedback_job.py >> logs/feedback_cron.log 2>&1
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from typing import Dict, Any


from dotenv import load_dotenv

# cron 환경에서도 환경변수가 로드되도록 즉시 실행
load_dotenv()

# 프로젝트 루트를 path에 추가
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from config.constants import (
    FEEDBACK_ENABLED,
    FEEDBACK_LOOKBACK_HOURS,
    FEEDBACK_MIN_REACTIONS,
    FEEDBACK_CHANNEL_ID,
    FEEDBACK_LOG_FILE,
)

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(name)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('feedback_job')


def log_result(result: Dict[str, Any], log_file: str = FEEDBACK_LOG_FILE):
    """결과를 JSONL 로그 파일에 기록"""
    log_path = os.path.join(PROJECT_ROOT, log_file)

    with open(log_path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(result, ensure_ascii=False, default=str) + '\n')

    logger.info(f"로그 기록: {log_path}")


def run_feedback_job(
    lookback_hours: int = FEEDBACK_LOOKBACK_HOURS,
    min_reactions: int = FEEDBACK_MIN_REACTIONS,
    channel_id: str = FEEDBACK_CHANNEL_ID,
    dry_run: bool = False,
    skip_migrate: bool = False
) -> Dict[str, Any]:
    """
    피드백 수집 Job 실행

    Args:
        lookback_hours: 조회할 과거 시간 범위
        min_reactions: 최소 반응 수
        channel_id: 특정 채널만 조회 (None이면 전체)
        dry_run: True면 실제 저장 안 함
        skip_migrate: True면 Vector DB 마이그레이션 스킵

    Returns:
        실행 결과 딕셔너리
    """
    start_time = datetime.now()
    result = {
        "job_start": start_time.isoformat(),
        "job_end": None,
        "status": "started",
        "lookback_hours": lookback_hours,
        "min_reactions": min_reactions,
        "channel_id": channel_id,
        "dry_run": dry_run,
        "feedback_collected": 0,
        "entries_added": 0,
        "entries_skipped": 0,
        "backup_path": None,
        "migrate_success": None,
        "error": None
    }

    try:
        # 1. 피드백 수집
        logger.info("=" * 50)
        logger.info("피드백 수집 Job 시작")
        logger.info("=" * 50)

        from scripts.feedback_collector import FeedbackCollector

        collector = FeedbackCollector()
        feedback_list = collector.collect_feedback(
            lookback_hours=lookback_hours,
            min_reactions=min_reactions,
            channel_id=channel_id
        )

        result["feedback_collected"] = len(feedback_list)
        logger.info(f"수집된 피드백: {len(feedback_list)}개")

        if not feedback_list:
            logger.info("수집된 피드백이 없습니다. Job 종료.")
            result["status"] = "completed_no_feedback"
            result["job_end"] = datetime.now().isoformat()
            return result

        # 1.5. 피드백 분류
        positive_feedback = [f for f in feedback_list if f.get("feedback_type") == "positive"]
        negative_feedback = [f for f in feedback_list if f.get("feedback_type") == "negative"]
        neutral_feedback = [f for f in feedback_list if f.get("feedback_type") == "neutral"]

        logger.info(f"  긍정 피드백: {len(positive_feedback)}개 (학습에 포함)")
        logger.info(f"  부정 피드백: {len(negative_feedback)}개 (anti-pattern 저장)")
        logger.info(f"  중립 피드백: {len(neutral_feedback)}개 (무시)")

        # 부정 피드백 별도 저장
        if negative_feedback and not dry_run:
            negative_log_path = os.path.join(PROJECT_ROOT, "logs/negative_feedback.jsonl")
            os.makedirs(os.path.dirname(negative_log_path), exist_ok=True)
            with open(negative_log_path, 'a', encoding='utf-8') as f:
                for neg in negative_feedback:
                    f.write(json.dumps(neg, ensure_ascii=False, default=str) + '\n')
            logger.info(f"부정 피드백 저장: {negative_log_path}")

        if not positive_feedback:
            logger.info("긍정 피드백이 없습니다. Job 종료.")
            result["status"] = "completed_no_positive_feedback"
            result["feedback_positive"] = 0
            result["feedback_negative"] = len(negative_feedback)
            result["feedback_neutral"] = len(neutral_feedback)
            result["job_end"] = datetime.now().isoformat()
            return result

        result["feedback_positive"] = len(positive_feedback)
        result["feedback_negative"] = len(negative_feedback)
        result["feedback_neutral"] = len(neutral_feedback)

        # 2. YAML 생성 및 추가 (긍정 피드백만)
        logger.info("-" * 50)
        logger.info("YAML 생성 및 추가 (긍정 피드백만)")

        from scripts.yaml_generator import YAMLGenerator

        generator = YAMLGenerator()
        yaml_result = generator.append_feedback_to_yaml(
            positive_feedback,  # 긍정 피드백만 추가
            dry_run=dry_run,
            create_backup=not dry_run
        )

        result["entries_added"] = yaml_result["added_count"]
        result["entries_skipped"] = yaml_result["skipped_count"]
        result["backup_path"] = yaml_result["backup_path"]

        logger.info(f"추가됨: {yaml_result['added_count']}개, 스킵됨: {yaml_result['skipped_count']}개")

        if yaml_result["added_count"] == 0:
            logger.info("새로 추가할 쿼리가 없습니다.")
            result["status"] = "completed_no_new_entries"
            result["job_end"] = datetime.now().isoformat()
            return result

        # 3. Vector DB 마이그레이션
        if not skip_migrate and not dry_run:
            logger.info("-" * 50)
            logger.info("Vector DB 마이그레이션")

            try:
                from rag.migrate_queries import migrate
                migrate(dry_run=False, clear=True, stats_only=False, warmup=True)
                result["migrate_success"] = True
                logger.info("Vector DB 마이그레이션 완료")
            except Exception as e:
                logger.error(f"마이그레이션 실패: {e}")
                result["migrate_success"] = False
                result["error"] = f"migrate_error: {str(e)}"
        else:
            logger.info("Vector DB 마이그레이션 스킵됨")
            result["migrate_success"] = None

        result["status"] = "completed"

    except Exception as e:
        logger.error(f"Job 실패: {e}")
        result["status"] = "failed"
        result["error"] = str(e)
        raise

    finally:
        result["job_end"] = datetime.now().isoformat()
        elapsed = (datetime.now() - start_time).total_seconds()
        logger.info("=" * 50)
        logger.info(f"Job 완료 (소요 시간: {elapsed:.1f}초)")
        logger.info(f"상태: {result['status']}")
        logger.info("=" * 50)

        # 결과 로깅
        if not dry_run:
            log_result(result)

    return result


def main():
    parser = argparse.ArgumentParser(description="피드백 자동 수집 Job")
    parser.add_argument(
        "--hours",
        type=int,
        default=FEEDBACK_LOOKBACK_HOURS,
        help=f"조회할 과거 시간 범위 (기본값: {FEEDBACK_LOOKBACK_HOURS})"
    )
    parser.add_argument(
        "--min-reactions",
        type=int,
        default=FEEDBACK_MIN_REACTIONS,
        help=f"최소 반응 수 (기본값: {FEEDBACK_MIN_REACTIONS})"
    )
    parser.add_argument(
        "--channel",
        type=str,
        default=FEEDBACK_CHANNEL_ID,
        help="특정 채널 ID (기본값: 전체)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="실제 저장 없이 테스트만"
    )
    parser.add_argument(
        "--skip-migrate",
        action="store_true",
        help="Vector DB 마이그레이션 스킵"
    )

    args = parser.parse_args()

    # 피드백 기능 비활성화 체크
    if not FEEDBACK_ENABLED:
        logger.warning("피드백 수집 기능이 비활성화되어 있습니다. (FEEDBACK_ENABLED=False)")
        logger.warning("config/constants.py에서 FEEDBACK_ENABLED=True로 설정하세요.")
        return

    result = run_feedback_job(
        lookback_hours=args.hours,
        min_reactions=args.min_reactions,
        channel_id=args.channel,
        dry_run=args.dry_run,
        skip_migrate=args.skip_migrate
    )

    # 결과 출력
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
