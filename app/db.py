from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def make_sessionmaker(url: str) -> sessionmaker:
    return sessionmaker(create_engine(url, pool_pre_ping=True), expire_on_commit=False)
