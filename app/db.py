import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

load_dotenv()  # reads .env on your machine; Render sets real env variables

# Use the psycopg 3 driver, even though Neon's URL just says "postgresql://"
url = os.environ["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://", 1)

engine = create_engine(url, pool_pre_ping=True)  # reconnects after Neon sleeps
SessionLocal = sessionmaker(engine)
