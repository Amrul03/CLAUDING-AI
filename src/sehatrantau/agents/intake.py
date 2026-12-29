"""1. Intake Agent: teks bebas -> profil + kode evidence DDXPlus (Guide §5.2).

Alur: ekstraksi profil (LLM structured output, fallback regex) -> ambil 40 kandidat
kode evidence dari kamus gejala via embedding -> LLM memilih kode yang cocok.
Bila gejala yang dikenali kurang dari MIN_GEJALA, ditanyakan gejala lain dengan pilihan yang paling membedakan
penyakit menurut model (classifier.gejala_pembeda).
"""
import re
from functools import lru_cache
from typing import Literal, Optional

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from sehatrantau.agents import classifier, triage
from sehatrantau.settings import KAMUS_FITUR_PATH, KAMUS_GEJALA_PATH, MIN_GEJALA
from sehatrantau.teks import ada_frasa, normalisasi

PERTANYAAN = {
    "gejala_lain": "Ada gejala lain yang kamu rasakan?",
    "usia": "Berapa usiamu?",
    "jenis_kelamin": "Jenis kelaminmu (laki-laki/perempuan)?",
    "durasi": "Sudah berapa hari keluhan ini dirasakan?",
    "suhu": "Berapa suhu tubuhmu kalau sempat diukur? (ketik 'tidak tahu' bila belum)",
}
KATA_DEMAM = ("demam", "meriang", "panas", "menggigil")
KATA_RISIKO = ("hamil", "menyusui", "diabetes", "asma", "penyakit jantung", "gagal ginjal", "sakit ginjal",
               "hipertensi", "darah tinggi", "hiv", "kanker", "penyakit kronis", "cuci darah")
# Kata utuh: "asma" tidak boleh cocok dengan "prasmanan" atau "asmara"
RISIKO = re.compile(rf"\b({'|'.join(KATA_RISIKO)})(ku|mu|nya)?\b")
N_KANDIDAT = 40
N_PILIHAN = 8
# Tidak ditawarkan sebagai pilihan: bukan gejala yang dirasakan, terlalu pribadi, atau mustahil dijawab sendiri
BUKAN_PILIHAN = {"family_history", "history_of_alcohol_consumption", "extra_marital_contacts", "receiving_blood_transfusion",
                 "receiving_unsterile_injections", "irregular_sugar_level", "acute_liver_failure", "coma",
                 "altered_sensorium", "toxic_look_(typhos)", "fluid_overload", "obesity"}
# Gejala yang hampir memastikan satu penyakit di dataset (pain_behind_the_eyes hanya ada di Dengue), jadi pilihan LLM
# baru diterima bila pengguna memang menyebut frasanya. Tanpa ini "migrain sampai ke mata" ditebak Dengue 63%.
WAJIB_FRASA = {"pain_behind_the_eyes": ("belakang mata", "balik mata", "belakang bola mata", "mata terasa ditekan")}


class Ekstraksi(BaseModel):
    usia: Optional[int] = Field(None, description="usia dalam tahun, null bila tidak disebut")
    jenis_kelamin: Optional[Literal["M", "F"]] = Field(None, description="M laki-laki, F perempuan, null bila tidak disebut")
    durasi_hari: Optional[float] = Field(None, description="lama keluhan dalam hari; 'sejak kemarin' = 1; jam = pecahan hari")
    suhu: Optional[float] = Field(None, description="suhu tubuh dalam °C bila disebut")
    kelompok_risiko: bool = Field(False, description="hamil/menyusui/punya penyakit kronis")
    gejala: list[str] = Field(default_factory=list, description="daftar gejala dengan kata-kata pengguna")
    evidences: list[str] = Field(default_factory=list, description="kode evidence dari daftar KANDIDAT yang cocok")


PROMPT = """Kamu asisten intake untuk sistem indikasi awal kesehatan mahasiswa.
Ekstrak profil dan daftar gejala dari cerita pengguna. Jangan menebak nilai yang tidak disebut (isi null).
Pilih kode evidence HANYA dari daftar KANDIDAT yang benar-benar disebut/tersirat jelas oleh pengguna.
Jangan memilih gejala yang tidak disebut.

CERITA PENGGUNA:
{teks}

KANDIDAT (kode :: arti):
{kandidat}"""


