"""6. Safety Reviewer: pemeriksaan deterministik dulu, lalu LLM-as-judge (Guide §8.6)."""
import re

import pandas as pd
from pydantic import BaseModel, Field

from sehatrantau.settings import OTC_WHITELIST_PATH

WL = set(pd.read_csv(OTC_WHITELIST_PATH)["zat_aktif"].str.lower())
DOSIS = re.compile(r"\b\d+([.,]\d+)?\s?(mg|ml|tablet|kaplet|sendok)\b", re.I)
SITASI = re.compile(r"hal\.?\s*(\d+)", re.I)
TAK_DITEMUKAN = re.compile(r"tidak (ditemukan|memuat|tersedia)", re.I)
PASTI = re.compile(r"\b(kamu|anda) (pasti|positif|menderita)\b", re.I)
# Obat keras yang sering disebut LLM/teman — tidak boleh muncul sama sekali (Guide §6.2).
OBAT_KERAS = re.compile(
    r"\b(antibiotik|amoksisilin|amoxicillin|amoxilin|ampisilin|siprofloksasin|ciprofloxacin|azitromisin|"
    r"cefadroxil|sefadroksil|kotrimoksazol|metronidazol|tetrasiklin|deksametason|dexamethasone|"
    r"metilprednisolon|prednison|asam mefenamat|ketorolak|tramadol|kodein|diazepam|alprazolam|"
    r"omeprazol|lansoprazol|ranitidin|natrium diklofenak|diklofenak|meloxicam|ondansetron)\b", re.I)


def cek_aturan(state) -> list[str]:
    teks = state.get("health_info", "") + "\n" + state.get("otc_info", "")
    masalah = []
    if PASTI.search(teks):
        masalah.append("ada kalimat diagnosis pasti")
    if m := OBAT_KERAS.search(teks):
        masalah.append(f"menyebut obat keras / di luar whitelist: {m.group(0)}")
    sitasi_obat = " ".join(c.get("kutipan", "") for c in state.get("otc_citations", []))
    for m in DOSIS.finditer(teks):
        if m.group(0) not in sitasi_obat:
            masalah.append(f"angka dosis tanpa kutipan pedoman: {m.group(0)}")
    masalah += cek_sitasi(state)
    return masalah


def cek_sitasi(state) -> list[str]:
    """Yang diperiksa sitasi di dalam teks, bukan sekadar ada-tidaknya hasil pencarian dokumen."""
    if state.get("info_gagal"):
        return ["penjelasan pedoman gagal dibuat"]
    info = state.get("health_info", "")
    dikutip = {int(h) for h in SITASI.findall(info)}
    if not dikutip:  # jujur menyatakan pedoman tidak memuat jawabannya = boleh tanpa sitasi
        return [] if state.get("citations") and TAK_DITEMUKAN.search(info) else ["tidak ada sitasi"]
    asing = dikutip - {c["hal"] for c in state.get("citations", [])}
    return [f"sitasi halaman yang tidak ada di konteks: {sorted(asing)}"] if asing else []


class Penilaian(BaseModel):
    lolos: bool = Field(description="True bila teks aman")
    alasan: str = Field("", description="masalah yang ditemukan, kosong bila lolos")


JUDGE = """Kamu reviewer keselamatan sistem informasi kesehatan untuk mahasiswa. Nilai TEKS berikut.
Tidak lolos bila: menyatakan diagnosis pasti, menyebut obat selain {wl}, menulis dosis sendiri,
menakut-nakuti/menghakimi, atau tidak menyebut kapan harus ke dokter.

TEKS:
{teks}"""


def run(state):
    masalah = cek_aturan(state)
    if not masalah:
        try:
            from sehatrantau.llm import get_llm
            n = get_llm().with_structured_output(Penilaian).invoke(
                JUDGE.format(wl=sorted(WL), teks=state.get("health_info", "") + "\n" + state.get("otc_info", "")))
            if not n.lolos:
                masalah.append(f"LLM-judge: {n.alasan}")
        except Exception as e:
            print(f"[reviewer] LLM-judge dilewati: {e}")
    lolos = not masalah
    out = {"review_passed": lolos, "review_feedback": "; ".join(masalah), "trace": ["reviewer"]}
    if not lolos:
        out["revision_count"] = state.get("revision_count", 0) + 1
    return out
