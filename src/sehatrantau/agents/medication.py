"""5. OTC Medication Agent: gejala -> zat aktif di whitelist (Guide §6.2).

- Hanya zat aktif di config/otc_whitelist.csv (obat bebas / bebas terbatas).
- Dicocokkan ke GEJALA, bukan penyakit.
- Teks disusun dari template: LLM tidak pernah menulis angka dosis.
- 4 pertanyaan keamanan (3 untuk laki-laki) diajukan lewat interrupt(); hanya "tidak" yang jelas dianggap aman,
  jawaban lain ("ya, ...", "tidak tahu", kosong) -> rujuk ke apoteker.
"""
import re
from functools import lru_cache

import pandas as pd
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from sehatrantau.settings import OTC_WHITELIST_PATH, RINGKASAN_ULASAN_PATH, label_sumber
from sehatrantau.teks import ada_frasa, normalisasi

PERTANYAAN_KEAMANAN = {
    "alergi_obat": "Apakah kamu punya alergi obat? (ya/tidak)",
    "hamil_menyusui": "Apakah kamu sedang hamil atau menyusui? (ya/tidak)",
    "penyakit_hati_ginjal_lambung": "Apakah kamu punya penyakit hati, ginjal, atau lambung? (ya/tidak)",
    "obat_lain": "Apakah kamu sedang minum obat lain? (ya/tidak)",
}
SINONIM = {
    "demam": ["demam", "meriang", "badan panas", "panas dingin", "panas tinggi", "menggigil", "fever"],
    # sengaja tidak memuat "sakit"/"nyeri" saja: nyeri perut atau nyeri ulu hati bukan sasaran parasetamol
    "nyeri": ["sakit kepala", "kepala sakit", "nyeri kepala", "kepala nyut", "pusing", "pegal", "linu", "ngilu", "sakit gigi",
              "nyeri gigi", "nyeri otot", "nyeri sendi", "nyeri haid", "sakit tenggorokan", "tenggorokan sakit",
              "nyeri tenggorokan"],
    "bersin": ["bersin", "pilek", "hidung meler"],
    "hidung gatal": ["hidung gatal", "gatal hidung", "alergi debu", "alergi dingin"],
    "nyeri ulu hati": ["ulu hati", "maag", "perih lambung", "kembung", "begah", "asam lambung"],
    "diare ringan": ["diare", "mencret", "bab cair"],
    "cegah dehidrasi": ["diare", "mencret", "muntah"],
}
BELUM_DIISI = re.compile(r"^\((salin|isi) dari pedoman\)$")
# Hanya penolakan utuh yang dianggap aman; "tidak, tapi punya maag" dan "tidak tahu" tidak cocok.
JAWAB_TIDAK = re.compile(
    r"(tidak|bukan|belum|no|n|t|g|0|false|-)"
    r"( (ada|punya|pernah|sedang|lagi|sama sekali|alergi|alergi obat|hamil|menyusui|minum obat|minum obat lain|kok|kak))*"
    r"[\s.!]*")


@lru_cache
def whitelist() -> pd.DataFrame:
    return pd.read_csv(OTC_WHITELIST_PATH).fillna("")


def _berisiko(v) -> bool:
    """True kecuali jawabannya jelas "tidak": ragu-ragu diperlakukan sama dengan "ya"."""
    return JAWAB_TIDAK.fullmatch(normalisasi(v).strip()) is None


def _isi(nilai, pengganti: str = "") -> str:
    """Nilai whitelist, atau pengganti bila masih kosong/placeholder, supaya "(isi dari pedoman)" tidak tampil."""
    nilai = str(nilai).strip()
    return pengganti if not nilai or BELUM_DIISI.match(nilai) else nilai


def cocokkan_gejala(free_symptoms: list[str], user_message: str) -> dict[str, list[str]]:
    """Return {zat_aktif: [gejala_target yang cocok]} secara deterministik."""
    teks = normalisasi("\n".join([*free_symptoms, user_message]))
    hasil = {}
    for _, w in whitelist().iterrows():
        cocok = [g for g in str(w["gejala_target"]).split(";") if g
                 and any(ada_frasa(teks, s) for s in SINONIM.get(g.strip(), [g.strip()]))]
        if cocok:
            hasil[w["zat_aktif"]] = cocok
    return hasil


def ada_kondisi_khusus(jawab: dict | None) -> bool:
    """True bila salah satu pertanyaan keamanan dijawab "ya" atau tidak pasti; False bila belum ditanya."""
    return bool(jawab) and any(_berisiko(jawab.get(k)) for k in PERTANYAAN_KEAMANAN)


class PemetaanLLM(BaseModel):
    gejala_target: list[str] = Field(default_factory=list, description="gejala_target dari DAFTAR yang dialami pengguna")


