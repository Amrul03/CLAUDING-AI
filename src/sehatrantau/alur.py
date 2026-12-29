"""Terjemahkan jalannya graf LangGraph menjadi event untuk visualisasi real time (dipakai scripts/web.py).

Event berasal dari app.stream(stream_mode=["tasks", "custom"]), jadi yang tampil adalah proses sebenarnya:
    {"type": "mulai",   "node", "dari", "alasan"}            node mulai bekerja, beserta alasan percabangannya
    {"type": "llm",     "node", "status", "model", "detik"}  aktivitas router LLM di dalam node itu
    {"type": "tunggu",  "node", "ringkas", "tanya"}          graf berhenti di interrupt(), menunggu pengguna
    {"type": "selesai", "node", "ms", "ringkas", "nada", "catatan"}  hasil singkat + isi state yang ditulis node
    {"type": "akhir",   "hasil"}                             state akhir (untuk server, tidak dikirim mentah ke browser)
"""
import time
from typing import Iterator

from sehatrantau.agents.health_info import alasan_kunci_obat
from sehatrantau.agents.intake import teks_gejala
from sehatrantau.agents.triage import cek_aturan

LABEL_INFO = {"gejala_lain": "gejala lain", "usia": "usia", "jenis_kelamin": "jenis kelamin", "durasi": "lama keluhan", "suhu": "suhu"}


def _daftar(nilai, maks: int = 6) -> str:
    nilai = [str(n).strip() for n in nilai if str(n).strip()]
    return ", ".join(nilai[:maks]) + (f", +{len(nilai) - maks} lagi" if len(nilai) > maks else "")


def alasan_pindah(dari: str | None, ke: str, s: dict) -> str:
    """Kenapa graf berpindah dari satu node ke node lain, dibaca dari state yang sama dengan graph.py."""
    if (dari, ke) == ("guard", "intake"):
        return "Pesannya tentang kesehatan"
    if (dari, ke) == ("intake", "ask_user"):
        return f"Data belum lengkap: {_daftar(LABEL_INFO.get(k, k) for k in s.get('missing_info', []))}"
    if (dari, ke) == ("ask_user", "intake"):
        return "Jawaban pengguna dibaca bersama keluhan awal"
    if (dari, ke) == ("intake", "triage"):
        if cek_aturan(teks_gejala(s)):
            return "Ada tanda bahaya, pertanyaan lain dilewati"
        return "Data sudah cukup" if not s.get("missing_info") else "Batas bertanya tercapai, lanjut dengan data yang ada"
    if (dari, ke) == ("triage", "emergency_response"):
        return "Ada tanda bahaya, model dan obat dilewati"
    if (dari, ke) == ("triage", "classifier"):
        return "Tidak ada tanda bahaya"
    if (dari, ke) == ("classifier", "health_info"):
        return "Hasil model dipakai untuk mencari pedoman"
    if (dari, ke) == ("health_info", "medication"):
        return "Aman untuk info obat bebas"
    if (dari, ke) == ("health_info", "reviewer"):
        return f"Info obat dikunci: {_daftar(alasan_kunci_obat(s))}"
    if (dari, ke) == ("medication", "reviewer"):
        return "Semua teks diperiksa sebelum dikirim"
    if (dari, ke) == ("reviewer", "health_info"):
        return f"Perlu revisi: {s.get('review_feedback', '')}"
    if (dari, ke) == ("reviewer", "report_writer"):
        return "Lolos pemeriksaan" if s.get("review_passed") else "Batas revisi tercapai, kirim versi aman"
    return ""


