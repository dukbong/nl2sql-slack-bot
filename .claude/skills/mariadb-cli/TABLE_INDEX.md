# 테이블 인덱스 (TABLE INDEX)

> **용도:** 질문에 관련된 테이블을 빠르게 찾기 위한 인덱스
> **총 테이블:** 15개

---

## 사용 방법

1. 사용자 질문에서 키워드 추출
2. 아래 카테고리/테이블명에서 관련 테이블 식별
3. 필요한 테이블만 `DESCRIBE table_name;` 으로 스키마 조회
4. 조회된 스키마 기반으로 쿼리 작성

---

## 주문 (Order) - 2개
| 테이블 | 설명 | 주요 컬럼 |
|--------|------|-----------|
| orders | 주문 기본 정보 (핵심) | id, order_number, customer_id, seller_id, status, total_amount, final_amount, order_date |
| order_items | 주문 상품 상세 | id, order_id, product_id, option_id, quantity, unit_price, total_price |

## 상품 (Product) - 3개
| 테이블 | 설명 | 주요 컬럼 |
|--------|------|-----------|
| products | 상품 기본 정보 (핵심) | id, name, category_id, seller_id, price, cost_price, list_price, stock, status |
| product_categories | 상품 카테고리 (계층형) | id, name, parent_id, depth |
| product_options | 상품 옵션 | id, product_id, name, additional_price, stock, is_active |

## 고객 (Customer) - 2개
| 테이블 | 설명 | 주요 컬럼 |
|--------|------|-----------|
| customers | 고객 기본 정보 | id, name, email, phone, grade, total_purchase, point_balance, status |
| customer_points | 포인트 적립/차감 내역 | id, customer_id, type, amount, reason, order_id |

## 결제 (Payment) - 2개
| 테이블 | 설명 | 주요 컬럼 |
|--------|------|-----------|
| payments | 결제 정보 | id, order_id, method, amount, status, paid_at |
| refunds | 환불 정보 | id, order_id, payment_id, amount, reason, type, status |

## 판매자 (Seller) - 1개
| 테이블 | 설명 | 주요 컬럼 |
|--------|------|-----------|
| sellers | 판매자 정보 | id, name, business_number, commission_rate, status |

## 리뷰 (Review) - 1개
| 테이블 | 설명 | 주요 컬럼 |
|--------|------|-----------|
| reviews | 상품 리뷰 | id, order_item_id, customer_id, product_id, rating, content |

## 쿠폰 (Coupon) - 2개
| 테이블 | 설명 | 주요 컬럼 |
|--------|------|-----------|
| coupons | 쿠폰 정보 | id, code, name, discount_type, discount_value, min_order_amount, valid_from, valid_until |
| coupon_usage | 쿠폰 사용 내역 | id, coupon_id, customer_id, order_id, discount_applied, used_at |

## 배송 (Shipping) - 1개
| 테이블 | 설명 | 주요 컬럼 |
|--------|------|-----------|
| shipping | 배송 정보 | id, order_id, carrier, tracking_number, status, shipped_at, delivered_at |

## 재고 (Inventory) - 1개
| 테이블 | 설명 | 주요 컬럼 |
|--------|------|-----------|
| inventory_log | 재고 변동 이력 | id, product_id, type, quantity, reason, stock_after |

---

## 테이블 관계 (JOIN)

### 핵심 관계
```
customers --< orders --< order_items >-- products
                |                          |
                |--< payments              |--< product_options
                |--< refunds               |--< reviews
                |--< shipping              |-- product_categories
                |--< coupon_usage
                |
sellers --------+
```

### 자주 사용하는 JOIN 패턴

| 목적 | JOIN |
|------|------|
| 주문+상품 | `orders o JOIN order_items oi ON o.id = oi.order_id JOIN products p ON oi.product_id = p.id` |
| 주문+결제 | `orders o JOIN payments p ON o.id = p.order_id` |
| 주문+고객 | `orders o JOIN customers c ON o.customer_id = c.id` |
| 주문+판매자 | `orders o JOIN sellers s ON o.seller_id = s.id` |
| 주문+배송 | `orders o JOIN shipping sh ON o.id = sh.order_id` |
| 상품+카테고리 | `products p JOIN product_categories pc ON p.category_id = pc.id` |
| 상품+리뷰 | `products p JOIN reviews r ON p.id = r.product_id` |
| 쿠폰 사용 이력 | `coupons c JOIN coupon_usage cu ON c.id = cu.coupon_id` |
