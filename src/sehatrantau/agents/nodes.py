"""Node fungsi pendukung: ask_user, emergency_response, report_writer (Guide §5.2, §8.3, §10)."""
import re

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from sehatrantau.agents.health_info import alasan_kunci_obat
from sehatrantau.agents.intake import PERTANYAAN
from sehatrantau.agents.medication import ada_kondisi_khusus, whitelist
from sehatrantau.agents.reviewer import SITASI
from sehatrantau.agents.triage import load_red_flags
from sehatrantau.settings import DISCLAIMER, OUTPUTS_DIR

SEVERITY_LABEL = {1: "sangat berat", 2: "berat", 3: "sedang", 4: "ringan", 5: "ringan"}


def versi_aman(teks: str) -> str:
    """Dipakai bila Safety Reviewer tetap gagal setelah MAX_REVISION: buang baris berisi angka dosis,
    diagnosis pasti, atau obat keras (Guide §5.3: kirim versi aman)."""
    from sehatrantau.agents.reviewer import DOSIS, OBAT_KERAS, PASTI
    baris = [b for b in teks.splitlines() if not (DOSIS.search(b) or PASTI.search(b) or OBAT_KERAS.search(b))]
    return ("\n".join(baris).strip()
            + "\n\n_Sebagian informasi disembunyikan karena belum lolos pemeriksaan keselamatan. "
              "Untuk takaran atau cara pakai, ikuti anjuran tenaga kesehatan._")


def ask_user(state):
    kunci = state["missing_info"]
    jawaban = interrupt({"pertanyaan": [PERTANYAAN.get(k, k) for k in kunci], "kunci": kunci,  # graf berhenti di sini
                         "pilihan": {"gejala_lain": state.get("pilihan_gejala", [])} if "gejala_lain" in kunci else {}})
    return {"user_answers": {**(state.get("user_answers") or {}), **jawaban},
            "followup_count": state.get("followup_count", 0) + 1,
            "trace": ["ask_user"]}


def emergency_response(state):
    cfg = load_red_flags()
    tambahan = [rf["kontak_tambahan"] for rf in cfg["tanda_bahaya"]
                if rf["nama"] in state.get("red_flags", []) and rf.get("kontak_tambahan")]
    teks = (f"## ⚠ Tanda bahaya terdeteksi: {', '.join(state.get('red_flags', []))}\n\n"
            f"**{cfg['respons_darurat'].strip()}**\n\n"
            + "".join(f"{t}\n\n" for t in tambahan)
            + "Sistem tidak memberi prediksi penyakit maupun informasi obat untuk kondisi ini.\n\n"
            + f"> {DISCLAIMER}\n\n<sub>Jejak agen: {' → '.join(state.get('trace', []) + ['emergency_response'])}</sub>\n")
    return {"final_report": teks, "trace": ["emergency_response"]}


def _keyakinan(p: float) -> str:
    return f"{'tinggi' if p >= 0.6 else 'sedang' if p >= 0.35 else 'rendah'} ({p:.0%})"


SUBJUDUL = re.compile(r"^[ \t]*(?:#+[ \t]*|\*\*)?(Gambaran singkat|Yang bisa kamu lakukan sekarang|Kapan harus ke dokter)"
                      r"[ \t]*:?(?:\*\*)?:?[ \t]*\n?", re.I | re.M)


def rapikan_subjudul(info: str) -> str:
    """LLM kadang menulis subjudul sebagai "**Judul** teks..."; jadikan judul markdown di baris sendiri."""
    return SUBJUDUL.sub(lambda m: f"\n### {m.group(1).capitalize()}\n\n", info).strip()


TANPA_TEBAKAN = {
    "keyakinan_rendah": "belum mengarah ke satu kondisi, karena gejalanya masih umum",
    "kata_kunci": "di luar cakupan model, penjelasan di bawah diambil dari pedoman Kemenkes",
    "tanpa_gejala_cocok": "belum bisa diperkirakan, karena gejalanya belum cocok dengan daftar gejala model",
    "model_belum_ada": "belum bisa diperkirakan, karena model klasifikasi belum tersedia",
}


