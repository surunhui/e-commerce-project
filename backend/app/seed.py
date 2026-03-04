from datetime import datetime, timedelta
from decimal import Decimal
import random
import uuid

from sqlalchemy import func
from sqlalchemy.orm import Session

from .models import User, Product, Order, SystemLog


CITIES = ["广州", "深圳", "北京", "上海", "杭州", "成都"]
CATEGORIES = ["3C数码", "家电", "美妆", "服饰", "食品", "家居"]
API_PATHS = ["/pay", "/login", "/order/create", "/product/list", "/cart/checkout", "/coupon/apply"]
NODES = ["广州南机房", "深圳机房", "华北机房", "华东机房"]
ORDER_STATUSES = ["pending", "paid", "completed", "cancelled"]


def random_time_within(days: int = 3) -> datetime:
    now = datetime.now()
    minutes = random.randint(0, days * 24 * 60)
    return now - timedelta(minutes=minutes)


def maybe_status_code(api_path: str, ts: datetime) -> int:
    base = [200] * 90 + [404] * 5 + [500] * 5
    if api_path == "/pay" and ts > datetime.now() - timedelta(hours=1):
        base = [200] * 65 + [500] * 30 + [404] * 5
    return random.choice(base)


def seed_data(db: Session):
    existing = db.query(func.count(User.id)).scalar() or 0
    if existing >= 500:
        return

    users = []
    for i in range(500):
        users.append(
            User(
                username=f"user_{i+1:04d}",
                email=f"user_{i+1:04d}@eops.local",
                city=random.choice(CITIES),
                created_at=random_time_within(60),
            )
        )
    db.bulk_save_objects(users)
    db.commit()

    products = []
    for i in range(500):
        price = Decimal(random.randint(19, 3999)) + Decimal("0.99")
        products.append(
            Product(
                name=f"SKU-{i+1:04d}",
                category=random.choice(CATEGORIES),
                price=price,
                stock=random.randint(0, 1500),
                created_at=random_time_within(45),
            )
        )
    db.bulk_save_objects(products)
    db.commit()

    user_ids = [u[0] for u in db.query(User.id).all()]
    products_rows = db.query(Product.id, Product.price).all()

    orders = []
    logs = []

    for _ in range(500):
        user_id = random.choice(user_ids)
        product_id, price = random.choice(products_rows)
        qty = random.randint(1, 5)
        status = random.choices(ORDER_STATUSES, weights=[18, 18, 52, 12])[0]
        trace_id = uuid.uuid4().hex
        created_at = random_time_within(3)
        api_path = random.choice(API_PATHS)
        node = random.choice(NODES)
        pay_duration = random.randint(80, 2600)

        orders.append(
            Order(
                user_id=user_id,
                product_id=product_id,
                quantity=qty,
                amount=Decimal(price) * qty,
                status=status,
                pay_duration_ms=pay_duration,
                trace_id=trace_id,
                api_path=api_path,
                server_node=node,
                created_at=created_at,
            )
        )

        status_code = maybe_status_code(api_path, created_at)
        response_time = random.randint(60, 900)
        if api_path == "/pay" and created_at > datetime.now() - timedelta(hours=1):
            response_time = random.randint(300, 2200)
        if status_code == 500:
            response_time = max(response_time, random.randint(800, 2600))

        logs.append(
            SystemLog(
                api_path=api_path,
                status_code=status_code,
                response_time_ms=response_time,
                server_node=node,
                trace_id=trace_id,
                created_at=created_at,
            )
        )

    for _ in range(80):
        created_at = datetime.now() - timedelta(minutes=random.randint(1, 59))
        node = random.choice(["广州南机房", "深圳机房"])
        api_path = "/pay"
        trace_id = uuid.uuid4().hex
        status_code = random.choices([200, 500, 404], weights=[25, 70, 5])[0]
        response_time = random.randint(500, 2600)
        logs.append(
            SystemLog(
                api_path=api_path,
                status_code=status_code,
                response_time_ms=response_time,
                server_node=node,
                trace_id=trace_id,
                created_at=created_at,
            )
        )

    db.bulk_save_objects(orders)
    db.bulk_save_objects(logs)
    db.commit()