"""Simulasi otomatis: mahasiswa fiktif dengan keluhan acak datang bergantian dan dilayani graf yang sama dengan
konsultasi sungguhan (dipakai tombol "Putar simulasi" di scripts/web.py).

    satu_putaran()  menyusun 8 mahasiswa acak yang bersama-sama melewati semua jalur graf
    layani()        menjalankan graf untuk satu mahasiswa; pertanyaan agen dijawab otomatis dari datanya

Pasiennya buatan generator, bukan LLM. Keputusan agennya asli: jalur di data hanya dipakai untuk memilih keluhan yang
beragam, dan tidak pernah dikirim ke graf.
"""
import random
import re
import uuid
from functools import lru_cache
from typing import Iterator

import yaml
from langgraph.types import Command

from sehatrantau.agents.intake import cocok_sinonim, frasa_sinonim
from sehatrantau.agents.medication import PERTANYAAN_KEAMANAN, ada_kondisi_khusus
from sehatrantau.alur import jalankan
from sehatrantau.llm import tanpa_llm
from sehatrantau.settings import CONFIG_DIR

PASIEN_PATH = CONFIG_DIR / "pasien_simulasi.yaml"
# Dua babak per putaran, masing-masing dengan jalur yang berbeda-beda, supaya variasinya cepat terlihat saat demo.
PUTARAN = (("mandiri", "periksa", "darurat", "luar_topik"), ("mandiri", "belum_khas", "khusus", "periksa"))


@lru_cache
def data() -> dict:
    return yaml.safe_load(PASIEN_PATH.read_text(encoding="utf-8"))


def _daftar(kata: list[str]) -> str:
    return " dan ".join(kata) if len(kata) < 3 else f"{', '.join(kata[:-1])}, dan {kata[-1]}"


def _lama(hari: float) -> str:
    if hari < 1:
        return "sejak tadi pagi"
    if hari == 1:
        return "sejak kemarin"
    return f"udah {hari // 7} minggu" if hari % 7 == 0 else f"udah {hari} hari"


def _kalimat(teks: str) -> str:
    teks = " ".join(teks.split())
    return teks[:1].upper() + teks[1:]


def _keluhan(r: random.Random, p: dict, kasus: dict, riwayat: str) -> str:
    """Cerita mahasiswa. Kadang datanya tidak lengkap, supaya Intake perlu bertanya balik."""
    if "kalimat" in kasus:
        return r.choice(kasus["kalimat"])
    lain = p["gejala"][len(kasus["utama"]):]
    disebut = p["gejala"][:len(kasus["utama"])] + r.sample(lain, r.randint(0, len(lain)))
    gejala, pemicu = _daftar(disebut), r.choice(kasus["pemicu"])
    lama = _lama(p["hari"]) if r.random() < 0.8 else ""
    cerita = r.choice((f"habis {pemicu}, jadi {gejala} {lama}.",
                       f"aku {gejala} {lama}, kayaknya karena habis {pemicu}.",
                       f"{gejala} {lama} nih, habis {pemicu}."))
    diri = f"Aku {'cewek' if p['jk'] == 'F' else 'cowok'}, {p['usia']} tahun." if r.random() < 0.6 else ""
    buka = r.choice(data()["pembuka"])
    cerita = buka + " ".join(cerita.split()) if buka else _kalimat(cerita)
    return re.sub(r" +([,.])", r"\1", " ".join(x for x in (cerita, diri, riwayat, r.choice(data()["penutup"])) if x))


def _pilih(r: random.Random, daftar: list[dict], tampil: list[str]) -> dict:
    """Kasus acak yang belum tampil; bila semuanya sudah, yang paling lama tidak muncul."""
    segar = [k for k in daftar if k["id"] not in tampil]
    return r.choice(segar) if segar else min(daftar, key=lambda k: max(i for i, t in enumerate(tampil) if t == k["id"]))


