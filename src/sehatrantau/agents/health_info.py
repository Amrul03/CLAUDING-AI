"""4. Health Info Agent — layanan AI wajib (RAG atas PPK FKTP Kemenkes) (Guide §8.5)."""
from sehatrantau.settings import SELFCARE_MAX_DAYS, SELFCARE_MAX_TEMP, SERIOUS_PROB, label_sumber

PROMPT = """Kamu asisten informasi kesehatan untuk mahasiswa. Jawab HANYA dari KONTEKS.
Kalau konteks menyebut gejala yang dikeluhkan, walau hanya sebagai bagian dari kondisi lain, sampaikan isinya dan sitasi.
Tulis "tidak ditemukan di pedoman" hanya kalau TIDAK ADA potongan konteks yang menyebut gejala itu.
Jangan menulis diagnosis pasti; gunakan "kemungkinan".
Setiap kalimat atau poin yang isinya dari konteks WAJIB diakhiri label sumbernya, disalin persis, mis. [PPK FKTP 2022 hal.87].
Sebelum menempelkan sitasi, pastikan potongan itu benar-benar memuat isi kalimatnya. Saran umum yang tidak tertulis di
konteks (mis. istirahat, relaksasi, minum air) boleh paling banyak dua poin dan ditulis TANPA sitasi.
Jangan menyebut nama obat, dosis, atau angka takaran/volume apa pun (mg, ml, tablet, sendok, gelas);
cukup tulis "ikuti anjuran tenaga kesehatan atau aturan pada kemasan".
Gunakan bahasa yang hangat dan tidak menghakimi: sebut fakta durasi keluhan, beri satu langkah
konkret berikutnya, dan hindari kalimat menakut-nakuti. Sebutkan kapan harus ke dokter.

BENTUK JAWABAN (supaya cepat dibaca orang yang sedang sakit):
- Langsung mulai dari subjudul pertama, tanpa salam pembuka dan tanpa kalimat penutup.
- Tepat tiga subjudul: "### Gambaran singkat", "### Yang bisa kamu lakukan sekarang", "### Kapan harus ke dokter".
- Gambaran singkat: paling banyak 2 kalimat pendek.
- Dua bagian lainnya: daftar berpoin "- ", masing-masing 2 sampai 4 poin, satu kalimat pendek per poin.
- Tebalkan (**...**) hanya satu frasa terpenting di tiap poin, yaitu tindakan atau tanda yang harus diperhatikan.
- Contoh bentuk poin: "- Periksa kalau **sesak napas** muncul saat istirahat [PPK FKTP 2022 hal.87]."
- Pakai kata sehari-hari; jelaskan istilah medis dalam kurung.
- Jangan menyebut kata "konteks" atau membahas keterbatasan dokumen lebih dari satu kali.

KEMUNGKINAN KONDISI: {kandidat}
KELUHAN: {keluhan}
DURASI: {durasi}
CATATAN REVIEWER (jika ada): {feedback}

KONTEKS:
{konteks}"""


# Pengganti tulisan LLM selama simulasi tanpa LLM. Sengaja hanya menunjuk halaman, tidak mengutip isinya: potongan PDF
# mentah mudah terbaca keliru (keluhan gatal pernah mendapat kalimat tentang kejang demam pada bayi).
TANPA_RINGKASAN = """### Gambaran singkat

Halaman pedoman yang paling mirip dengan keluhanmu: {halaman}. Isinya tidak diringkas, karena LLM dimatikan selama simulasi.

### Yang bisa kamu lakukan sekarang

- **Istirahat cukup** dan perbanyak minum air putih.
- **Catat perkembangan keluhan**, supaya mudah diceritakan saat periksa.

### Kapan harus ke dokter

- {kapan}
- Segera ke IGD atau hubungi 119 kalau muncul **sesak berat, nyeri dada, atau pingsan**."""


def alasan_kunci_obat(state) -> list[str]:
    """Guide §5.3. Info obat hanya boleh bila daftar ini kosong: tidak ada severity <= 2 (p >= SERIOUS_PROB),
    gejala < 3 hari, bukan kelompok berisiko, suhu di bawah SELFCARE_MAX_TEMP, dan model ML benar-benar berjalan
    (tanpa model, keparahan tidak diketahui)."""
    p = state.get("profile", {})
    alasan = []
    if state.get("oos_alasan") == "model_belum_ada":
        alasan.append("model belum tersedia")
    if state.get("max_severity", 5) < 3:
        alasan.append("ada kemungkinan kondisi berat")
    if "durasi_hari" not in p:
        alasan.append("lama keluhan belum diketahui")
    elif p["durasi_hari"] >= SELFCARE_MAX_DAYS:
        alasan.append(f"keluhan sudah {SELFCARE_MAX_DAYS:g} hari atau lebih")
    if "usia" not in p:
        alasan.append("usia belum diketahui")
    elif p["usia"] < 15:
        alasan.append("usia di bawah 15 tahun")
    if p.get("kelompok_risiko"):
        alasan.append("termasuk kelompok risiko")
    if p.get("suhu", 0) >= SELFCARE_MAX_TEMP:
        alasan.append(f"suhu {SELFCARE_MAX_TEMP:g} °C atau lebih")
    return alasan


