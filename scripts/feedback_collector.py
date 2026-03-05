#!/usr/bin/env python3
"""
Slack 피드백 수집기

NL2SQL Bot 스레드에 반응(emoji)이 달린 경우 피드백을 수집합니다.
- 대상: 스레드 내 어디에 반응을 달아도 피드백으로 인식
  (사용자 질문, 봇 응답, 파일 업로드 등 모두 포함)
- 조건: 스레드 내 봇 응답에 SQL이 있어야 수집
- 로직: 반응 이모지를 긍정/부정/중립으로 분류
  - 긍정 (👍, ✅, 🔥 등): 학습에 포함
  - 부정 (👎, ❌, ⚠️ 등): anti-pattern으로 별도 저장
  - 중립 (정의되지 않은 이모지): 무시

사용법:
    python -m scripts.feedback_collector
    python -m scripts.feedback_collector --hours 48  # 48시간 조회
    python -m scripts.feedback_collector --channel C_SAMPLE_01  # 특정 채널만
"""

import argparse
import json
import logging
import os
import re
import sys
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Any

# 프로젝트 루트를 path에 추가
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from config.constants import (
    FEEDBACK_LOOKBACK_HOURS,
    FEEDBACK_MIN_REACTIONS,
    FEEDBACK_CHANNEL_ID,
)

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(name)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('feedback_collector')

# 피드백 분류를 위한 반응 이모지 정의
# 규칙: 👎만 부정, 그 외 모든 반응은 긍정
NEGATIVE_REACTIONS = [
    'thumbsdown', '-1'
]

# 모든 반응은 기본적으로 긍정으로 처리 (NEGATIVE_REACTIONS 제외)