def ringkas(node: str, r: dict) -> tuple[str, str, list[dict]]:
    """(hasil singkat, nada baik|awas|bahaya, catatan state yang ditulis) dari keluaran satu node."""
    nada, catatan = "baik", []

    def tulis(kunci, label, nilai):
        catatan.append({"kunci": kunci, "label": label, "nilai": nilai or "tidak ada"})

    if node == "guard":
        teks, nada = ("Di luar topik kesehatan", "awas") if r.get("di_luar_topik") else ("Tentang kesehatan, silakan", "baik")
    elif node == "intake":
        p = r.get("profile", {})
        profil = [f"{p['usia']} tahun"] if "usia" in p else []
        if "jenis_kelamin" in p:
            profil.append("perempuan" if p["jenis_kelamin"] == "F" else "laki-laki")
        if "durasi_hari" in p:
            profil.append(f"{p['durasi_hari']:.2g} hari")
        if "suhu" in p:
            profil.append(f"{p['suhu']} °C")
        if p.get("kelompok_risiko"):
            profil.append("kelompok risiko")
        tulis("profil", "Profil", _daftar(profil) or "belum lengkap")
        tulis("gejala", "Gejala", _daftar(" ".join(str(g).split()) for g in r.get("free_symptoms", [])))
        teks = f"{len(r.get('evidences', []))} gejala cocok dengan kamus"
    elif node == "ask_user":
        teks = "Jawaban diterima"
    elif node == "triage":
        bahaya = r.get("red_flags", [])
        teks, nada = (_daftar(bahaya), "bahaya") if bahaya else ("Tidak ada tanda bahaya", "baik")
        tulis("bahaya", "Tanda bahaya", _daftar(bahaya))
    elif node == "classifier":
        if r.get("out_of_scope") or not r.get("top3"):  # sama seperti laporan: tebakan lemah tidak ditampilkan
            teks, nada = "Belum khas, tebakan disembunyikan", "awas"
            tulis("kondisi", "Kemungkinan", "belum khas ke satu kondisi")
        else:
            t = r["top3"]
            teks = f"{t[0]['penyakit']} {t[0]['p']:.0%}"
            tulis("kondisi", "Kemungkinan", _daftar(f"{x['penyakit']} {x['p']:.0%}" for x in t))
    elif node == "health_info":
        hal = sorted({c["hal"] for c in r.get("citations", [])})
        if r.get("info_gagal"):
            teks, nada = "Penjelasan gagal dibuat", "awas"
        else:
            teks = f"Merujuk {len(hal)} halaman"
        tulis("pedoman", "Pedoman", f"halaman {_daftar(hal)}" if hal else "")
        tulis("izin", "Izin info obat", "boleh" if r.get("allow_selfcare") else "dikunci")
    elif node == "medication":
        zat = list(dict.fromkeys(c["zat_aktif"] for c in r.get("otc_citations", [])))
        teks, nada = (_daftar(zat), "baik") if zat else ("Tidak menyebut obat", "awas")
        tulis("obat", "Obat bebas", _daftar(zat))
    elif node == "reviewer":
        lolos = r.get("review_passed")
        teks, nada = ("Lolos", "baik") if lolos else ("Perlu revisi", "awas")
        tulis("periksa", "Pemeriksaan", "lolos" if lolos else r.get("review_feedback", ""))
    elif node == "emergency_response":
        teks, nada = "Arahkan ke 119 atau IGD", "bahaya"
    else:
        teks = "Laporan selesai"
    return teks, nada, catatan


def jalankan(app, masukan, cfg) -> Iterator[dict]:
    dari, aktif, t0 = None, None, 0.0
    for mode, d in app.stream(masukan, cfg, stream_mode=["tasks", "custom"]):
        if mode == "custom":
            if d.get("jenis") == "llm":
                yield {"type": "llm", "node": aktif, **{k: v for k, v in d.items() if k != "jenis"}}
        elif "triggers" in d:
            aktif, t0 = d["name"], time.perf_counter()
            yield {"type": "mulai", "node": aktif, "dari": dari, "alasan": alasan_pindah(dari, aktif, d["input"])}
        elif d.get("interrupts"):
            tanya = [q for i in d["interrupts"] for q in i["value"]["pertanyaan"]]
            yield {"type": "tunggu", "node": d["name"], "ringkas": f"Menunggu {len(tanya)} jawaban", "tanya": tanya}
        elif not d.get("error"):  # galat dilempar sendiri oleh app.stream
            teks, nada, catatan = ringkas(d["name"], d["result"])
            yield {"type": "selesai", "node": d["name"], "ms": round((time.perf_counter() - t0) * 1000),
                   "ringkas": teks, "nada": nada, "catatan": catatan}
            dari = d["name"]
    s = app.get_state(cfg)
    yield {"type": "akhir", "hasil": {**s.values, **({"__interrupt__": s.interrupts} if s.interrupts else {})}}