def _pasien(r: random.Random, jalur: str, nama_terpakai: set[str], tampil: list[str]) -> dict:
    d = data()
    kasus_jalur = d["kasus"]["mandiri" if jalur == "khusus" else jalur]
    khusus = r.choice(d["kondisi_khusus"]) if jalur == "khusus" else {}
    lama = jalur == "periksa" and r.random() < 0.35  # keluhan ringan yang dibiarkan berhari-hari
    if lama:
        kasus_jalur = d["kasus"]["mandiri"]
    kasus = _pilih(r, kasus_jalur, tampil)

    jk, semester = r.choice("MF"), r.randint(1, 8)
    nama = r.choice([n for n in d["nama"][jk] if n not in nama_terpakai] or d["nama"][jk])
    nama_terpakai.add(nama)
    p = {"kasus": kasus["id"], "jalur": jalur, "nama": nama, "jk": jk, "usia": 18 + (semester - 1) // 2 + r.randint(0, 1),
         "prodi": r.choice(d["prodi"]), "semester": semester,
         "gejala": [r.choice(g.split("|")) for g in kasus.get("utama", []) + kasus.get("gejala", [])],
         "hari": r.choice(d["hari_lama"] if lama else kasus.get("hari", [1])),
         "suhu": r.choice(kasus.get("suhu", [None])), "keamanan": khusus.get("keamanan", {})}
    p["keluhan"] = _keluhan(r, p, kasus, khusus.get("riwayat", ""))
    return p


def satu_putaran(tampil: list[str] = (), r: random.Random | None = None) -> list[dict]:
    """8 mahasiswa acak. `tampil` = id kasus yang sudah muncul, dari yang terlama, supaya tidak cepat berulang."""
    r, nama, tampil, hasil = r or random.Random(), set(), list(tampil), []
    for babak in PUTARAN:
        for jalur in r.sample(babak, len(babak)):
            p = _pasien(r, jalur, nama, tampil)
            tampil.append(p["kasus"])
            hasil.append(p)
    return hasil


def jawab(p: dict, kunci: list[str], pilihan: dict) -> dict[str, str]:
    """Jawaban mahasiswa atas pertanyaan agen, jujur sesuai datanya."""
    disebut = set(cocok_sinonim(p["keluhan"]))
    sisa = {k: g for g in p.get("gejala", []) for k in frasa_sinonim(g) if k not in disebut}
    cocok = [g for g in pilihan.get("gejala_lain") or [] if set(cocok_sinonim(g)) & set(sisa)]
    isi = {"gejala_lain": ", ".join((cocok or list(dict.fromkeys(sisa.values())))[:3]) or "tidak ada",
           "usia": f"{p['usia']} tahun", "jenis_kelamin": "perempuan" if p["jk"] == "F" else "laki-laki",
           "durasi": _lama(p["hari"]).removeprefix("udah "),
           "suhu": f"{p['suhu']} derajat".replace(".", ",") if p.get("suhu") else "tidak tahu"}
    return {k: p.get("keamanan", {}).get(k, "tidak") if k in PERTANYAAN_KEAMANAN else isi.get(k, "tidak tahu") for k in kunci}


def jalur(hasil: dict) -> str:
    """Jalur yang benar-benar ditempuh, dibaca dari state akhir graf."""
    if hasil.get("di_luar_topik"):
        return "luar_topik"
    if hasil.get("is_emergency"):
        return "darurat"
    if hasil.get("profile", {}).get("kelompok_risiko") or ada_kondisi_khusus(hasil.get("safety_answers")):
        return "khusus"
    if not hasil.get("allow_selfcare"):
        return "periksa"
    return "belum_khas" if hasil.get("out_of_scope") else "mandiri"


def layani(app, p: dict, pakai_llm: bool = False) -> Iterator[dict]:
    """Event alur.jalankan() dari awal sampai akhir, ditambah {"type": "jawab"} tiap kali mahasiswa menjawab.

    Tanpa LLM (bawaan), agen memakai aturan, kamus gejala, model ML, dan pencarian pedoman yang asli. Dengan LLM,
    satu pasien memakai sekitar 6 permintaan kuota."""
    thread = f"simulasi-{uuid.uuid4().hex[:8]}"
    cfg, masukan = {"configurable": {"thread_id": thread, "simulasi": True}}, {"user_message": p["keluhan"]}
    try:
        with tanpa_llm(not pakai_llm):
            while True:
                for ev in jalankan(app, masukan, cfg):
                    if ev["type"] != "akhir":
                        yield ev
                if not (berhenti := ev["hasil"].get("__interrupt__")):
                    yield ev
                    return
                v = berhenti[0].value
                jawaban = jawab(p, v["kunci"], v.get("pilihan", {}))
                yield {"type": "jawab", "teks": ", ".join(dict.fromkeys(jawaban.values())),
                       "tanya": [[q, jawaban[k]] for k, q in zip(v["kunci"], v["pertanyaan"])]}
                masukan = Command(resume=jawaban)
    finally:
        app.checkpointer.delete_thread(thread)  # simulasi bisa berjalan lama, jangan menumpuk di memori
