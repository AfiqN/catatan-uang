import logging

from fastapi import FastAPI

from app.routes.bot import router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)


app = FastAPI(
    title="Catatan Uang WhatsApp Bot",
    description="Backend API untuk mencatat pengeluaran via WhatsApp Gateway, LLM, dan Google Sheets",
    version="2.8.0"
)
app.include_router(router)