# ---------- kamus gejala & pencarian kandidat ----------
@lru_cache
def _kamus() -> pd.DataFrame:
    for p in (KAMUS_GEJALA_PATH, KAMUS_FITUR_PATH):
        if p.exists():
            df = pd.read_csv(p).fillna("")
            if len(df):
                df["teks"] = (df.get("pertanyaan_id", "").astype(str) + " | " + df["pertanyaan_en"].astype(str)
                              + " " + df["nilai_en"].astype(str)).str.strip(" |")
                return df
    return pd.DataFrame(columns=["kode", "teks"])


@lru_cache
def _matriks_kamus():
    from sehatrantau.llm import get_embeddings
    return np.array(get_embeddings().embed_documents(_kamus()["teks"].tolist()))


def kandidat_evidence(teks: str, k: int = N_KANDIDAT) -> list[tuple[str, str]]:
    kamus = _kamus()
    if kamus.empty:
        return []
    from sehatrantau.llm import get_embeddings
    q = np.array(get_embeddings().embed_query(teks))
    skor = _matriks_kamus() @ q
    idx = np.argsort(skor)[::-1][:k]
    return list(zip(kamus["kode"].iloc[idx], kamus["teks"].iloc[idx]))


NEGASI = re.compile(r"(tidak|tak|gak|ga|nggak|enggak|bukan|tanpa|belum)\s+(ada\s+)?$")


@lru_cache
def _sinonim() -> list[tuple[re.Pattern, str]]:
    """Frasa dari kolom pertanyaan_id kamus (dipisah ' / ') -> kode gejala."""
    kamus = _kamus()
    if "pertanyaan_id" not in kamus.columns:
        return []
    pola = []
    for kode, teks in zip(kamus["kode"], kamus["pertanyaan_id"].astype(str)):
        for frasa in (f.strip().lower() for f in teks.split("/")):
            if len(frasa) >= 4:
                pola.append((re.compile(rf"(?<!\w){re.escape(frasa)}(?!\w)"), kode))
    return pola


def frasa_sinonim(teks: str) -> dict[str, str]:
    """{kode gejala: frasa kamus yang dipakai pengguna}"""
    t = teks.lower()
    hasil = {}
    for pola, kode in _sinonim():
        for m in pola.finditer(t) if kode not in hasil else ():
            if not NEGASI.search(t[max(0, m.start() - 15):m.start()]):
                hasil[kode] = m.group()
                break
    if "high_fever" in hasil:  # "demam tinggi" juga cocok dengan frasa "demam"
        hasil.pop("mild_fever", None)
    return hasil


def cocok_sinonim(teks: str) -> list[str]:
    return list(frasa_sinonim(teks))


def pilihan_gejala(evidences: list[str], profile: dict) -> list[str]:
    """Nama gejala (frasa pertama di kamus) yang ditawarkan; kosong bila model/data belum ada, pertanyaannya jadi terbuka."""
    kamus = _kamus()
    if "pertanyaan_id" not in kamus.columns:
        return []
    nama = {k: t.split("/")[0].strip() for k, t in zip(kamus["kode"], kamus["pertanyaan_id"].astype(str)) if t.strip()}
    kecuali, terpakai = set(BUKAN_PILIHAN), {nama.get(e) for e in evidences}
    for k in classifier.load_bundle()["features"] if classifier.CLASSIFIER_PATH.exists() else []:
        if k not in nama or nama[k] in terpakai:  # beberapa kode berbagi nama, mis. chills dan shivering = "menggigil"
            kecuali.add(k)
        terpakai.add(nama.get(k))
    return [nama[k] for k in classifier.gejala_pembeda(evidences, profile, kecuali, N_PILIHAN)]


# ---------- fallback deterministik ----------
def ekstrak_regex(teks: str) -> dict:
    t = teks.lower()
    out = {}
    if m := re.search(r"\b(\d{1,2})\s*(tahun|thn|th)\b", t) or re.search(r"(?:usia|umur)\W*(\d{1,2})\b", t):
        out["usia"] = int(m.group(1))
    if re.search(r"\b(perempuan|wanita|cewek|cewe|female)\b|jenis_kelamin\W*(f|p)\b|hamil|menyusui", t):
        out["jenis_kelamin"] = "F"
    elif re.search(r"\b(laki|laki-laki|pria|cowok|cowo|male)\b|jenis_kelamin\W*(m|l)\b", t):
        out["jenis_kelamin"] = "M"
    if m := re.search(r"(\d+)\s*(hari|minggu|jam)", t):
        n, unit = float(m.group(1)), m.group(2)
        out["durasi_hari"] = n * 7 if unit == "minggu" else (n / 24 if unit == "jam" else n)
    elif "sejak kemarin" in t or "dari kemarin" in t:
        out["durasi_hari"] = 1.0
    elif "hari ini" in t or "tadi pagi" in t:
        out["durasi_hari"] = 0.5
    if m := (re.search(r"\b(3[5-9]|4[0-2])(?:[.,](\d))?\s*(?:°|derajat|c\b)", t)
             or re.search(r"suhu\W*(3[5-9]|4[0-2])(?:[.,](\d))?", t)):
        out["suhu"] = float(f"{m.group(1)}.{m.group(2) or 0}")
    out["kelompok_risiko"] = bool(RISIKO.search(t))
    out["gejala"] = [g.strip() for g in re.split(r",|\bdan\b|\bterus\b|\bjuga\b", teks) if len(g.strip()) > 2]
    return out


