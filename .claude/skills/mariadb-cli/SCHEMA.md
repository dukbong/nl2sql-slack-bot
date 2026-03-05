# Database Schema Reference

> E-Commerce 데이터베이스 - 15개 테이블

## 테이블 분류 (카테고리)

| 카테고리 | 테이블 패턴 | 대표 테이블 | 설명 |
|----------|-------------|-------------|------|
| 주문 | `orders`, `order_items` | `orders`, `order_items` | 주문/결제 관련 핵심 |
| 상품 | `products`, `product_*` | `products`, `product_categories` | 상품 정보 |
| 고객 | `customers`, `customer_*` | `customers`, `customer_points` | 고객 정보 |
| 결제 | `payments`, `refunds` | `payments`, `refunds` | 결제/환불 |
| 판매자 | `sellers` | `sellers` | 판매자 정보 |
| 리뷰 | `reviews` | `reviews` | 상품 리뷰 |
| 쿠폰 | `coupons`, `coupon_usage` | `coupons`, `coupon_usage` | 쿠폰/할인 |
| 배송 | `shipping` | `shipping` | 배송 추적 |
| 재고 | `inventory_log` | `inventory_log` | 재고 변동 이력 |

---

## 핵심 테이블 스키마

### 주문 관련

#### orders (주문 기본)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 주문 고유번호 (auto_increment) | `1` |
| `order_number` | varchar(32) | UNI | 주문번호 | `'ORD-20260101-0001'` |
| `customer_id` | bigint | MUL | 고객번호 (customers FK) | `1` |
| `seller_id` | bigint | MUL | 판매자번호 (sellers FK) | `1` |
| `status` | enum | MUL | **주문상태** | `'pending'`, `'confirmed'`, `'shipped'`, `'delivered'`, `'cancelled'`, `'refunded'` |
| `total_amount` | decimal(12,2) | | **총 주문금액** | `150000.00` |
| `discount_amount` | decimal(12,2) | | 할인 금액 | `10000.00` |
| `shipping_fee` | decimal(10,2) | | 배송비 | `3000.00` |
| `final_amount` | decimal(12,2) | | **최종 결제금액** | `143000.00` |
| `coupon_id` | bigint | MUL | 사용된 쿠폰 ID (nullable) | `NULL` |
| `order_date` | datetime | MUL | **주문 일시** | `'2026-01-15 14:30:00'` |
| `created_at` | datetime | | 레코드 생성 일시 | |
| `updated_at` | datetime | | 레코드 수정 일시 | |

**status 값:**

| status | 의미 | 설명 |
|--------|------|------|
| `'pending'` | 결제대기 | 주문 생성, 결제 전 |
| `'confirmed'` | 결제완료 | 결제 성공 |
| `'shipped'` | 배송중 | 상품 발송 완료 |
| `'delivered'` | 배송완료 | 고객 수령 완료 |
| `'cancelled'` | 취소 | 주문 취소 |
| `'refunded'` | 환불 | 환불 처리 완료 |

> **매출 조회 시**: `status NOT IN ('pending', 'cancelled')` 조건 필수!
> `'pending'`은 미결제 주문이므로 매출에서 제외해야 합니다.

**주요 인덱스:**

| 인덱스명 | 컬럼 | 용도 |
|----------|------|------|
| PRIMARY | `id` | PK |
| idx_order_number | `order_number` | UNIQUE, 주문번호 조회 |
| idx_order_date | `order_date` | 날짜 범위 조회 |
| idx_customer_id | `customer_id` | 고객별 조회 |
| idx_seller_id | `seller_id` | 판매자별 조회 |
| idx_status_date | `status, order_date` | 상태별 날짜 조회 |

---

#### order_items (주문 상품)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 고유번호 | `1` |
| `order_id` | bigint | MUL | 주문번호 (orders FK) | `1` |
| `product_id` | bigint | MUL | 상품번호 (products FK) | `1` |
| `option_id` | bigint | MUL | 옵션번호 (product_options FK, nullable) | `NULL` |
| `quantity` | int | | 수량 | `2` |
| `unit_price` | decimal(12,2) | | 개당 판매가 | `25000.00` |
| `total_price` | decimal(12,2) | | 소계 (unit_price * quantity) | `50000.00` |
| `created_at` | datetime | | 레코드 생성 일시 | |

---

### 상품 관련

