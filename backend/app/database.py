from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from dotenv import load_dotenv
import os

load_dotenv()

# PostgreSQL / MySQL recommended:
# postgresql+psycopg://user:password@localhost:5432/eops_dashboard
# mysql+pymysql://user:password@localhost:3306/eops_dashboard
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./eops_dashboard.db")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, future=True, pool_pre_ping=True, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