def ringkasan(state) -> list[str]:
    """Kotak "Intinya": tindakan, kemungkinan, dan obat. Disusun dari state, bukan ditulis LLM."""
    khusus = ada_kondisi_khusus(state.get("safety_answers"))  # baru diketahui saat ditanya soal keamanan obat
    if state.get("allow_selfcare") and khusus:
        tindakan = ("**Tanyakan dulu ke apoteker atau dokter sebelum minum obat.** Alasannya: ada kondisi khusus yang kamu "
                    "sebutkan, atau jawabannya belum pasti. Periksa ke dokter kalau belum membaik dalam 48 jam atau memburuk.")
    elif state.get("allow_selfcare"):
        tindakan = ("**Istirahat dan pantau di rumah dulu.** Periksa ke dokter kalau belum membaik dalam 48 jam, "
                    "atau lebih cepat kalau memburuk.")
    else:
        tindakan = "**Periksa ke dokter, Puskesmas, atau klinik kampus dalam 24 jam.**"
        if alasan := alasan_kunci_obat(state):
            tindakan += f" Alasannya: {', '.join(alasan)}."

    if state.get("out_of_scope") or not state.get("top3"):
        mungkin = TANPA_TEBAKAN.get(state.get("oos_alasan", ""), TANPA_TEBAKAN["kata_kunci"])
    else:
        t = state["top3"][0]
        mungkin = f"{t['penyakit']}, keyakinan {_keyakinan(t['p'])}, tingkat {SEVERITY_LABEL.get(t['severity'], '?')}"

    if not state.get("allow_selfcare"):
        obat = "tidak ditampilkan, tanyakan ke dokter atau apoteker"
    elif khusus:
        obat = "tidak ditampilkan karena ada kondisi khusus"
    elif not state.get("review_passed"):
        obat = "tidak ditampilkan karena belum lolos pemeriksaan keselamatan, tanyakan ke apoteker"
    else:
        zat = [z for z in whitelist()["zat_aktif"] if z in state.get("otc_info", "")]
        obat = f"{', '.join(zat)} (baca peringatannya di bawah)" if zat else "tidak ada yang disarankan, lihat keterangan di bawah"
    return ["## Intinya", tindakan, "", f"- **Kemungkinan:** {mungkin}", f"- **Obat bebas:** {obat}"]


def report_writer(state, config: RunnableConfig):
    prof = state.get("profile", {})
    bagian = ["# Hasil Indikasi Awal", "", *ringkasan(state), "", f"> {DISCLAIMER}"]

    if state.get("top3") and not state.get("out_of_scope"):
        bagian += ["", "## Kemungkinan kondisi (bukan diagnosis)",
                   "| Kemungkinan | Keyakinan model | Tingkat keparahan |", "| --- | --- | --- |"]
        bagian += [f"| {t['penyakit']} | {_keyakinan(t['p'])} | {SEVERITY_LABEL.get(t['severity'], '?')} |"
                   for t in state["top3"]]

    info = state.get("health_info", "").strip()
    # info_gagal: isinya pesan tetap dari sistem, bukan tulisan LLM, jadi tidak perlu disaring versi_aman
    bersumber = SITASI.search(info) or state.get("info_gagal")  # tanpa sitasi, jangan mengaku berasal dari pedoman
    bagian += ["", "## Penjelasan dari pedoman" if bersumber else "## Saran umum (tanpa rujukan pedoman)", "",
               rapikan_subjudul(info if state.get("review_passed") or state.get("info_gagal") else versi_aman(info))]

    if state.get("allow_selfcare") and state.get("review_passed") and state.get("otc_info"):
        bagian += ["", "## Informasi obat bebas (sesuai gejala)", state["otc_info"]]

    dipakai = [f"- **Keluhan:** {' '.join(state.get('user_message', '').split())}"]
    if "usia" in prof:
        dipakai.append(f"- **Usia:** {prof['usia']} tahun")
    if "durasi_hari" in prof:
        dipakai.append(f"- **Lama keluhan:** {prof['durasi_hari']:.2g} hari")
    if "suhu" in prof:
        dipakai.append(f"- **Suhu:** {prof['suhu']} °C")
    if state.get("evidences") and state.get("free_symptoms"):
        dipakai.append(f"- **Gejala yang dikenali:** {', '.join(' '.join(str(g).split()) for g in state['free_symptoms'])}")
    bagian += ["", "## Data yang dipakai", *dipakai]

    bagian += ["", "## Tempat periksa", "- **Klinik kampus:** Yakes Telkom Medika",
               "- **Puskesmas terdekat:** Puskesmas Gayungsari", "- **Darurat:** 119", "",
               f"<sub>Jejak agen: {' → '.join(state.get('trace', []) + ['report_writer'])}</sub>"]
    teks = "\n".join(bagian) + "\n"

    cfg = (config or {}).get("configurable", {})
    thread_id = cfg.get("thread_id")
    if thread_id and not cfg.get("simulasi"):  # pasien simulasi tidak disimpan bersama konsultasi sungguhan
        d = OUTPUTS_DIR / "sesi"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{thread_id}.md").write_text(teks, encoding="utf-8")
    return {"final_report": teks, "trace": ["report_writer"]}