def _ringkasan_ulasan(zat: str) -> str:
    if not RINGKASAN_ULASAN_PATH.exists():
        return ""
    df = pd.read_csv(RINGKASAN_ULASAN_PATH)
    d = df[df["zat_aktif"] == zat]
    if d.empty:
        return ""
    n = int(d["n_ulasan"].sum())
    r = (d["rating_rata2"] * d["n_ulasan"]).sum() / n
    return f"Ringkasan ulasan pengguna (UCI Drugs.com): rating rata-rata {r:.1f}/10 dari {n} ulasan — bukan ukuran khasiat."


def run(state):
    jawab = state.get("safety_answers")
    if not jawab:
        laki = state.get("profile", {}).get("jenis_kelamin") == "M"  # tidak perlu ditanya hamil atau menyusui
        kunci = [k for k in PERTANYAAN_KEAMANAN if not (laki and k == "hamil_menyusui")]
        dijawab = interrupt({"pertanyaan": [PERTANYAAN_KEAMANAN[k] for k in kunci], "kunci": kunci}) or {}
        # yang ditanya tetapi tidak dijawab tetap dicatat kosong, supaya dianggap berisiko
        jawab = {k: dijawab.get(k, "") if k in kunci else "tidak" for k in PERTANYAAN_KEAMANAN}
    if ada_kondisi_khusus(jawab):
        return {"safety_answers": jawab, "otc_citations": [],
                "otc_info": "Karena ada kondisi khusus (alergi/hamil/menyusui/penyakit penyerta/obat lain) atau jawabannya "
                            "belum pasti, "
                            "informasi obat tidak ditampilkan. Silakan konsultasikan ke apoteker atau dokter.",
                "trace": ["medication"]}

    cocok = cocokkan_gejala(state.get("free_symptoms", []), state.get("user_message", ""))
    try:  # LLM hanya memetakan parafrase ke gejala_target yang sudah ada di whitelist
        from sehatrantau.llm import get_llm
        targets = sorted({g for gs in whitelist()["gejala_target"] for g in str(gs).split(";") if g})
        m = get_llm().with_structured_output(PemetaanLLM).invoke(
            f"DAFTAR: {targets}\nKELUHAN: {state.get('user_message', '')}\nGEJALA: {state.get('free_symptoms', [])}\n"
            "Pilih gejala_target dari DAFTAR yang benar-benar dialami pengguna. Abaikan yang disebut TIDAK dialami. "
            "'nyeri' hanya untuk nyeri kepala, otot, sendi, gigi, haid, atau tenggorokan; bukan nyeri perut atau ulu hati.")
        for _, w in whitelist().iterrows():
            extra = [g for g in str(w["gejala_target"]).split(";") if g in m.gejala_target]
            if extra:
                cocok[w["zat_aktif"]] = sorted(set(cocok.get(w["zat_aktif"], []) + extra))
    except Exception as e:
        print(f"[medication] pemetaan LLM dilewati: {e}")

    if not cocok:
        return {"safety_answers": jawab, "otc_citations": [], "trace": ["medication"],
                "otc_info": "Tidak ada obat bebas di daftar kami yang sesuai dengan gejalamu. Tanyakan apoteker bila perlu."}

    sitasi, baris, ulasan = [], [], []
    for zat, gejala in cocok.items():
        w = whitelist()[whitelist()["zat_aktif"] == zat].iloc[0]
        catatan = _isi(w["peringatan_utama"], "Baca peringatan pada kemasan.")
        halaman = _isi(w["halaman_pedoman"])
        try:
            from sehatrantau.llm import get_retriever
            docs = get_retriever("obat", k=1).invoke(f"{zat} {w['nama_en']} peringatan aturan pakai")
        except Exception as e:
            print(f"[medication] retriever obat gagal: {e}")
            docs = []
        for d in docs:
            hal = d.metadata.get("page", 0) + 1
            sumber = label_sumber(d.metadata.get("source", "?"))
            sitasi.append({"zat_aktif": zat, "sumber": sumber, "hal": hal, "kutipan": d.page_content[:600]})
            if not halaman:  # halaman yang sudah diperiksa manual lebih tepat daripada hasil pencarian
                catatan += f" [{sumber} hal.{hal}]"
        if halaman:
            catatan += f" [Pedoman Obat Bebas hal.{halaman}]"
        golongan = _isi(w["golongan"], "Cek logo golongan pada kemasan")
        baris.append(f"| {zat} | {', '.join(gejala)} | {golongan} | {catatan} |")
        if u := _ringkasan_ulasan(zat):
            ulasan.append(f"- {zat}: {u}")

    teks = ("Ikuti aturan pakai pada kemasan.\n\n"
            "| Zat aktif | Untuk gejala | Golongan | Peringatan |\n| --- | --- | --- | --- |\n" + "\n".join(baris)
            + ("\n\n" + "\n".join(ulasan) if ulasan else "")
            + "\n\nTanyakan apoteker bila ragu, sedang minum obat lain, atau punya penyakit lain. "
              "Bila tidak membaik dalam beberapa hari (lihat batas pada kemasan/pedoman), periksa ke dokter.")
    return {"safety_answers": jawab, "otc_info": teks, "otc_citations": sitasi, "trace": ["medication"]}
