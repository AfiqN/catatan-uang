from enum import Enum
from typing import Optional, List
from pydantic import BaseModel, Field


class ExpenseAction(str, Enum):
    CREATE = "CREATE"        # Catat pengeluaran baru (1 atau banyak item)
    UPDATE = "UPDATE"        # Revisi / perbarui pengeluaran yang sudah ada
    DELETE = "DELETE"        # Hapus / batalkan pengeluaran
    REPORT = "REPORT"        # Laporan / rekap ringkasan harian / bulanan / sisa anggaran
    INCOME = "INCOME"        # Catat pemasukan / gaji bulan berjalan
    QUERY = "QUERY"          # Cari histori / rincian / breakdown daftar transaksi
    CLARIFY = "CLARIFY"      # Pertanyaan umum, sapaan, atau pesan ambigu


class ExpenseItem(BaseModel):
    item: str = Field(
        default="",
        description="Nama barang, makanan, keperluan, atau sumber pemasukan (Title Case)"
    )
    amount: int = Field(
        default=0,
        description="Nominal dalam Rupiah (integer tanpa titik/koma)"
    )
    category: str = Field(
        default="Lain-lain",
        description="Kategori resmi pengeluaran"
    )
    date: str = Field(
        default="",
        description="Tanggal transaksi dalam format YYYY-MM-DD"
    )
    notes: Optional[str] = Field(
        default="",
        description="Catatan tambahan bila ada"
    )
    target_row: Optional[int] = Field(
        default=None,
        description="Nomor baris transaksi di Google Sheets jika aksi adalah UPDATE atau DELETE"
    )


class ParsedExpense(BaseModel):
    action: ExpenseAction = Field(
        default=ExpenseAction.CREATE,
        description="Aksi transaksi: CREATE, UPDATE, DELETE, REPORT, INCOME, QUERY, atau CLARIFY"
    )
    is_valid: bool = Field(
        ...,
        description="True jika instruksi valid untuk dieksekusi (CREATE, UPDATE, DELETE, REPORT, INCOME, QUERY). False jika CLARIFY."
    )
    items: List[ExpenseItem] = Field(
        default_factory=list,
        description="Daftar item pengeluaran atau pemasukan yang diekstrak."
    )
    report_period: Optional[str] = Field(
        default=None,
        description="Periode laporan jika action adalah REPORT: 'today', 'yesterday', 'this_month', atau 'custom'"
    )
    report_month: Optional[str] = Field(
        default=None,
        description="Bulan spesifik dalam format YYYY-MM jika action adalah REPORT bulanan (contoh '2026-12' atau '2026-11')"
    )
    report_category: Optional[str] = Field(
        default=None,
        description="Nama kategori resmi jika pengguna memfilter kategori tertentu pada REPORT atau QUERY"
    )
    query_keyword: Optional[str] = Field(
        default=None,
        description="Kata kunci pencarian item jika action adalah QUERY (contoh: 'bensin', 'kopi'). Kosongkan (null) jika pengguna hanya minta breakdown/daftar seluruh item dalam suatu kategori atau periode."
    )
    query_date: Optional[str] = Field(
        default=None,
        description="Tanggal spesifik jika action adalah QUERY untuk tepat 1 tanggal (format YYYY-MM-DD)"
    )
    query_start_date: Optional[str] = Field(
        default=None,
        description="Tanggal awal rentang pencarian jika action adalah QUERY (format YYYY-MM-DD, contoh awal bulan: '2026-11-01')"
    )
    query_end_date: Optional[str] = Field(
        default=None,
        description="Tanggal akhir rentang pencarian jika action adalah QUERY (format YYYY-MM-DD, contoh akhir bulan atau hari ini: '2026-11-30')"
    )
    query_wants_breakdown: bool = Field(
        default=False,
        description="True jika pengguna meminta daftar/list/breakdown/rincian item transaksi ('apa saja', 'breakdown', 'list', 'detail'). False jika pertanyaan spesifik seperti 'kapan terakhir beli X?'."
    )
    clarification_needed: Optional[str] = Field(
        default=None,
        description="Pesan ramah untuk pengguna jika sapaan, butuh klarifikasi nominal/item, atau bukan transaksi. DILARANG menggunakan emotikon."
    )


class InboundMessage(BaseModel):
    message_id: str
    from_number: str
    timestamp: str
    text: str
