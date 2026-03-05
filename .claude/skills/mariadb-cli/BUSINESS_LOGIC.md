# 비즈니스 로직 가이드

> NL2SQL 정확도 향상을 위한 핵심 문서

## 목적

이 문서는 **주문 상태, 환불/취소, 결제 프로세스 등의 비즈니스 로직**을 체계적으로 문서화하여 LLM이 정확한 SQL 쿼리를 생성할 수 있도록 돕습니다.

---

## 주문 상태 플로우 (Order Status Flow)

### 상태 전이 다이어그램

```
pending --> confirmed --> shipped --> delivered
   |            |
   v            v
cancelled    refunded
```

### 상태별 의미와 SQL 조건

#### 1. 결제대기 (Payment Pending)

**자연어**: "결제대기", "결제 전", "미결제"

**SQL 조건**:
```sql
o.status = 'pending'
```

**설명**: 주문은 생성되었으나 결제가 완료되지 않은 상태

---

#### 2. 결제완료 (Confirmed)

**자연어**: "결제완료", "결제된", "확인된 주문"

**SQL 조건**:
```sql
o.status = 'confirmed'
```

**설명**: 결제가 성공하여 주문이 확정된 상태. 배송 준비 전.

---

#### 3. 배송중 (Shipped)

**자연어**: "배송중", "발송된", "배송 시작"

**SQL 조건**:
```sql
o.status = 'shipped'
```

**설명**: 상품이 발송되어 배송 진행 중인 상태

---

#### 4. 배송완료 (Delivered)

**자연어**: "배송완료", "수령 완료", "배달됨"

**SQL 조건**:
```sql
o.status = 'delivered'
```

**설명**: 고객이 상품을 수령한 상태

---

#### 5. 취소 (Cancelled)

**자연어**: "취소", "주문 취소"

**SQL 조건**:
```sql
o.status = 'cancelled'
```

**설명**: 결제 전 또는 배송 전 주문이 취소된 상태

---

#### 6. 환불 (Refunded)

**자연어**: "환불", "환불 완료"

**SQL 조건**:
```sql
o.status = 'refunded'
```

**설명**: 환불 처리가 완료된 상태

---

## 매출 조회 (Revenue Query)

### 핵심 규칙

**매출 = 결제 완료된 주문의 최종 결제금액 (환불 제외)**

```sql
-- 올바른 매출 조회
SELECT SUM(o.final_amount) AS revenue
FROM orders o
WHERE o.status NOT IN ('pending', 'cancelled', 'refunded')
  AND o.order_date >= '2026-01-01'
  AND o.order_date < '2026-02-01';
```

**주의:**
- `total_amount`는 할인 전 금액이므로 매출로 사용하면 안 됨
- `final_amount` = `total_amount` - `discount_amount` + `shipping_fee`
- `status = 'pending'`(미결제)과 `status = 'cancelled'`(취소)는 매출에서 제외
- `status = 'refunded'`(환불)도 매출에서 제외

---

## 환불 프로세스 (Refund Process)

### 환불 상태 플로우

```
requested --> approved --> completed
    |
    v
  rejected
```

### 환불 유형

| 유형 | 값 | 설명 |
|------|-----|------|
| 전체환불 | `'full'` | 주문 전체 환불 |
| 부분환불 | `'partial'` | 일부 상품만 환불 |

### 환불 금액 조회

```sql
-- 올바른 환불 금액 조회
SELECT
    r.order_id,
    r.type AS refund_type,
    r.amount AS refund_amount,
    r.reason,
    r.status AS refund_status
FROM refunds r
WHERE r.status = 'completed'
  AND r.completed_at >= '2026-01-01';
```

**주의**: `refunds.amount`는 실제 환불 처리된 금액

---

## 결제 상태 (Payment Status)

### 결제수단별 분류

| method | 의미 |
|--------|------|
| `'card'` | 신용/체크카드 |
| `'bank_transfer'` | 계좌이체 |
| `'kakao_pay'` | 카카오페이 |
| `'naver_pay'` | 네이버페이 |
| `'toss_pay'` | 토스페이 |

### 결제 상태 플로우

```
pending --> completed
    |
    v
  failed
  cancelled
```

### 결제 완료 확인

```sql
-- 결제 완료된 주문 조회
SELECT o.*, p.method, p.paid_at
FROM orders o
JOIN payments p ON o.id = p.order_id
WHERE p.status = 'completed';
```

---

## 고객 등급 (Customer Grade)

### 등급 기준

| 등급 | 값 | 누적 구매금액 기준 |
|------|-----|-------------------|
| 브론즈 | `'bronze'` | 기본 등급 |
| 실버 | `'silver'` | 50만원 이상 |
| 골드 | `'gold'` | 200만원 이상 |
| VIP | `'vip'` | 500만원 이상 |

### 등급별 고객 조회

```sql
SELECT grade, COUNT(*) AS customer_count
FROM customers
WHERE status = 'active'
GROUP BY grade;
```

---

## 포인트 시스템 (Point System)

### 포인트 유형

| type | 의미 | 설명 |
|------|------|------|
| `'earn'` | 적립 | 구매, 리뷰 작성 등으로 적립 |
| `'use'` | 사용 | 주문 시 포인트 사용 |
| `'expire'` | 만료 | 유효기간 만료 |

### 포인트 내역 조회

```sql
-- 고객별 포인트 적립/사용 내역
SELECT
    c.name,
    cp.type,
    cp.amount,
    cp.reason,
    cp.created_at
FROM customer_points cp
JOIN customers c ON cp.customer_id = c.id
WHERE cp.customer_id = 1
ORDER BY cp.created_at DESC;
```

---

## 쿠폰 시스템 (Coupon System)

### 할인 유형

| discount_type | 의미 | discount_value 해석 |
|---------------|------|---------------------|
| `'percent'` | 비율 할인 | `10.00` = 10% 할인 |
| `'fixed'` | 정액 할인 | `5000.00` = 5,000원 할인 |

### 쿠폰 사용 가능 여부 확인

```sql
-- 현재 사용 가능한 쿠폰
SELECT *
FROM coupons
WHERE is_active = 1
  AND NOW() BETWEEN valid_from AND valid_until
  AND current_usage < max_usage;
```

### 실제 할인 금액 계산

- **percent**: `MIN(order_amount * discount_value / 100, max_discount)`
- **fixed**: `discount_value` (단, `order_amount >= min_order_amount` 필수)

---

## 배송 상태 (Shipping Status)

### 상태 플로우

```
preparing --> shipped --> in_transit --> delivered
                                            |
                                            v
                                        returned
```

### 배송 추적

```sql
-- 주문별 배송 상태 조회
SELECT
    o.order_number,
    sh.carrier,
    sh.tracking_number,
    sh.status,
    sh.shipped_at,
    sh.delivered_at
FROM orders o
JOIN shipping sh ON o.id = sh.order_id
WHERE o.id = 1;
```
