from typing import Optional, List
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_CATEGORIES_CSV = (
    "Makanan & Minuman,"
    "Transportasi,"
    "Hunian & Utilitas,"
    "Tagihan & Langganan,"
    "Kebutuhan Harian,"
    "Belanja & Hiburan,"
    "Kesehatan,"
    "Lain-lain"
)


class Settings(BaseSettings):
    # WhatsApp Cloud API (opsional, hanya jika tidak memakai Baileys Gateway)
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = "catatan_uang_verify_token"

    # LLM (Google Gemini API)
    gemini_api_key: str = ""
    llm_model: str = "gemini-3.5-flash-lite"

    # Google Sheets
    spreadsheet_id: str = ""
    google_service_account_file: str = "credentials.json"
    google_sheet_webhook_url: Optional[str] = ""
    spreadsheet_sheet_name: str = "Transaksi"

    # Personalisasi Keuangan (bisa diatur sendiri di .env)
    expense_categories: str = DEFAULT_CATEGORIES_CSV
    default_savings_target: int = 0

    # Keamanan & Anti-Abuse
    allowed_numbers: str = ""
    webhook_secret: str = ""
    internal_api_key: str = ""
    enable_test_endpoint: bool = False
    rate_limit_per_minute: int = 20
    max_message_length: int = 1000

    # Server
    host: str = "127.0.0.1"
    port: int = 8000

    @property
    def category_list(self) -> List[str]:
        cats = [c.strip() for c in self.expense_categories.split(",") if c.strip()]
        return cats if cats else [c.strip() for c in DEFAULT_CATEGORIES_CSV.split(",")]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
