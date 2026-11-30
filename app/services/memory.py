import os
import json
import time
import logging
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data")
MEMORY_FILE = os.path.join(DATA_DIR, "recent_transactions.json")

CHAT_CONTEXT_TTL_SECONDS = 900  # 15 menit
MAX_CHAT_TURNS = 5


class TransactionMemory:
    """
    Menyimpan:
    1. Riwayat transaksi terkini per pengguna (persisten ke disk) untuk mendukung:
       - Revisi kontekstual ("yang tadi salah, harusnya 20 ribu")
       - Pembatalan / hapus ("batalin transaksi barusan")
       - Pencocokan item kontekstual ("ralat kopi tadi")
    2. Short-term conversation memory (in-memory, TTL 15 menit) untuk mendukung
       pertanyaan lanjutan natural ("breakdown apa saja", "kalau bulan lalu?").
    """

    def __init__(self):
        self._memory: Dict[str, List[Dict[str, Any]]] = {}
        self._chat_turns: Dict[str, List[Dict[str, Any]]] = {}
        self._load()

    def _load(self):
        try:
            if not os.path.exists(DATA_DIR):
                os.makedirs(DATA_DIR, exist_ok=True)
            if os.path.exists(MEMORY_FILE):
                with open(MEMORY_FILE, "r", encoding="utf-8") as f:
                    self._memory = json.load(f)
            else:
                self._memory = {}
        except Exception as exc:
            logger.warning(f"Gagal memuat memori transaksi: {exc}. Menggunakan memori kosong.")
            self._memory = {}

    def _save(self):
        try:
            if not os.path.exists(DATA_DIR):
                os.makedirs(DATA_DIR, exist_ok=True)
            with open(MEMORY_FILE, "w", encoding="utf-8") as f:
                json.dump(self._memory, f, ensure_ascii=False, indent=2)
        except Exception as exc:
            logger.error(f"Gagal menyimpan memori transaksi ke disk: {exc}")

    def get_recent_transactions(self, sender: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Mengembalikan daftar transaksi terbaru (paling baru berada di indeks 0)."""
        txs = self._memory.get(sender, [])
        return txs[:limit]

    def add_transaction(self, sender: str, tx: Dict[str, Any]):
        """Menambahkan transaksi baru ke urutan teratas (paling baru)."""
        if sender not in self._memory:
            self._memory[sender] = []
        self._memory[sender].insert(0, tx)
        self._memory[sender] = self._memory[sender][:20]
        self._save()

    def get_transaction_by_row(self, sender: str, row: int) -> Optional[Dict[str, Any]]:
        """Mencari transaksi berdasarkan nomor baris di Google Sheets."""
        for tx in self._memory.get(sender, []):
            if tx.get("row") == row:
                return tx
        return None

    def get_last_transaction(self, sender: str) -> Optional[Dict[str, Any]]:
        """Mengambil transaksi paling terakhir (terbaru)."""
        txs = self._memory.get(sender, [])
        return txs[0] if txs else None

    def update_transaction(self, sender: str, row: int, updated: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Memperbarui transaksi pada baris tertentu."""
        txs = self._memory.get(sender, [])
        for i, tx in enumerate(txs):
            if tx.get("row") == row:
                old_tx = dict(tx)
                tx.update(updated)
                txs[i] = tx
                self._save()
                return old_tx
        return None

    def delete_transaction(self, sender: str, row: int) -> Optional[Dict[str, Any]]:
        """
        Menghapus transaksi pada baris tertentu.
        Menyesuaikan nomor baris transaksi lain yang berada di bawahnya (row > deleted_row)
        karena baris di bawahnya bergeser naik 1 baris di Google Sheets.
        """
        txs = self._memory.get(sender, [])
        deleted_tx = None
        new_list = []
        for tx in txs:
            if tx.get("row") == row and deleted_tx is None:
                deleted_tx = tx
                continue
            if tx.get("row") and tx.get("row") > row:
                tx["row"] = tx["row"] - 1
            new_list.append(tx)

        self._memory[sender] = new_list
        self._save()
        return deleted_tx

    # ------------------------------------------------------------------
    # Short-Term Conversation Memory (In-Memory, TTL 15 menit)
    # ------------------------------------------------------------------
    def add_chat_turn(
        self,
        sender: str,
        user_text: str,
        bot_summary: str,
        meta: Optional[Dict[str, Any]] = None
    ):
        """Menyimpan 1 giliran percakapan terakhir untuk konteks follow-up."""
        now = time.time()
        turns = self._chat_turns.get(sender, [])
        turns = [t for t in turns if (now - t.get("ts", 0)) <= CHAT_CONTEXT_TTL_SECONDS]
        turns.append({
            "ts": now,
            "user": user_text[:300],
            "bot": bot_summary[:300],
            "meta": meta or {}
        })
        self._chat_turns[sender] = turns[-MAX_CHAT_TURNS:]

    def get_recent_chat_turns(self, sender: str, limit: int = 4) -> List[Dict[str, Any]]:
        """Mengembalikan daftar percakapan terakhir yang masih aktif (belum kedaluwarsa)."""
        now = time.time()
        turns = self._chat_turns.get(sender, [])
        active = [t for t in turns if (now - t.get("ts", 0)) <= CHAT_CONTEXT_TTL_SECONDS]
        if len(active) != len(turns):
            self._chat_turns[sender] = active
        return active[-limit:]

    def clear_chat_turns(self, sender: str):
        """Menghapus memori percakapan jangka pendek untuk sender tertentu."""
        self._chat_turns.pop(sender, None)


transaction_memory = TransactionMemory()