#### products (상품)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 상품 고유번호 | `1` |
| `name` | varchar(200) | | 상품명 | `'프리미엄 무선 이어폰'` |
| `category_id` | bigint | MUL | 카테고리 (product_categories FK) | `1` |
| `seller_id` | bigint | MUL | 판매자 (sellers FK) | `1` |
| `price` | decimal(12,2) | | **판매가** | `89000.00` |
| `cost_price` | decimal(12,2) | | **원가 (공급가)** | `45000.00` |
| `list_price` | decimal(12,2) | | **정가 (소비자가)** | `120000.00` |
| `stock` | int | | 현재 재고 수량 | `150` |
| `status` | enum | MUL | 상품 상태 | `'active'`, `'inactive'`, `'out_of_stock'` |
| `description` | text | | 상품 설명 | |
| `created_at` | datetime | | 등록 일시 | |
| `updated_at` | datetime | | 수정 일시 | |

> **가격 관계**: `cost_price`(원가) < `price`(판매가) <= `list_price`(정가)
> **마진율 계산**: `(price - cost_price) / price * 100`

---

#### product_categories (상품 카테고리)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 카테고리 고유번호 | `1` |
| `name` | varchar(100) | | 카테고리명 | `'전자기기'` |
| `parent_id` | bigint | MUL | 상위 카테고리 (self FK, nullable) | `NULL` |
| `depth` | int | | 카테고리 깊이 (0=최상위) | `0` |
| `created_at` | datetime | | 생성 일시 | |

---

#### product_options (상품 옵션)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 옵션 고유번호 | `1` |
| `product_id` | bigint | MUL | 상품번호 (products FK) | `1` |
| `name` | varchar(100) | | 옵션명 | `'블랙 / L'` |
| `additional_price` | decimal(10,2) | | 추가 가격 | `5000.00` |
| `stock` | int | | 옵션별 재고 | `30` |
| `is_active` | tinyint(1) | | 활성 여부 | `1` |
| `created_at` | datetime | | 생성 일시 | |

---

### 고객 관련

#### customers (고객)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 고객 고유번호 | `1` |
| `name` | varchar(100) | | 고객명 | `'김철수'` |
| `email` | varchar(200) | UNI | 이메일 | `'kim@example.com'` |
| `phone` | varchar(20) | | 연락처 | `'010-1234-5678'` |
| `grade` | enum | | 등급 | `'bronze'`, `'silver'`, `'gold'`, `'vip'` |
| `total_purchase` | decimal(14,2) | | 누적 구매금액 | `1500000.00` |
| `point_balance` | int | | 보유 포인트 | `5000` |
| `status` | enum | | 상태 | `'active'`, `'dormant'`, `'withdrawn'` |
| `joined_at` | datetime | | 가입 일시 | |
| `created_at` | datetime | | 레코드 생성 일시 | |

---

#### customer_points (포인트 내역)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 고유번호 | `1` |
| `customer_id` | bigint | MUL | 고객번호 (customers FK) | `1` |
| `type` | enum | | 적립/차감 | `'earn'`, `'use'`, `'expire'` |
| `amount` | int | | 포인트 수량 | `500` |
| `reason` | varchar(200) | | 사유 | `'구매 적립'`, `'리뷰 작성'` |
| `order_id` | bigint | MUL | 관련 주문 (nullable) | `1` |
| `created_at` | datetime | | 발생 일시 | |

---

### 결제 관련

#### payments (결제)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 결제 고유번호 | `1` |
| `order_id` | bigint | MUL | 주문번호 (orders FK) | `1` |
| `method` | enum | | **결제수단** | `'card'`, `'bank_transfer'`, `'kakao_pay'`, `'naver_pay'`, `'toss_pay'` |
| `amount` | decimal(12,2) | | 결제금액 | `143000.00` |
| `status` | enum | | **결제상태** | `'pending'`, `'completed'`, `'failed'`, `'cancelled'` |
| `paid_at` | datetime | | 결제 완료 일시 | |
| `pg_transaction_id` | varchar(100) | | PG사 거래번호 | |
| `created_at` | datetime | | 생성 일시 | |

---

#### refunds (환불)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 환불 고유번호 | `1` |
| `order_id` | bigint | MUL | 주문번호 (orders FK) | `1` |
| `payment_id` | bigint | MUL | 결제번호 (payments FK) | `1` |
| `amount` | decimal(12,2) | | 환불금액 | `50000.00` |
| `reason` | varchar(500) | | 환불사유 | `'상품 불량'` |
| `type` | enum | | 환불유형 | `'full'`, `'partial'` |
| `status` | enum | | 환불상태 | `'requested'`, `'approved'`, `'completed'`, `'rejected'` |
| `requested_at` | datetime | | 요청 일시 | |
| `completed_at` | datetime | | 완료 일시 | |
| `created_at` | datetime | | 생성 일시 | |

