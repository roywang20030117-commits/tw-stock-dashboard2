from sqlalchemy import create_engine, Column, Integer, String, Date
from sqlalchemy.orm import declarative_base
from sqlalchemy.orm import sessionmaker
import os

DB_PATH = os.path.join(os.path.dirname(__file__), 'twse.db')
engine = create_engine(f'sqlite:///{DB_PATH}', connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

class InstitutionalDailyBuy(Base):
    __tablename__ = "institutional_daily_buy"

    id = Column(Integer, primary_key=True, index=True)
    date = Column(Date, index=True)
    stock_id = Column(String, index=True)
    stock_name = Column(String)
    foreign_buy = Column(Integer)  # 外資買賣超
    trust_buy = Column(Integer)    # 投信買賣超
    dealer_buy = Column(Integer)   # 自營商買賣超
    total_buy = Column(Integer)    # 三大法人買賣超
    margin_diff = Column(Integer, default=0)    # 融資增減
    margin_balance = Column(Integer, default=0) # 融資餘額
    short_diff = Column(Integer, default=0)     # 融券增減
    short_balance = Column(Integer, default=0)  # 融券餘額

# Create tables
Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