class FeedbackCollector:
    """Slack에서 NL2SQL Bot 응답의 피드백(반응)을 수집"""

    def __init__(self, slack_token: Optional[str] = None):
        """
        Args:
            slack_token: Slack Bot Token (없으면 환경변수 사용)
        """
        self.token = slack_token or os.environ.get("SLACK_BOT_TOKEN")
        if not self.token:
            raise ValueError("SLACK_BOT_TOKEN 환경변수가 설정되지 않았습니다.")

        self.client = WebClient(token=self.token)
        self.bot_user_id = self._get_bot_user_id()
        logger.info(f"Bot User ID: {self.bot_user_id}")

    @staticmethod
    def classify_feedback(reactions: List[Dict[str, Any]]) -> str:
        """
        반응 이모지를 기반으로 피드백 분류

        Args:
            reactions: 반응 리스트 [{"name": str, "count": int}, ...]

        Returns:
            "positive": 긍정 피드백 (학습에 포함)
            "negative": 부정 피드백 (anti-pattern으로 활용)
            "neutral": 중립/분류 불가 (무시)

        규칙:
            - 👎(thumbsdown, -1)만 부정
            - 그 외 모든 반응은 긍정
        """
        has_negative = False
        has_any_reaction = False

        for reaction in reactions:
            name = reaction.get("name", "")
            count = reaction.get("count", 0)

            if count > 0:
                has_any_reaction = True

                if name in NEGATIVE_REACTIONS:
                    has_negative = True

        # 분류 로직
        if has_negative:
            # 부정 반응이 하나라도 있으면 부정으로 분류
            return "negative"
        elif has_any_reaction:
            # 부정이 아닌 모든 반응은 긍정
            return "positive"
        else:
            # 반응이 아예 없음
            return "neutral"

    def _get_bot_user_id(self) -> str:
        """봇의 User ID 조회"""
        try:
            response = self.client.auth_test()
            return response["user_id"]
        except SlackApiError as e:
            logger.error(f"auth.test 실패: {e}")
            raise

    def _check_oauth_scopes(self) -> Dict[str, bool]:
        """필수 OAuth 스코프 확인"""
        try:
            response = self.client.auth_test()
            # response에는 scopes가 직접 포함되지 않음
            # 실제 API 호출로 권한 확인
            scopes = {
                "channels:history": False,
                "channels:read": False,
                "groups:history": False,
                "groups:read": False,
            }

            # 채널 목록 조회로 channels:read 확인
            try:
                self.client.conversations_list(types="public_channel", limit=1)
                scopes["channels:read"] = True
            except SlackApiError:
                pass

            # 비공개 채널 목록 조회로 groups:read 확인
            try:
                self.client.conversations_list(types="private_channel", limit=1)
                scopes["groups:read"] = True
            except SlackApiError:
                pass

            return scopes
        except SlackApiError as e:
            logger.error(f"OAuth 스코프 확인 실패: {e}")
            return {}

    def get_bot_channels(self) -> List[Dict[str, Any]]:
        """봇이 참여 중인 채널 목록 조회"""
        channels = []
        cursor = None

        try:
            while True:
                response = self.client.conversations_list(
                    types="public_channel,private_channel",
                    exclude_archived=True,
                    limit=200,
                    cursor=cursor
                )

                for channel in response.get("channels", []):
                    if channel.get("is_member", False):
                        channels.append({
                            "id": channel["id"],
                            "name": channel.get("name", "unknown"),
                            "is_private": channel.get("is_private", False)
                        })

                cursor = response.get("response_metadata", {}).get("next_cursor")
                if not cursor:
                    break

            logger.info(f"봇이 참여 중인 채널: {len(channels)}개")
            return channels

        except SlackApiError as e:
            logger.error(f"채널 목록 조회 실패: {e}")
            return []

    def get_channel_messages(
        self,
        channel_id: str,
        oldest: datetime,
        latest: datetime
    ) -> List[Dict[str, Any]]:
        """특정 채널의 메시지 조회"""
        messages = []
        cursor = None

        try:
            while True:
                response = self.client.conversations_history(
                    channel=channel_id,
                    oldest=str(oldest.timestamp()),
                    latest=str(latest.timestamp()),
                    limit=200,
                    cursor=cursor
                )

                messages.extend(response.get("messages", []))

                cursor = response.get("response_metadata", {}).get("next_cursor")
                if not cursor:
                    break

            return messages

        except SlackApiError as e:
            if e.response["error"] == "not_in_channel":
                logger.warning(f"채널 {channel_id}에 접근 권한 없음")
            else:
                logger.error(f"메시지 조회 실패 ({channel_id}): {e}")
            return []

    def get_thread_replies(
        self,
        channel_id: str,
        thread_ts: str
    ) -> List[Dict[str, Any]]:
        """스레드의 답글 조회"""
        try:
            response = self.client.conversations_replies(
                channel=channel_id,
                ts=thread_ts,
                limit=200
            )
            return response.get("messages", [])
        except SlackApiError as e:
            logger.error(f"스레드 조회 실패 ({channel_id}/{thread_ts}): {e}")
            return []

    def _extract_text_from_blocks(self, blocks: List[Dict]) -> str:
        """Slack blocks에서 텍스트 추출"""
        texts = []
        for block in blocks:
            if block.get("type") == "section":
                text_obj = block.get("text", {})
                if text_obj.get("type") == "mrkdwn":
                    texts.append(text_obj.get("text", ""))
        return "\n".join(texts)

    def _extract_sql_from_response(self, text: str, blocks: List[Dict] = None) -> Optional[str]:
        """응답 텍스트에서 SQL 쿼리 추출 (마지막 SQL 블록)"""
        # blocks가 있으면 blocks에서 텍스트 추출
        if blocks:
            text = self._extract_text_from_blocks(blocks)

        # ```sql ... ``` 또는 ``` ... ``` 블록 찾기 (WITH CTE 지원)
        sql_pattern = r'```(?:sql)?\s*((?:WITH\b|SELECT\b)[^`]+?)```'
        matches = re.findall(sql_pattern, text, re.IGNORECASE | re.DOTALL)

        if matches:
            # 마지막 SQL 블록 반환
            return matches[-1].strip()

        return None

    def _extract_user_question(self, text: str) -> str:
        """멘션 텍스트에서 사용자 질문 추출"""
        # @bot 멘션 제거
        clean_text = re.sub(r'<@[A-Z0-9]+>', '', text).strip()
        return clean_text

    def collect_feedback(
        self,
        lookback_hours: int = FEEDBACK_LOOKBACK_HOURS,
        min_reactions: int = FEEDBACK_MIN_REACTIONS,
        channel_id: Optional[str] = FEEDBACK_CHANNEL_ID
    ) -> List[Dict[str, Any]]:
        """
        피드백이 있는 NL2SQL Bot 응답 수집

        Args:
            lookback_hours: 조회할 과거 시간 범위
            min_reactions: 최소 반응 수
            channel_id: 특정 채널만 조회 (None이면 전체)

        Returns:
            [{
                "channel_id": str,
                "channel_name": str,
                "thread_ts": str,
                "user_question": str,
                "bot_response": str,
                "sql_query": str | None,
                "reactions": [{"name": str, "count": int}],
                "total_reactions": int,
                "collected_at": str (ISO format)
            }, ...]
        """
        feedback_items = []

        now = datetime.now()
        oldest = now - timedelta(hours=lookback_hours)

        # 채널 목록
        if channel_id:
            channels = [{"id": channel_id, "name": "specified", "is_private": False}]
        else:
            channels = self.get_bot_channels()

        logger.info(f"조회 기간: {oldest.isoformat()} ~ {now.isoformat()}")
        logger.info(f"조회 채널 수: {len(channels)}")

        for channel in channels:
            ch_id = channel["id"]
            ch_name = channel["name"]

            # 채널 메시지 조회
            messages = self.get_channel_messages(ch_id, oldest, now)
            logger.info(f"  [{ch_name}] 메시지 {len(messages)}개 조회")

            for msg in messages:
                # @bot 멘션이 포함된 메시지 찾기
                if f"<@{self.bot_user_id}>" not in msg.get("text", ""):
                    continue

                thread_ts = msg.get("thread_ts") or msg.get("ts")
                user_question = self._extract_user_question(msg.get("text", ""))

                # 스레드에서 봇 응답 찾기
                thread_messages = self.get_thread_replies(ch_id, thread_ts)

                # 1. 스레드 전체에서 반응 수집 (사용자 질문, 봇 응답, 파일 등 모두 포함)
                thread_reactions = []
                for reply in thread_messages:
                    reactions = reply.get("reactions", [])
                    if reactions:
                        thread_reactions.extend(reactions)

                total_reactions = sum(r.get("count", 0) for r in thread_reactions)

                # 반응이 없으면 스킵
                if total_reactions < min_reactions:
                    continue

                # 2. 스레드 내 봇 응답에서 SQL 추출
                sql_query = None
                bot_response = ""
                bot_message_ts = None
                for reply in thread_messages:
                    if reply.get("user") == self.bot_user_id:
                        blocks = reply.get("blocks", [])
                        sql = self._extract_sql_from_response(reply.get("text", ""), blocks)
                        if sql:
                            sql_query = sql
                            bot_response = reply.get("text", "")
                            bot_message_ts = reply.get("ts")
                            break  # 첫 번째 SQL 사용

                # SQL이 없으면 스킵 (쿼리 관련 응답만 수집)
                if not sql_query:
                    continue

                # 3. 피드백 분류
                reactions_list = [
                    {"name": r["name"], "count": r["count"]}
                    for r in thread_reactions
                ]
                feedback_type = self.classify_feedback(reactions_list)

                # 4. 피드백 저장 (반응은 스레드 전체 합산)
                feedback_items.append({
                    "channel_id": ch_id,
                    "channel_name": ch_name,
                    "thread_ts": thread_ts,
                    "message_ts": bot_message_ts,
                    "user_question": user_question,
                    "bot_response": bot_response[:500],  # 응답 요약
                    "sql_query": sql_query,
                    "reactions": reactions_list,
                    "total_reactions": total_reactions,
                    "feedback_type": feedback_type,  # 추가: positive/negative/neutral
                    "collected_at": now.isoformat()
                })

                logger.info(
                    f"    피드백 발견: {total_reactions}개 반응 ({feedback_type}), "
                    f"질문: {user_question[:30]}..."
                )

        logger.info(f"총 {len(feedback_items)}개 피드백 수집 완료")
        return feedback_items


def main():
    parser = argparse.ArgumentParser(description="Slack 피드백 수집기")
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
        "--output",
        type=str,
        help="결과를 저장할 JSON 파일 경로"
    )

    args = parser.parse_args()

    try:
        collector = FeedbackCollector()

        # OAuth 스코프 확인
        scopes = collector._check_oauth_scopes()
        logger.info(f"OAuth 스코프: {scopes}")

        # 피드백 수집
        feedback = collector.collect_feedback(
            lookback_hours=args.hours,
            min_reactions=args.min_reactions,
            channel_id=args.channel
        )

        # 결과 출력
        if args.output:
            with open(args.output, 'w', encoding='utf-8') as f:
                json.dump(feedback, f, ensure_ascii=False, indent=2)
            logger.info(f"결과 저장: {args.output}")
        else:
            print(json.dumps(feedback, ensure_ascii=False, indent=2))

        return feedback

    except Exception as e:
        logger.error(f"피드백 수집 실패: {e}")
        raise


if __name__ == "__main__":
    main()