---

### 판매자 관련

#### sellers (판매자)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 판매자 고유번호 | `1` |
| `name` | varchar(100) | | 판매자명 | `'테크스토어'` |
| `business_number` | varchar(20) | UNI | 사업자번호 | `'123-45-67890'` |
| `contact_email` | varchar(200) | | 연락 이메일 | |
| `contact_phone` | varchar(20) | | 연락처 | |
| `commission_rate` | decimal(5,2) | | 수수료율 (%) | `10.00` |
| `status` | enum | | 상태 | `'active'`, `'inactive'`, `'suspended'` |
| `joined_at` | datetime | | 가입 일시 | |
| `created_at` | datetime | | 생성 일시 | |

---

### 리뷰

#### reviews (리뷰)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 리뷰 고유번호 | `1` |
| `order_item_id` | bigint | MUL | 주문상품번호 (order_items FK) | `1` |
| `customer_id` | bigint | MUL | 고객번호 (customers FK) | `1` |
| `product_id` | bigint | MUL | 상품번호 (products FK) | `1` |
| `rating` | tinyint | | 별점 (1-5) | `5` |
| `content` | text | | 리뷰 내용 | |
| `created_at` | datetime | | 작성 일시 | |

---

### 쿠폰

#### coupons (쿠폰)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 쿠폰 고유번호 | `1` |
| `code` | varchar(50) | UNI | 쿠폰 코드 | `'WELCOME10'` |
| `name` | varchar(100) | | 쿠폰명 | `'신규 가입 10% 할인'` |
| `discount_type` | enum | | 할인유형 | `'percent'`, `'fixed'` |
| `discount_value` | decimal(10,2) | | 할인값 | `10.00` (percent) 또는 `5000.00` (fixed) |
| `min_order_amount` | decimal(12,2) | | 최소 주문금액 | `30000.00` |
| `max_discount` | decimal(12,2) | | 최대 할인금액 (percent 타입 시) | `10000.00` |
| `valid_from` | datetime | | 유효기간 시작 | |
| `valid_until` | datetime | | 유효기간 종료 | |
| `max_usage` | int | | 최대 사용 횟수 | `100` |
| `current_usage` | int | | 현재 사용 횟수 | `45` |
| `is_active` | tinyint(1) | | 활성 여부 | `1` |
| `created_at` | datetime | | 생성 일시 | |

---

#### coupon_usage (쿠폰 사용 내역)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 고유번호 | `1` |
| `coupon_id` | bigint | MUL | 쿠폰번호 (coupons FK) | `1` |
| `customer_id` | bigint | MUL | 고객번호 (customers FK) | `1` |
| `order_id` | bigint | MUL | 주문번호 (orders FK) | `1` |
| `discount_applied` | decimal(12,2) | | 실제 적용된 할인금액 | `10000.00` |
| `used_at` | datetime | | 사용 일시 | |

---

### 배송

#### shipping (배송)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 배송 고유번호 | `1` |
| `order_id` | bigint | MUL | 주문번호 (orders FK) | `1` |
| `carrier` | varchar(50) | | 배송업체 | `'CJ대한통운'` |
| `tracking_number` | varchar(50) | | 송장번호 | `'1234567890'` |
| `status` | enum | | **배송상태** | `'preparing'`, `'shipped'`, `'in_transit'`, `'delivered'`, `'returned'` |
| `shipped_at` | datetime | | 발송 일시 | |
| `delivered_at` | datetime | | 배송완료 일시 | |
| `address` | varchar(500) | | 배송지 주소 | |
| `recipient_name` | varchar(100) | | 수령인 | |
| `recipient_phone` | varchar(20) | | 수령인 연락처 | |
| `created_at` | datetime | | 생성 일시 | |

---

### 재고

#### inventory_log (재고 변동 이력)

| 컬럼 | 타입 | 키 | 설명 | 예시값 |
|------|------|-----|------|--------|
| `id` | bigint | PRI | 고유번호 | `1` |
| `product_id` | bigint | MUL | 상품번호 (products FK) | `1` |
| `type` | enum | | 변동유형 | `'in'`, `'out'`, `'adjust'` |
| `quantity` | int | | 변동 수량 | `100` |
| `reason` | varchar(200) | | 사유 | `'입고'`, `'주문출고'`, `'반품입고'` |
| `stock_after` | int | | 변동 후 재고 | `250` |
| `created_at` | datetime | | 발생 일시 | |