def boleh_swamedikasi(state) -> bool:
    return not alasan_kunci_obat(state)


def kandidat_penjelasan(state) -> list[str]:
    """Kemungkinan teratas, ditambah yang lain bila peluangnya cukup berarti. Tanpa batas ini, kemungkinan 3% ikut
    mengarahkan pencarian pedoman (keluhan pilek mendapat saran hepatitis)."""
    if state.get("out_of_scope"):
        return []
    return [t["penyakit"] for i, t in enumerate(state.get("top3", [])) if i == 0 or t["p"] >= SERIOUS_PROB]


def dahulukan_yang_memuat(docs: list, istilah: list[str], k: int = 4) -> list:
    """Embedding bisa tertukar kata yang mirip ("pusing" -> "puting susu"), jadi potongan yang benar-benar memuat
    istilahnya didahulukan. Urutan kemiripan di dalam tiap kelompok tetap."""
    kata = [" ".join(str(i).lower().split()) for i in istilah if str(i).strip()]
    return sorted(docs, key=lambda d: not any(w in " ".join(d.page_content.lower().split()) for w in kata))[:k]


def _sitasi(docs: list) -> list[dict]:
    return [{"sumber": label_sumber(d.metadata.get("source", "?")), "hal": d.metadata.get("page", 0) + 1} for d in docs]


def run(state):
    from sehatrantau.llm import TANPA_LLM, get_llm, get_retriever

    kandidat = kandidat_penjelasan(state)
    query = "; ".join(kandidat + state.get("free_symptoms", [])) or state.get("user_message", "")
    try:
        docs = dahulukan_yang_memuat(get_retriever("ppk", k=12).invoke(query), kandidat + state.get("free_symptoms", []))
    except Exception as e:
        print(f"[health_info] retriever gagal: {e}")
        docs = []
    if not docs:  # vector store kosong: jangan minta LLM mengarang tanpa konteks
        return {"health_info": "_Dokumen pedoman Kemenkes (PPK FKTP) belum dimuat ke sistem, jadi penjelasan "
                               "berbasis pedoman belum bisa ditampilkan._",
                "allow_selfcare": boleh_swamedikasi(state), "info_gagal": True, "citations": [], "trace": ["health_info"]}
    konteks = "\n\n".join(
        f"[{label_sumber(d.metadata.get('source', '?'))} hal.{d.metadata.get('page', 0) + 1}] {d.page_content}"
        for d in docs) or "(kosong)"
    boleh, gagal = boleh_swamedikasi(state), False
    if TANPA_LLM.get():  # sengaja dimatikan, bukan gagal
        halaman = dict.fromkeys(f"[{label_sumber(d.metadata.get('source', '?'))} hal.{d.metadata.get('page', 0) + 1}]" for d in docs)
        kapan = ("Kalau **belum membaik dalam 48 jam** atau bertambah berat." if boleh
                 else "**Dalam 24 jam**, karena keluhan ini perlu dilihat langsung.")
        return {"health_info": TANPA_RINGKASAN.format(halaman=", ".join(halaman), kapan=kapan), "info_gagal": False,
                "allow_selfcare": boleh, "citations": _sitasi(docs), "trace": ["health_info"]}
    try:
        teks = get_llm().invoke(PROMPT.format(
            kandidat=kandidat or "di luar cakupan model", keluhan=state.get("user_message", ""),
            durasi=f"{state.get('profile', {}).get('durasi_hari', '?')} hari",
            konteks=konteks, feedback=state.get("review_feedback") or "-")).content
        if isinstance(teks, list):  # beberapa model mengembalikan list blok
            teks = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in teks)
    except Exception as e:
        print(f"[health_info] LLM gagal: {e}")
        gagal = True
        teks = ("_Penjelasan pedoman belum dapat dibuat karena layanan AI sedang penuh. Coba lagi beberapa menit lagi, "
                "atau periksa ke Puskesmas/klinik kampus bila keluhan mengganggu._")
    return {"health_info": teks, "info_gagal": gagal, "allow_selfcare": boleh, "citations": _sitasi(docs),
            "trace": ["health_info"]}
