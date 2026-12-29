"""Path proyek dan parameter dari .env (Guide §7.3)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
PROCESSED_DIR = DATA_DIR / "processed"
DOCS_DIR = DATA_DIR / "docs"
MODELS_DIR = ROOT / "models"
VECTORSTORE_DIR = ROOT / "vectorstore"
OUTPUTS_DIR = ROOT / "outputs"

CLASSIFIER_PATH = MODELS_DIR / "classifier.joblib"
RED_FLAGS_PATH = CONFIG_DIR / "red_flags.yaml"
OTC_WHITELIST_PATH = CONFIG_DIR / "otc_whitelist.csv"
KAMUS_GEJALA_PATH = CONFIG_DIR / "kamus_gejala_id.csv"
KAMUS_FITUR_PATH = PROCESSED_DIR / "kamus_fitur.csv"
DATA_LATIH_PATH = PROCESSED_DIR / "kaggle_unik.csv"
RINGKASAN_ULASAN_PATH = PROCESSED_DIR / "ringkasan_ulasan_otc.csv"

OOS_THRESHOLD = float(os.getenv("OOS_THRESHOLD", 0.35))
# Di bawah jumlah ini tebakan model hampir selalu lemah, jadi Intake menanyakan gejala lain dulu
MIN_GEJALA = int(os.getenv("MIN_GEJALA", 3))
SERIOUS_PROB = float(os.getenv("SERIOUS_PROB", 0.15))
SELFCARE_MAX_DAYS = float(os.getenv("SELFCARE_MAX_DAYS", 3))
# Pedoman Obat Bebas hal.33: demam lebih dari 39 °C yang tidak turun perlu ke dokter
SELFCARE_MAX_TEMP = float(os.getenv("SELFCARE_MAX_TEMP", 39))
MAX_REVISION = int(os.getenv("MAX_REVISION", 2))
MAX_FOLLOWUP = int(os.getenv("MAX_FOLLOWUP", 2))

LABEL_SUMBER = {
    "ppk_fktp_kmk_1186_2022.pdf": "PPK FKTP 2022",
    "ppk_fktp_kmk_1936_2022_perubahan.pdf": "PPK FKTP 2022 (perubahan)",
    "pedoman_obat_bebas_bebas_terbatas_2007.pdf": "Pedoman Obat Bebas",
}


def label_sumber(source: str) -> str:
    """Nama pendek dokumen untuk sitasi, mis. 'PPK FKTP 2022'."""
    nama = Path(str(source)).name
    return LABEL_SUMBER.get(nama, Path(nama).stem.replace("_", " "))


DISCLAIMER = (
    "Ini BUKAN diagnosis dan bukan resep. SehatRantau hanya memberi indikasi awal dan informasi rujukan, "
    "tidak menggantikan dokter, apoteker, atau tenaga kesehatan. "
    "Bila keluhan memburuk, segera ke Puskesmas/klinik kampus atau hubungi 119."
)
