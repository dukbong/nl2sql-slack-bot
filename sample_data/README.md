# Sample Database Setup

## Quick Start (Docker)

```bash
docker-compose up -d
```

MariaDB가 `localhost:3306`에서 실행되며, `init_db.sql`이 자동으로 적용됩니다.

## Manual Setup

```bash
mysql -u root -p < sample_data/init_db.sql
```

## Database Info

| 항목 | 값 |
|------|-----|
| Database | ecommerce |
| Port | 3306 |
| User | root (Docker 기본) |
| Password | root (Docker 기본) |

## Schema Overview

| 테이블 | 설명 | 시드 데이터 |
|--------|------|-------------|
| sellers | 판매자 | 5건 |
| product_categories | 상품 카테고리 | 10건 |
| products | 상품 | 30건 |
| product_options | 상품 옵션 | 20건 |
| customers | 고객 | 20건 |
| customer_points | 포인트 내역 | 30건 |
| orders | 주문 | 100건 |
| order_items | 주문 상품 | ~200건 |
| payments | 결제 | 100건 |
| refunds | 환불 | 15건 |
| reviews | 리뷰 | 50건 |
| coupons | 쿠폰 | 10건 |
| coupon_usage | 쿠폰 사용 | 20건 |
| shipping | 배송 | 80건 |
| inventory_log | 재고 변동 | 40건 |

## .env Configuration

```bash
cp .env.example .env
# Edit .env with your database credentials
```
