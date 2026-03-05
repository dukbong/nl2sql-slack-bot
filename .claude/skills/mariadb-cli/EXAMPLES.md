# Query Examples (실전 쿼리 사례집)

이 문서는 실제 업무에서 발생한 데이터 조회 요청과 해결 방법을 담고 있습니다.
비슷한 요청을 받았을 때 이 예시들을 참고하여 더 정확한 쿼리를 작성할 수 있습니다.

## 목차

- [예시 읽는 법](#예시-읽는-법)
- [난이도별 빠른 찾기](#난이도별-빠른-찾기)
- [1. 매출 조회](#1-매출-조회)
  - [1-1. 오늘 매출 조회](#1-1-오늘-매출-조회)
  - [1-2. 월별 매출 추이](#1-2-월별-매출-추이)
- [2. 상품 분석](#2-상품-분석)
  - [2-1. 카테고리별 판매 현황](#2-1-카테고리별-판매-현황)
  - [2-2. 마진율 기반 상품 필터링](#2-2-마진율-기반-상품-필터링)
- [3. 고객 분석](#3-고객-분석)
  - [3-1. 고객 등급별 구매 분석](#3-1-고객-등급별-구매-분석)
  - [3-2. 재구매율 분석](#3-2-재구매율-분석)

---

## 예시 읽는 법

각 예시는 다음 형식으로 구성되어 있습니다:

- **요청 배경**: 비즈니스 상황
- **난이도**: 낮음/중간/높음
- **핵심 기법**: 사용된 SQL 기법
- **관련 문서**: 참조할 섹션
- **쿼리**: 주석이 달린 실제 SQL
- **주의사항**: 흔한 실수, 올바른 방법
- **학습 포인트**: 이 쿼리에서 배울 수 있는 패턴

---

## 난이도별 빠른 찾기

| 난이도 | 예시 |
|--------|------|
| 낮음 | [1-1. 오늘 매출](#1-1-오늘-매출-조회) |
| 중간 | [1-2. 월별 매출](#1-2-월별-매출-추이), [2-1. 카테고리별 판매](#2-1-카테고리별-판매-현황) |
| 높음 | [2-2. 마진율 필터링](#2-2-마진율-기반-상품-필터링), [3-2. 재구매율](#3-2-재구매율-분석) |

---

## 1. 매출 조회

### 1-1. 오늘 매출 조회

#### 요청 배경
- **상황**: "오늘 매출 얼마야?" - 가장 빈번한 요청
- **출력**: 주문건수, 총매출

#### 난이도
**낮음** - 단일 테이블, 기본 집계

#### 핵심 기법
- `SUM()`, `COUNT()`
- 날짜 필터링

#### 쿼리
```sql
SELECT
    COUNT(*) AS order_count,
    SUM(final_amount) AS total_revenue
FROM orders
WHERE DATE(order_date) = CURDATE()
  AND status NOT IN ('pending', 'cancelled', 'refunded');
```

#### 주의사항
- `total_amount`가 아닌 `final_amount` 사용 (할인 반영)
- `status` 필터 필수 (미결제/취소/환불 제외)

#### 학습 포인트
- 매출 = `final_amount`의 합계
- 미결제(`pending`), 취소(`cancelled`), 환불(`refunded`) 제외

---

### 1-2. 월별 매출 추이

#### 요청 배경
- **상황**: "최근 6개월 월별 매출 추이 보여줘"

#### 난이도
**중간** - GROUP BY + 날짜 함수

#### 쿼리
```sql
SELECT
    DATE_FORMAT(order_date, '%Y-%m') AS month,
    COUNT(*) AS order_count,
    SUM(final_amount) AS revenue,
    AVG(final_amount) AS avg_order_value
FROM orders
WHERE order_date >= DATE_SUB(CURDATE(), INTERVAL 6 MONTH)
  AND status NOT IN ('pending', 'cancelled', 'refunded')
GROUP BY DATE_FORMAT(order_date, '%Y-%m')
ORDER BY month;
```

#### 학습 포인트
- `DATE_FORMAT`으로 월별 그루핑
- `DATE_SUB`로 기간 지정

---

## 2. 상품 분석

### 2-1. 카테고리별 판매 현황

#### 요청 배경
- **상황**: "카테고리별로 어떤 상품이 잘 팔려?"

#### 난이도
**중간** - 3-way JOIN + GROUP BY

#### 쿼리
```sql
SELECT
    pc.name AS category,
    COUNT(DISTINCT oi.order_id) AS order_count,
    SUM(oi.quantity) AS total_qty,
    SUM(oi.total_price) AS total_sales
FROM order_items oi
JOIN products p ON oi.product_id = p.id
JOIN product_categories pc ON p.category_id = pc.id
JOIN orders o ON oi.order_id = o.id
WHERE o.status NOT IN ('pending', 'cancelled', 'refunded')
  AND o.order_date >= DATE_SUB(CURDATE(), INTERVAL 1 MONTH)
GROUP BY pc.id, pc.name
ORDER BY total_sales DESC;
```

#### 학습 포인트
- `COUNT(DISTINCT order_id)` = 주문 건수 (같은 주문 내 여러 상품 중복 방지)
- `SUM(quantity)` = 판매 수량
- 주문 상태 필터는 orders 테이블에서 적용

---

### 2-2. 마진율 기반 상품 필터링

#### 요청 배경
- **상황**: "마진율 30% 이상인 상품만 보여줘"

#### 난이도
**높음** - 계산식 + HAVING

#### 쿼리
```sql
SELECT
    p.id,
    p.name,
    p.price,
    p.cost_price,
    ROUND((p.price - p.cost_price) / p.price * 100, 2) AS margin_rate
FROM products p
WHERE p.status = 'active'
  AND p.price > 0
  AND p.cost_price > 0
HAVING margin_rate >= 30
ORDER BY margin_rate DESC;
```

#### 주의사항
- 마진율 = `(판매가 - 원가) / 판매가 * 100` (분모는 **판매가**)
- 마크업률과 혼동 주의: 마크업률 = `(판매가 - 원가) / 원가 * 100`
- `price = 0` 방지 (0으로 나누기 에러)

---

## 3. 고객 분석

### 3-1. 고객 등급별 구매 분석

#### 요청 배경
- **상황**: "등급별 고객 수와 평균 구매금액 알려줘"

#### 난이도
**낮음** - 단일 테이블 GROUP BY

#### 쿼리
```sql
SELECT
    grade,
    COUNT(*) AS customer_count,
    ROUND(AVG(total_purchase), 0) AS avg_purchase,
    SUM(point_balance) AS total_points
FROM customers
WHERE status = 'active'
GROUP BY grade
ORDER BY FIELD(grade, 'vip', 'gold', 'silver', 'bronze');
```

#### 학습 포인트
- `FIELD()` 함수로 커스텀 정렬 순서 지정

---

### 3-2. 재구매율 분석

#### 요청 배경
- **상황**: "최근 3개월 재구매율은?"

#### 난이도
**높음** - 서브쿼리 + 조건부 집계

#### 쿼리
```sql
SELECT
    COUNT(DISTINCT customer_id) AS total_customers,
    COUNT(DISTINCT CASE WHEN order_count >= 2 THEN customer_id END) AS repeat_customers,
    ROUND(
        COUNT(DISTINCT CASE WHEN order_count >= 2 THEN customer_id END)
        / COUNT(DISTINCT customer_id) * 100, 2
    ) AS repeat_rate
FROM (
    SELECT
        customer_id,
        COUNT(*) AS order_count
    FROM orders
    WHERE order_date >= DATE_SUB(CURDATE(), INTERVAL 3 MONTH)
      AND status NOT IN ('pending', 'cancelled', 'refunded')
    GROUP BY customer_id
) sub;
```

#### 학습 포인트
- 서브쿼리로 고객별 주문 수를 먼저 구한 뒤, 재구매 고객 비율 계산
- `CASE WHEN` 내 조건부 COUNT
