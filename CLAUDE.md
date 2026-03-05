# NL2SQL Slack Bot

## 중요: 항상 MariaDB Skill을 사용하세요

모든 데이터 조회 요청은 반드시 다음 단계를 따르세요:

1. `.claude/skills/mariadb-cli/SKILL.md` 파일을 읽기
2. 파일의 지시에 따라 쿼리 실행
3. 결과를 사용자에게 반환

## 데이터베이스 정보
- 환경변수: `.env` (python-dotenv)

## 예시
"오늘 매출" 요청 → orders 테이블에서 오늘 날짜의 매출 합계 조회
"주문 건수" 요청 → orders 테이블에서 건수 조회

## 자동 피드백 시스템

봇 응답에 Slack 반응(emoji)이 달리면 자동으로 queries.yaml에 추가됩니다.

### 실행 방법
```bash
python scripts/run_feedback_job.py --dry-run
```

### 설정
- `config/constants.py`에서 `FEEDBACK_*` 상수로 설정
- 상세 내용: `.claude/skills/mariadb-cli/SKILL.md` 참조
