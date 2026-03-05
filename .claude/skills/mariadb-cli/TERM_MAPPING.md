# 비즈니스 용어 -> DB 컬럼 매핑

## ID 관련

| 비즈니스 용어 | 정확한 위치 | 흔한 실수 | 비고 |
|--------------|-------------|----------|------|
| 주문번호 | `orders.order_number` | `orders.id`와 혼동 | 문자열 형식 |
| 주문 고유번호 | `orders.id` | `order_number`과 혼동 | 정수형 PK |
| 상품번호 | `products.id` | | 정수형 PK |
| 고객번호 | `customers.id` | | 정수형 PK |
| 판매자번호 | `sellers.id` | | 정수형 PK |
| 옵션번호 | `product_options.id` | | 정수형 PK |
| 결제번호 | `payments.id` | | 정수형 PK |
| 환불번호 | `refunds.id` | | 정수형 PK |
| PG 거래번호 | `payments.pg_transaction_id` | | 외부 시스템 ID |

### 이름/제목 관련

| 비즈니스 용어 | 정확한 위치 | 흔한 실수 | 비고 |
|--------------|-------------|----------|------|
| 상품명 | `products.name` | | |
| 고객명 | `customers.name` | | |
| 판매자명 | `sellers.name` | | |
| 카테고리명 | `product_categories.name` | | `category_id`로 JOIN |
| 옵션명 | `product_options.name` | | `product_id`로 JOIN |
| 쿠폰명 | `coupons.name` | | |

### 금액 관련

| 비즈니스 용어 | 정확한 위치 | 비고 |
|--------------|-------------|------|
| 매출, 결제금액 | `orders.final_amount` | **할인 적용 후 최종 금액** |
| 주문금액, 총액 | `orders.total_amount` | 할인 전 금액 |
| 할인 금액 | `orders.discount_amount` | |
| 배송비 | `orders.shipping_fee` | |
| 판매가 | `products.price` | 현재 판매가 |
| 원가, 공급가 | `products.cost_price` | |
| 정가, 소비자가 | `products.list_price` | |
| 개당 판매가 (주문) | `order_items.unit_price` | 주문 시점 가격 |
| 소계 (주문) | `order_items.total_price` | unit_price * quantity |
| 결제금액 | `payments.amount` | 실 결제 금액 |
| 환불금액 | `refunds.amount` | 환불 처리 금액 |
| 쿠폰 할인 적용액 | `coupon_usage.discount_applied` | |

> **가격 관계**: `cost_price`(원가) < `price`(판매가) <= `list_price`(정가)
> **마진율 계산**: `(price - cost_price) / price * 100`
> **최종 금액**: `final_amount = total_amount - discount_amount + shipping_fee`

### 결제수단 관련

| 비즈니스 용어 | SQL 조건 |
|--------------|----------|
| 카드결제 | `payments.method = 'card'` |
| 계좌이체 | `payments.method = 'bank_transfer'` |
| 카카오페이 | `payments.method = 'kakao_pay'` |
| 네이버페이 | `payments.method = 'naver_pay'` |
| 토스페이 | `payments.method = 'toss_pay'` |

### 날짜 관련

| 비즈니스 용어 | 정확한 위치 | 비고 |
|--------------|-------------|------|
| 주문일, 주문 날짜 | `orders.order_date` | **매출 조회 시 이 컬럼 사용** |
| 결제일 | `payments.paid_at` | 결제 완료 일시 |
| 환불 요청일 | `refunds.requested_at` | |
| 환불 완료일 | `refunds.completed_at` | |
| 배송일 | `shipping.shipped_at` | 발송 일시 |
| 수령일 | `shipping.delivered_at` | 배송 완료 일시 |
| 가입일 | `customers.joined_at` | 고객 가입 |
| 리뷰 작성일 | `reviews.created_at` | |

### 상태 관련

| 비즈니스 용어 | SQL 조건 | 비고 |
|--------------|----------|------|
| 결제된 주문 | `orders.status NOT IN ('pending', 'cancelled')` | |
| 유효 매출 | `orders.status NOT IN ('pending', 'cancelled', 'refunded')` | 환불도 제외 |
| 활성 상품 | `products.status = 'active'` | |
| 품절 상품 | `products.status = 'out_of_stock'` | |
| 활성 고객 | `customers.status = 'active'` | |
| 휴면 고객 | `customers.status = 'dormant'` | |
| 결제 완료 | `payments.status = 'completed'` | |
| 환불 완료 | `refunds.status = 'completed'` | |

### 포인트 관련

| 비즈니스 용어 | 정확한 위치 | 비고 |
|--------------|-------------|------|
| 포인트 적립 | `customer_points.type = 'earn'` | |
| 포인트 사용 | `customer_points.type = 'use'` | |
| 포인트 만료 | `customer_points.type = 'expire'` | |
| 보유 포인트 | `customers.point_balance` | 현재 잔액 |
| 누적 구매금액 | `customers.total_purchase` | |

### 고객 등급 관련

| 비즈니스 용어 | SQL 조건 |
|--------------|----------|
| 브론즈 | `customers.grade = 'bronze'` |
| 실버 | `customers.grade = 'silver'` |
| 골드 | `customers.grade = 'gold'` |
| VIP | `customers.grade = 'vip'` |
