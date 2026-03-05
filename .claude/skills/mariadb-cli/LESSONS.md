# 교훈 & Anti-patterns

> 쿼리 작성 시 반복되는 실수를 방지하기 위한 복기 문서입니다.
> 새로운 교훈은 이 문서에 추가해주세요.

---

## Anti-patterns (하지 마세요)

| 실수 | 올바른 방법 |
|------|-------------|
| 매출 조회 시 `total_amount` 사용 | `final_amount` 사용 (할인/배송비 반영) |
| 매출에 미결제 주문 포함 | `status NOT IN ('pending', 'cancelled', 'refunded')` 필수 |
| 마진율 계산 시 원가로 나누기 | 판매가로 나누기: `(price - cost_price) / price` |
| NULL 가능 컬럼 연산 시 IFNULL 누락 | `IFNULL(계산식, 기본값)` 필수 |
| 존재 여부 확인에 `IN (서브쿼리)` 사용 | `EXISTS (서브쿼리)` 사용 (더 빠름) |
| `SELECT *` 남발 | 필요한 컬럼만 명시 |
| LIMIT 없는 전체 조회 | 명시적 `LIMIT` 추가 (기본 100) |
| 0으로 나누기 미방지 | `NULLIF(divisor, 0)` 또는 `CASE WHEN` 사용 |

---

## 매출 조회 시 흔한 실수

**문제**: `total_amount`로 매출을 계산하면 할인/쿠폰이 반영되지 않음

**잘못된 방법**:
```sql
-- total_amount는 할인 전 금액
SELECT SUM(total_amount) FROM orders WHERE ...;
```

**올바른 방법**:
```sql
-- final_amount = total_amount - discount_amount + shipping_fee
SELECT SUM(final_amount) FROM orders
WHERE status NOT IN ('pending', 'cancelled', 'refunded');
```

---

## EXISTS vs IN 성능

**문제**: 서브쿼리 결과가 많을 때 IN 사용하면 느림

**느린 방법**:
```sql
-- 서브쿼리 전체 결과를 메모리에 로드
WHERE product_id IN (SELECT id FROM products WHERE status = 'active')
```

**빠른 방법**:
```sql
-- 존재 여부만 확인 (첫 매칭 시 중단)
WHERE EXISTS (SELECT 1 FROM products WHERE id = oi.product_id AND status = 'active')
```

---

## 마진율 vs 마크업률 공식 혼동

**문제**: 마진율을 계산할 때 분모를 잘못 선택

**공식 차이**:
- **마진율**: `(판매가 - 원가) / 판매가 * 100` -- 대부분 이걸 요청함
- **마크업률**: `(판매가 - 원가) / 원가 * 100`

**예시** (판매가 100원, 원가 80원):
- 마진율 = (100 - 80) / 100 * 100 = **20%**
- 마크업률 = (100 - 80) / 80 * 100 = **25%**

**올바른 쿼리**:
```sql
-- 마진율
ROUND((p.price - p.cost_price) / p.price * 100, 2) AS margin_rate
```

---

## 0으로 나누기 방지

**문제**: 가격이 0인 상품에서 마진율 계산 시 에러

**올바른 방법**:
```sql
-- NULLIF로 0을 NULL로 변환하여 에러 방지
ROUND((p.price - p.cost_price) / NULLIF(p.price, 0) * 100, 2) AS margin_rate
```

---

## 날짜 범위 조회 시 인덱스 활용

**문제**: `DATE()` 함수를 사용하면 인덱스를 타지 않음

**느린 방법**:
```sql
-- DATE() 함수 적용으로 인덱스 미사용
WHERE DATE(order_date) = '2026-01-15'
```

**빠른 방법**:
```sql
-- 범위 조건으로 인덱스 활용
WHERE order_date >= '2026-01-15'
  AND order_date < '2026-01-16'
```

---

## COUNT(DISTINCT) 주의

**문제**: 같은 주문 내 여러 상품이 있을 때 주문 건수가 부풀려짐

**잘못된 방법**:
```sql
-- order_items가 여러 행이면 주문 건수가 중복 카운트됨
SELECT COUNT(*) FROM order_items WHERE ...;
```

**올바른 방법**:
```sql
-- 고유한 주문만 카운트
SELECT COUNT(DISTINCT order_id) FROM order_items WHERE ...;
```

---

## NULL 처리 누락

**문제**: LEFT JOIN 결과에서 NULL 처리를 누락하면 잘못된 결과

```sql
-- option_id가 NULL일 수 있는 상품
SELECT
    oi.id,
    IFNULL(po.name, '기본') AS option_name
FROM order_items oi
LEFT JOIN product_options po ON oi.option_id = po.id;
```