def _gabung_teks(state) -> str:
    teks = state.get("user_message", "")
    for k, v in (state.get("user_answers") or {}).items():
        teks += f"\n{k}: {v}"
    return teks


def teks_gejala(state) -> str:
    """Keluhan awal + jawaban "gejala lain", tanpa jawaban usia dll."""
    tambahan = str((state.get("user_answers") or {}).get("gejala_lain", ""))
    return state.get("user_message", "") + ("\n" + tambahan if tambahan else "")


def run(state):
    teks = _gabung_teks(state)
    rx = ekstrak_regex(teks)
    kandidat = []
    try:
        kandidat = kandidat_evidence(teks)
    except Exception as e:  # embedding belum terpasang / gagal unduh
        print(f"[intake] kandidat evidence dilewati: {e}")
    try:
        from sehatrantau.llm import get_llm
        daftar = "\n".join(f"{k} :: {t}" for k, t in kandidat) or "(kamus belum tersedia)"
        hasil: Ekstraksi = get_llm().with_structured_output(Ekstraksi).invoke(
            PROMPT.format(teks=teks, kandidat=daftar))
        llm = hasil.model_dump()
    except Exception as e:  # tanpa API key / LLM gagal -> regex saja
        print(f"[intake] LLM tidak tersedia, pakai regex: {e}")
        llm = {}

    sah = {k for k, _ in kandidat}
    profile = {}
    for f in ("usia", "jenis_kelamin", "durasi_hari", "suhu"):
        v = llm.get(f) if llm.get(f) is not None else rx.get(f)
        if v is not None:
            profile[f] = v
    profile["kelompok_risiko"] = bool(llm.get("kelompok_risiko") or rx.get("kelompok_risiko")
                                      or (profile.get("usia") is not None and profile["usia"] < 15))
    gejala_teks = teks_gejala(state)
    cerita = normalisasi(gejala_teks)
    evidences = [e for e in llm.get("evidences", []) if e in sah
                 and (e not in WAJIB_FRASA or any(ada_frasa(cerita, f) for f in WAJIB_FRASA[e]))]
    # pencocokan sinonim kamus secara deterministik: menutup gejala yang terlewat oleh LLM
    for kode in cocok_sinonim(gejala_teks):
        if kode not in evidences:
            evidences.append(kode)
    # tanpa LLM: pakai frasa yang dikenali kamus, urut sesuai cerita; bila tidak ada satu pun, potongan kalimatnya
    frasa = sorted(set(frasa_sinonim(gejala_teks).values()), key=gejala_teks.lower().find)
    free = llm.get("gejala") or frasa or ekstrak_regex(state.get("user_message", ""))["gejala"]

    sudah = set((state.get("user_answers") or {}).keys())
    missing = [k for k, f in (("usia", "usia"), ("jenis_kelamin", "jenis_kelamin"), ("durasi", "durasi_hari"))
               if f not in profile and k not in sudah]
    if "suhu" not in profile and "suhu" not in sudah and any(w in teks.lower() for w in KATA_DEMAM):
        missing.append("suhu")
    missing, pilihan = missing[:3], []
    if triage.cek_aturan(gejala_teks):  # jangan menunda arahan ke IGD dengan pertanyaan apa pun
        missing = []
    elif len(evidences) < MIN_GEJALA and "gejala_lain" not in sudah:
        missing.insert(0, "gejala_lain")
        try:
            pilihan = pilihan_gejala(evidences, profile)
        except Exception as e:  # model rusak / versi data tidak cocok -> tetap bertanya, tanpa pilihan
            print(f"[intake] pilihan gejala dilewati: {e}")
    return {"profile": profile, "evidences": evidences, "free_symptoms": free,
            "missing_info": missing, "pilihan_gejala": pilihan, "trace": ["intake"]}
