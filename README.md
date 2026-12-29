# SehatRantau — Multi-Agent System (LangGraph + LangChain)

Indikasi awal keluhan kesehatan mahasiswa rantau. **Bukan diagnosis, bukan resep.** Tanda bahaya → IGD / **119**.
Panduan lengkap: [docs/GUIDE_SehatRantau_MAS.md](docs/GUIDE_SehatRantau_MAS.md).

## Setup

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -e .
copy .env.example .env   # lalu isi GROQ_API_KEY
```

## Urutan pengerjaan (Guide §9)

| # | Langkah | Perintah |
| --- | --- | --- |
| 2 | **Opsi B (dipakai tim):** unduh Kaggle *Disease Symptom Prediction* (itachi9604), taruh `dataset.csv` (atau `Training.csv` + `Testing.csv`) di `data/raw/kaggle/` | `python scripts/prepare_kaggle.py data/raw/kaggle data/processed` |
| 2b | Cek/verifikasi severity 41 penyakit (nilai awal, konsultasikan ke dosen) | edit `config/severity_penyakit_kaggle.csv` |
| 3 | Kamus gejala Indonesia (draf 131 gejala sudah terisi; tim periksa & tambah sinonim di skrip) | `python scripts/isi_kamus_gejala.py` |
| 4 | Latih model (StratifiedKFold 5 pada baris unik) | `python scripts/train_classifier_kaggle.py` |
| 5 | Isi `config/otc_whitelist.csv` dari PDF pedoman; unduh UCI 462 ke `data/raw/uci_drug/` | `python scripts/prepare_drug_reviews.py data/raw/uci_drug config/otc_whitelist.csv data/processed` |
| 6 | Taruh PDF PPK FKTP & Pedoman Obat Bebas (nama file mengandung "obat") di `data/docs/` | `python scripts/build_vectorstore.py` |
| 8 | LangGraph Studio | `langgraph dev` |
| 9 | Skenario uji (lengkapi jadi 40 baris) | `python scripts/run_eval.py` |
| 9b | Uji aturan deterministik (tanpa LLM/internet) | `python -m unittest discover tests -v` |
| 10 | Demo terminal / ekspor graf | `python scripts/chat.py` · `python scripts/chat.py --graph-png` |
| 11 | Demo web chat + klinik 3D/diagram yang menampilkan kerja agen real time (buka http://127.0.0.1:8000). Tombol **Putar simulasi**: mahasiswa acak datang bergantian tanpa perlu mengetik | `python scripts/web.py` |

Skrip Opsi A (DDXPlus: `prepare_ddxplus.py`, `train_classifier.py`) tetap disimpan sebagai alternatif.

## Struktur

```text
config/        red_flags.yaml, otc_whitelist.csv, kamus_gejala_id.csv, pasien_simulasi.yaml
data/          raw/ (ddxplus, uci_drug), processed/, docs/ (PDF RAG)
models/        classifier.joblib
vectorstore/   Chroma (koleksi ppk & obat)
src/sehatrantau/
  settings.py  path + parameter .env
  state.py     SehatState
  llm.py       get_llm(), get_embeddings(), get_retriever()
  llm_router.py router multi API key + menunggu limit singkat
  teks.py      pencocokan frasa sadar ejaan & negasi
  alur.py      event kerja agen (stream LangGraph) untuk visualisasi web
  simulasi.py  mahasiswa acak + jawaban otomatis untuk simulasi web
  graph.py     graf LangGraph (diekspor sebagai `graph` untuk Studio)
  agents/      guard (penjaga topik), intake, triage, classifier, health_info, medication, reviewer, nodes
scripts/       prepare_*, train_classifier, build_vectorstore, chat, web, run_eval
web/           index.html (chat + diagram), klinik.js (klinik 3D), vendor/ (Three.js 0.187, lisensi MIT)
tests/         skenario_uji.csv, test_aturan.py, test_simulasi.py
outputs/       sesi/, eval/, graph.png
```

Pesan di luar kesehatan ditolak `guard` sebelum masuk ke Intake. Keluhan yang dikenali kamus gejala atau aturan bahaya
langsung lewat; sisanya dinilai LLM. Bila LLM gagal, hanya pesan yang jelas di luar topik yang ditolak.

Simulasi menjalankan graf yang sama tanpa LLM (hemat kuota; bisa dinyalakan lewat "Pakai LLM"). Setiap 8 pasien melewati
semua jalur. Tambah keluhan di `config/pasien_simulasi.yaml`, lalu periksa dengan `python -m unittest tests.test_simulasi`.

Bila gejala yang dikenali kurang dari `MIN_GEJALA` (bawaan 3), Intake menanyakan gejala lain. Pilihannya dihitung dari
model: gejala yang paling mengurangi keraguan (information gain). Bila aturan sudah
menemukan tanda bahaya, semua pertanyaan dilewati supaya arahan ke IGD/119 langsung muncul.

Graf tetap bisa di-import walau model/vector store/API key belum ada: agen otomatis
jatuh ke mode aman (aturan deterministik, "di luar cakupan model"), sehingga Studio bisa dibuka sejak awal.
