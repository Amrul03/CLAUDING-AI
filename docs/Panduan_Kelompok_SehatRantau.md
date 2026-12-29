# SehatRantau: panduan memahami sistem untuk kelompok

Dokumen ini menjelaskan sistem kita dari konsep dasarnya sampai cara kerja tiap agen. Kamu tidak perlu membuka kodenya dulu untuk mengikuti isinya.

Semua contoh angka diambil dari program yang berjalan, per 15 Desember 2026. Bagian simulasi otomatis ditambahkan 29 Desember 2026 sesuai revisi dosen.

**Cara membaca**

- Waktumu sedikit: baca bagian 1, 3, dan 12.
- Ingin paham alurnya: lanjutkan ke bagian 4 dan 5.
- Ingin paham cara kerja AI-nya: baca bagian 2, 6, 7, dan 8.
- Akan mendemokan simulasinya: baca "Simulasi otomatis" di bagian 11.

**Isi**

1. Apa yang kita buat
2. Konsep dasar
3. Gambaran besar alur
4. Contoh lengkap dari awal sampai akhir
5. Enam agen secara detail
6. Model klasifikasi
7. RAG
8. Peran LLM
9. Aturan keselamatan
10. Hasil pengujian dan keterbatasan
11. Menjalankan di laptop sendiri
12. Poin yang wajib diingat
13. Daftar istilah

---

## 1. Apa yang kita buat

**SehatRantau** adalah sistem multi-agent untuk mahasiswa rantau yang sedang sakit dan bingung harus bagaimana.

Pengguna menulis keluhan dengan bahasa sehari-hari, misalnya "pilek dari kemarin". Sistem lalu memberi:

- arahan ke IGD atau 119 kalau ada tanda bahaya
- tiga kemungkinan kondisi beserta tingkat keparahannya
- penjelasan dari pedoman Kemenkes, termasuk kapan harus ke dokter
- info obat bebas, hanya kalau aman

**Masalah yang diselesaikan:** mahasiswa rantau sering menyepelekan gejala, tidak tahu seberapa serius kondisinya, atau asal minum obat.

**Batasnya:** sistem ini memberi indikasi awal. Sistem tidak mendiagnosis dan tidak memberi resep. Batas ini harus selalu kita sebut saat presentasi.

## 2. Konsep dasar

### AI agent

Agent adalah program yang punya **satu tugas**, menerima masukan, mengolahnya, lalu menghasilkan keluaran. Cara mengolahnya bisa berbeda-beda: ada yang memakai LLM, ada yang memakai model machine learning, ada yang memakai aturan.

Jadi agent tidak sama dengan LLM. Agen Classifier kita, misalnya, sama sekali tidak memakai LLM.

### Multi-agent system

Beberapa agen yang bekerja sama untuk menyelesaikan satu masalah. Keluaran satu agen menjadi masukan agen berikutnya.

Bayangkan sebuah klinik. Ada petugas pendaftaran, perawat triase, dokter, apoteker, dan pemeriksa akhir. Masing-masing punya keahlian sendiri, dan berkas pasien berpindah dari satu meja ke meja berikutnya.

### Orkestrasi

Pengaturan siapa bekerja kapan. Di klinik, pasien gawat langsung dibawa ke IGD tanpa antre ke apoteker. Di sistem kita, keputusan seperti itu dibuat oleh graf.

### LangGraph

Framework untuk membuat orkestrasi dalam bentuk graf. Ada empat istilah utama:

| Istilah | Arti | Di klinik |
| --- | --- | --- |
| **Node** | Satu langkah kerja | Satu meja petugas |
| **Edge** | Jalur dari satu node ke node lain | Lorong antar meja |
| **Conditional edge** | Jalur yang dipilih berdasarkan keadaan | Persimpangan: ke IGD atau ke dokter |
| **State** | Data bersama yang dibaca dan ditulis semua node | Berkas pasien |

### LangChain

Pustaka yang menyediakan komponen untuk bekerja dengan LLM dan dokumen. Kita memakainya untuk memanggil LLM, membaca PDF, memotong teks, dan menyimpan vektor.

Singkatnya, **LangGraph mengatur alurnya, LangChain menyediakan alatnya**.

### Tiga jenis "otak" di sistem kita

| Jenis | Kelebihan | Dipakai untuk |
| --- | --- | --- |
| **Aturan** | Pasti dan bisa diperiksa | Tanda bahaya, syarat obat |
| **Model machine learning** | Memberi peluang yang bisa diukur | Memperkirakan kondisi |
| **LLM** | Paham bahasa manusia | Membaca cerita, menulis penjelasan |

Prinsip utama kita: **LLM mengurus bahasa, aturan memegang keputusan keselamatan.**

## 3. Gambaran besar alur

```text
               Pesan pengguna
                     |
                     v
          +--------------------+  di luar topik  +-----------------+
          | PENJAGA TOPIK      | --------------> | Ditolak sopan   | --> SELESAI
          +--------------------+                 +-----------------+
                     | tentang kesehatan
                     v
          +--------------------+   data kurang   +-----------------+
          | 1. INTAKE          | --------------> | Tanya pengguna  |
          |                    | <-------------- |                 |
          +--------------------+     jawaban     +-----------------+
                     |
                     | data cukup, atau ada tanda bahaya
                     v
          +--------------------+   ada bahaya    +-----------------+
          | 2. TRIAGE          | --------------> | Respons darurat | --> SELESAI
          +--------------------+                 +-----------------+
                     | aman
                     v
          +--------------------+
          | 3. CLASSIFIER      |  model machine learning
          +--------------------+
                     |
                     v
          +--------------------+   obat boleh    +-----------------+
    +---> | 4. HEALTH INFO     | --------------> | 5. MEDICATION   |
    |     |    (RAG)           |                 |                 |
    |     +--------------------+                 +-----------------+
    |                | obat dikunci                       |
    |                v                                    |
    |     +--------------------+                          |
    +---- | 6. SAFETY REVIEWER | <------------------------+
  perlu   +--------------------+
  revisi             | lolos, atau batas revisi tercapai
                     v
          +--------------------+
          | Penulis laporan    | --> SELESAI
          +--------------------+
```

Totalnya ada **enam agen** dan **empat node pendukung** (penjaga topik, tanya pengguna, respons darurat, penulis laporan).

### Lima persimpangan

| Setelah | Pertanyaan | Jawaban dan jalurnya |
| --- | --- | --- |
| Penjaga topik | Pesannya tentang kesehatan? | Tidak: ditolak, selesai. Ya: ke Intake |
| Intake | Datanya cukup? | Kurang: tanya pengguna. Cukup atau ada tanda bahaya: ke Triage |
| Triage | Ada tanda bahaya? | Ada: respons darurat. Tidak: ke Classifier |
| Health Info | Info obat aman ditampilkan? | Aman: ke Medication. Tidak: langsung ke Reviewer |
| Reviewer | Teksnya aman? | Tidak: kembali ke Health Info. Ya: ke penulis laporan |

### Dua putaran

1. **Bertanya balik** (Intake dan pengguna), paling banyak 2 kali.
2. **Revisi** (Reviewer dan Health Info), paling banyak 1 kali tulis ulang.

Keduanya dibatasi supaya sistem tidak berputar tanpa henti.

### Empat jalur yang bisa ditunjukkan saat demo

| Keluhan | Agen yang bekerja |
| --- | --- |
| Pilek ringan | Semua enam agen |
| Nyeri dada menjalar | Hanya Intake dan Triage, lalu respons darurat |
| Hamil dan pilek | Semua kecuali Medication |
| "Siapa presiden Indonesia?" | Tidak ada, ditolak penjaga topik |

Jalur yang berbeda ini membuktikan bahwa agennya tidak sekadar berbaris. Tombol **Putar simulasi** memperlihatkan semuanya tanpa perlu mengetik (bagian 11).

## 4. Contoh lengkap dari awal sampai akhir

Pengguna menulis: **"pilek dari kemarin"**

**Langkah 1. Penjaga topik memeriksa, lalu Intake membaca cerita.**
"Pilek" ada di kamus gejala, jadi pesannya langsung diteruskan. Gejala yang dikenali baru satu, yaitu pilek. Lama keluhan 1 hari. Usia dan jenis kelamin belum ada.

**Langkah 2. Sistem bertanya balik.**
Graf berhenti dan menunggu. Pertanyaannya:

- Ada gejala lain yang kamu rasakan? Pilihannya: nyeri otot, muntah, kelelahan, sakit kepala, nyeri dada, mudah marah, nafsu makan hilang, demam tinggi
- Berapa usiamu?
- Jenis kelaminmu?

Pengguna menjawab: sakit kepala, batuk, 20 tahun, perempuan.

**Langkah 3. Intake membaca ulang.**
Sekarang ada tiga gejala: pilek, sakit kepala, dan batuk. Datanya cukup.

**Langkah 4. Triage memeriksa bahaya.**
Tidak ada yang cocok dengan 13 kelompok tanda bahaya, jadi lanjut.

**Langkah 5. Classifier menghitung peluang.**

| Kondisi | Peluang | Tingkat keparahan |
| --- | --- | --- |
| Common Cold | 86% | Ringan |
| Migraine | 2% | Sedang |
| GERD | 1% | Ringan |

Jawaban tambahan tadi sangat berpengaruh. Dengan "pilek" saja, peluang Common Cold baru 41%. Ditambah sakit kepala menjadi 59%, lalu ditambah batuk menjadi 86%.

**Langkah 6. Health Info mencari pedoman.**
Sistem mengambil empat potongan teks dari PPK FKTP, salah satunya halaman 430 yang menyebut gejala *common cold*. LLM menulis penjelasan dari potongan itu beserta nomor halamannya.

Agen ini juga memeriksa syarat obat. Kondisinya ringan, baru 1 hari, usia 20 tahun, dan bukan kelompok risiko, jadi info obat boleh ditampilkan.

**Langkah 7. Medication menanyakan keamanan.**
Graf berhenti lagi untuk menanyakan empat hal: alergi obat, hamil atau menyusui, penyakit hati/ginjal/lambung, dan obat lain. Pengguna menjawab "tidak" untuk semuanya.

Hasilnya parasetamol untuk nyeri dan CTM untuk pilek, masing-masing dengan peringatannya.

**Langkah 8. Reviewer memeriksa.**
Tidak boleh ada diagnosis pasti, obat keras, dosis tanpa kutipan, atau halaman yang dikarang. Kalau ada, Health Info menulis ulang.

**Langkah 9. Penulis laporan menyusun hasil.**
Laporan dibuka dengan kotak **Intinya** (apa yang harus dilakukan, kemungkinan kondisi, obat bebas), disusun oleh aturan dan bukan LLM. Rinciannya ada di bawahnya. Semua hasil digabung menjadi satu laporan.

> Dengan LLM, kalimat yang dikenali bisa sedikit berbeda, sehingga persentasenya juga bisa berubah dari contoh ini.

## 5. Enam agen secara detail

### Bagaimana agen saling bertukar data

Semua agen membaca dan menulis ke satu **state** bersama. Agen tidak saling memanggil langsung. Isinya antara lain:

| Kolom | Isi | Ditulis oleh | Dibaca oleh |
| --- | --- | --- | --- |
| `profile` | Usia, jenis kelamin, lama keluhan, suhu | Intake | Health Info |
| `evidences` | Kode gejala | Intake | Classifier |
| `is_emergency` | Ada bahaya atau tidak | Triage | Persimpangan setelah Triage |
| `top3` | Tiga kemungkinan kondisi | Classifier | Health Info, laporan |
| `max_severity` | Kondisi terberat yang cukup mungkin | Classifier | Health Info |
| `allow_selfcare` | Info obat boleh tampil | Health Info | Persimpangan setelah Health Info |
| `health_info` | Penjelasan dari pedoman | Health Info | Reviewer, laporan |
| `otc_info` | Info obat bebas | Medication | Reviewer, laporan |
| `review_feedback` | Alasan teks ditolak | Reviewer | Health Info |

Saat Reviewer menolak, alasannya ditulis ke `review_feedback`, lalu Health Info membacanya sebagai catatan perbaikan. Itulah contoh komunikasi dua arah antar agen.

### Penjaga topik (sebelum agen 1)

**Tugas:** memastikan sistem hanya melayani konsultasi kesehatan.

Seperti satpam di pintu klinik, yang menanyakan keperluan sebelum mempersilakan masuk.

1. Kalau pesannya memuat gejala yang ada di kamus atau tanda bahaya, pesan langsung lewat.
2. Kalau tidak, LLM menilai apakah pesannya tentang kesehatan. "Badan rasanya remuk" diteruskan, "siapa presiden Indonesia" ditolak.
3. Kalau LLM ragu, pesan tetap diteruskan. Menolak orang sakit lebih berbahaya daripada meladeni pesan iseng.
4. Kalau LLM sedang mati, yang ditolak hanya pesan yang jelas bukan soal kesehatan, seperti "jadwal KRS kapan".

Balasan penolakannya mengajak pengguna menceritakan keluhan dan selalu menyebut 119.

### Agen 1: Intake

**Tugas:** mengubah cerita bebas menjadi data yang rapi.

**Masalahnya:** model klasifikasi hanya mengenal kode gejala berbahasa Inggris seperti `runny_nose`, sedangkan pengguna menulis "pilek" atau "ingusan".

**Cara kerjanya:**

1. **Kamus.** Kita punya kamus 131 gejala beserta sebutan sehari-harinya. "Hidung mampet" langsung cocok dengan `congestion`.
2. **Embedding.** Untuk kalimat yang tidak ada di kamus, sistem mencari gejala yang maknanya mirip. Contohnya, "kepala cenat-cenut" tidak ada di kamus, tetapi hasil pencarian teratasnya adalah `headache`.
3. **LLM.** LLM menerima 40 gejala terdekat dan memilih yang benar-benar disebut pengguna. LLM tidak boleh memilih di luar daftar itu.

**Bertanya dengan cerdas.** Kalau gejala yang dikenali kurang dari tiga, Intake menanyakan gejala lain dengan delapan pilihan. Pilihan itu dihitung dengan *information gain*: sistem mencari gejala yang jawabannya paling mempersempit kemungkinan penyakit.

Mirip permainan tebak hewan. Bertanya "apakah berkaki empat?" lebih berguna daripada "apakah namanya Momo?", karena jawabannya menyingkirkan lebih banyak kemungkinan.

### Agen 2: Triage

**Tugas:** menemukan tanda bahaya sebelum hal lain dikerjakan.

**Cara kerjanya:**

1. Keluhan dicocokkan dengan 13 kelompok tanda bahaya, misalnya sesak berat, nyeri dada menjalar, tanda stroke, demam dengan bintik merah, dan keinginan menyakiti diri.
2. LLM membaca keluhan yang sama untuk menangkap kalimat yang tidak dikenali aturan.

LLM hanya boleh **menambah** peringatan, tidak boleh membatalkannya. Alasannya, peringatan yang berlebihan lebih aman daripada bahaya yang terlewat.

Aturannya juga paham kata "tidak". "Demam, tidak ada mimisan" tidak dianggap berbahaya.

Kalau aturan sudah menemukan bahaya saat Intake bekerja, semua pertanyaan dilewati supaya arahan ke IGD langsung muncul.

### Agen 3: Condition Classifier

**Tugas:** memperkirakan tiga kondisi yang paling mungkin.

Ini model machine learning yang kita latih sendiri. Penjelasannya ada di bagian 6.

Kalau peluang tertinggi di bawah 35%, tebakan disembunyikan. Contohnya, "sakit kepala" saja menghasilkan Migraine 12%. Angka itu terlalu kecil untuk ditunjukkan ke pengguna.

### Agen 4: Health Info

**Tugas:** menjelaskan kondisi berdasarkan pedoman Kemenkes.

Ini agen RAG. Penjelasannya ada di bagian 7. Agen ini juga memutuskan apakah info obat boleh ditampilkan (bagian 9).

### Agen 5: OTC Medication

OTC singkatan dari *over the counter*, yaitu obat yang bisa dibeli tanpa resep.

**Tugas:** menyebut obat bebas yang sesuai gejala.

| Zat aktif | Untuk gejala |
| --- | --- |
| Parasetamol | Demam, nyeri |
| Klorfeniramin maleat (CTM) | Bersin, hidung gatal |
| Antasida | Nyeri ulu hati |
| Oralit | Diare ringan, mencegah dehidrasi |

Hal yang penting:

- Hanya empat zat itu yang boleh disebut.
- Obat dicocokkan dengan **gejala**, bukan dengan tebakan penyakit. Kalau tebakannya salah, obatnya tetap sesuai dengan keluhan.
- Pertanyaan hamil atau menyusui tidak diajukan ke laki-laki.
- Jawaban "tidak tahu" pada pertanyaan keamanan diperlakukan sama dengan "ya", dan pengguna diarahkan ke apoteker.
- Teksnya memakai templat, jadi LLM tidak pernah menulis dosis.

### Agen 6: Safety Reviewer

**Tugas:** memeriksa semua teks sebelum sampai ke pengguna.

**Pemeriksaan pertama dengan aturan.** Teks ditolak kalau memuat:

- diagnosis pasti, seperti "kamu pasti menderita…"
- obat keras, seperti antibiotik
- angka dosis tanpa kutipan
- halaman pedoman yang tidak ada di hasil pencarian

**Pemeriksaan kedua dengan LLM.** LLM berperan sebagai penilai, misalnya untuk menangkap bahasa yang menakut-nakuti.

Kalau dua kali tidak lolos, bagian yang bermasalah dibuang dan info obat disembunyikan.

## 6. Model klasifikasi

### Dataset

Kita memakai *Disease Symptom Prediction* dari Kaggle. Setiap baris berisi nama penyakit dan daftar gejalanya.

| | Jumlah |
| --- | --- |
| Baris asli | 4.920 |
| Baris setelah duplikat dibuang | **304** |
| Penyakit | 41 |
| Gejala | 131 |

**Temuan penting:** 93,8% isi dataset adalah duplikat, dan 41 dari 41 baris data uji bawaannya juga ada di data latih. Model yang diuji dengan data itu seperti siswa yang ujiannya memakai soal latihan yang sama persis. Nilainya tinggi, tetapi tidak membuktikan apa-apa.

Karena itu kita membuang duplikat dan tidak memakai data uji bawaannya. Ini nilai lebih yang layak diceritakan ke dosen.

### Cara kerja logistic regression

Bayangkan setiap penyakit punya papan skor. Setiap gejala menambah atau mengurangi skornya dengan bobot tertentu. Bobot itu dipelajari dari data.

Contoh bobot asli untuk Common Cold:

| Gejala | Bobot |
| --- | --- |
| Pilek | +2,57 |
| Hidung tersumbat | +2,54 |
| Tenggorokan teriritasi | +1,78 |
| Mual | −0,75 |
| Muntah | −1,18 |

Pilek menaikkan skor Common Cold, sedangkan muntah menurunkannya. Skor 41 penyakit lalu diubah menjadi peluang yang jumlahnya 100%.

### Cara melatihnya

1. **Augmentasi.** Dataset memuat rata-rata 7,6 gejala per baris, padahal pengguna biasanya hanya menyebut sedikit. Dari setiap baris latih kita buat 30 potongan acak, supaya model terbiasa dengan keluhan pendek.
2. **Validasi silang 5 lipatan.** Data dibagi lima. Model dilatih dengan empat bagian dan diuji dengan satu bagian yang belum pernah dilihatnya, lalu bergantian.

### Hasilnya

| Model | Benar, gejala lengkap | Benar, hanya 3 gejala |
| --- | --- | --- |
| **Logistic regression (dipilih)** | 100% | **90,5%** |
| Naive Bayes | 99,7% | 89,4% |
| Random forest | 99,0% | 88,4% |

Untuk 3 gejala, jawaban yang benar ada di tiga tebakan teratas pada 98,7% kasus.

**Yang sebaiknya kita sebut adalah 90,5%, bukan 100%.** Angka 100% muncul karena pola gejala di dataset ini sangat rapi, dan orang nyata tidak menyebut semua gejalanya.

### Kenapa ambangnya 35%

Ambang yang tinggi membuat tebakan lebih akurat, tetapi sistem lebih sering tidak menjawab. Pada 35%, sistem tetap menjawab 95% kasus, dan 92,8% jawabannya benar (diukur dengan 3 gejala).

### Dampak pertanyaan gejala lain

| Keluhan awal | Tebakan disembunyikan | Tebakan teratas benar |
| --- | --- | --- |
| 1 gejala | 98% menjadi 33% | 40% menjadi 78% |
| 2 gejala | 36% menjadi 5% | 76% menjadi 96% |

Angka ini hasil simulasi dengan data yang sejenis, jadi hasil pada orang nyata kemungkinan lebih rendah.

## 7. RAG

**RAG** singkatan dari *Retrieval-Augmented Generation*. LLM tidak menjawab dari ingatannya, tetapi dari dokumen yang dicarikan lebih dulu. Seperti ujian buka buku: jawabannya harus berdasarkan buku, dan halamannya harus disebut.

### Dokumen kita

| Dokumen | Halaman | Dipakai oleh |
| --- | --- | --- |
| Panduan Praktik Klinis FKTP, Kemenkes 2022 | 1.379 | Health Info |
| Perubahan panduan tersebut, 2022 | 300 | Health Info |
| Pedoman Obat Bebas dan Bebas Terbatas, 2007 | 80 | Medication |

### Persiapan, dikerjakan sekali

1. **Memotong dokumen** menjadi bagian sekitar 1.000 karakter. LLM tidak bisa menerima ribuan halaman sekaligus. Hasilnya 3.148 potongan dari panduan klinis dan 137 dari pedoman obat.
2. **Mengubahnya menjadi embedding**, yaitu deretan angka yang mewakili makna. Teks yang maknanya mirip punya angka yang berdekatan.
3. **Menyimpannya di Chroma**, basis data khusus untuk mencari berdasarkan kemiripan makna.

### Saat ada keluhan

1. Nama kondisi dan gejala dipakai sebagai kata pencarian.
2. Chroma mengembalikan 12 potongan yang paling mirip. Yang benar-benar memuat gejalanya didahulukan, lalu empat teratas dipakai.
3. LLM menulis penjelasan hanya dari empat potongan itu, dengan nomor halaman.
4. Reviewer memeriksa apakah halaman yang disebut memang ada di hasil pencarian.

Kalau dokumennya tidak tersedia, LLM tidak dipanggil, supaya tidak mengarang.

**Batasnya:** Reviewer memeriksa nomor halaman, bukan kebenaran setiap kalimat. Hasil pencarian juga tidak selalu tepat sasaran.

## 8. Peran LLM

LLM dipakai lewat layanan Groq: `qwen3.8-27b` sebagai model utama dan `gpt-oss-120b` sebagai cadangan.

| Agen | LLM dipakai untuk | Kalau LLM mati |
| --- | --- | --- |
| Penjaga topik | Menilai pesan yang tidak dikenali kamus | Hanya menolak yang jelas bukan soal kesehatan |
| Intake | Memilih gejala dari cerita | Kamus dan pola teks |
| Triage | Menambah deteksi bahaya | Aturan saja |
| Classifier | Tidak memakai LLM | Tetap jalan |
| Health Info | Menulis penjelasan | Muncul pesan bahwa penjelasan belum tersedia |
| Medication | Mencocokkan gejala ke daftar obat | Pencocokan kata |
| Reviewer | Menilai teks | Aturan saja |

Jadi sistem **tidak mati total** saat LLM bermasalah. Deteksi bahaya dan klasifikasi tetap berjalan, sedangkan penjelasan pedoman dan info obat tidak ditampilkan.

**Router LLM.** Layanan gratis punya batas pemakaian. Router kita berpindah otomatis ke API key atau model lain saat batasnya tercapai.

Satu konsultasi lengkap memakai sekitar enam panggilan LLM.

## 9. Aturan keselamatan

Info obat hanya muncul kalau semua syarat ini terpenuhi:

1. tidak ada kondisi berat dengan peluang 15% atau lebih di tiga teratas
2. keluhan kurang dari 3 hari
3. usia minimal 15 tahun
4. tidak hamil, menyusui, atau punya penyakit kronis
5. suhu di bawah 39 °C, kalau disebutkan
6. semua pertanyaan keamanan dijawab "tidak"
7. teksnya lolos Reviewer

Kalau syarat 1 sampai 5 ada yang tidak terpenuhi, atau usia dan lama keluhan tidak diketahui, laporan menyarankan periksa ke dokter dalam 24 jam.

## 10. Hasil pengujian dan keterbatasan

**Tes otomatis:** 39 tes, semuanya lulus.

**Simulasi:** 1.200 mahasiswa acak dijalankan tanpa LLM, dan semuanya menempuh jalur yang sesuai dengan jenis keluhannya.

**Skenario lengkap dengan LLM** (2 Desember 2026): 5 dari 5 selesai, dan 2 dari 2 kasus darurat terdeteksi. Tidak ada obat keras atau dosis tanpa kutipan yang muncul. Skenario ini belum diulang setelah perbaikan terakhir.

**Keterbatasan yang harus kita akui kalau ditanya:**

1. Data latih hanya 304 baris untuk 41 penyakit, sehingga beberapa tebakan janggal. Contohnya, sakit kepala, lelah, dan tidak nafsu makan ditebak cacar air 44%.
2. Dataset Kaggle ini tidak menjelaskan asal datanya dan tidak memuat usia atau jenis kelamin, jadi bias tidak bisa diperiksa.
3. Angka akurasi berlaku untuk dataset ini, bukan pasien nyata.
4. Tingkat keparahan penyakit dan daftar tanda bahaya belum diperiksa tenaga kesehatan.
5. Skenario uji baru lima.
6. Tanda bahaya dengan kalimat tidak biasa, yang hanya dikenali LLM, bisa tetap didahului pertanyaan usia dan lama keluhan.
7. Mahasiswa di simulasi dibuat dari 33 kasus yang gejalanya dikenali kamus. Simulasinya menunjukkan alur, bukan mengukur akurasi.

## 11. Menjalankan di laptop sendiri

**Yang dibutuhkan**

- Python 3.14 (versi yang kita pakai; minimal 3.11)
- Folder proyek terbaru. Minta langsung, karena model, dokumen PDF, dan basis data Chroma tidak disimpan di GitHub
- API key Groq milik sendiri, gratis di console.groq.com. Jangan membagikan API key lewat chat

**Langkahnya**, dijalankan di PowerShell dari folder proyek:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -e .
copy .env.example .env
```

Buka berkas `.env`, isi `GROQ_API_KEYS` dengan API key kamu, lalu jalankan:

```powershell
python scripts/web.py
```

Tunggu sampai model selesai dimuat, lalu buka http://localhost:8000. Saat pertama kali dijalankan, model embedding akan diunduh dulu, jadi butuh internet.

Di halaman itu ada chat dan panel agen. Panelnya punya dua tampilan: **Klinik 3D**, yang menggambarkan agen sebagai petugas klinik, dan **Diagram**, yang menyala sesuai agen yang sedang bekerja. Keduanya mengikuti proses asli, bukan animasi rekaman.

### Simulasi otomatis

Klik **Putar simulasi** di kanan atas. Mahasiswa fiktif akan antre di pintu klinik, masuk satu per satu dengan keluhan yang berbeda, lalu ditangani agen sesuai kondisinya. Simulasi berjalan terus sampai kamu menekan **Berhenti**.

| Tombol | Gunanya |
| --- | --- |
| Jeda / Lanjutkan, atau spasi | Berhenti sejenak untuk menjelaskan agen yang sedang bekerja |
| 1×, 2×, 4× | Kecepatan. Di 2×, semua jalur muncul dalam sekitar 2 menit |
| Klinik 3D / Diagram | Ganti tampilan tanpa menghentikan simulasi |
| Ikuti pasien | Kamera mendekat ke pasien yang sedang dilayani |
| Pakai LLM | Penjelasan ditulis LLM. Memakai kuota, dan mati sendiri setelah lima pasien |
| Berhenti | Menampilkan ringkasan, lalu chat bisa dipakai lagi |

Yang acak adalah mahasiswanya: nama, usia, jurusan, keluhan, lama sakit, dan data yang lupa disebut. **Keputusan agennya tidak diatur.** Keluhan itu diproses persis seperti kalau kita mengetiknya sendiri.

Setiap 8 pasien pasti berisi 3 keluhan ringan, 2 yang perlu ke dokter, 1 yang punya kondisi khusus, 1 darurat, dan 1 pesan di luar kesehatan.

Tanpa LLM, simulasi tidak memakai kuota sama sekali, jadi aman dipakai latihan. Kalau muncul pesan "Server masih versi lama", matikan server dengan Ctrl+C lalu jalankan lagi.

**Menambah keluhan sendiri.** Buka `config/pasien_simulasi.yaml`, salin salah satu kasus, dan ubah isinya. Petunjuknya ada di bagian atas berkas itu. Setelah itu jalankan pemeriksanya:

```powershell
python -m unittest tests.test_simulasi
```

Kalau gejalanya tidak dikenali atau jalurnya tidak sesuai, tes ini menyebutkan kasus yang bermasalah. Sesudah lulus, nyalakan ulang servernya.

**Berkas utama kalau ingin membaca kodenya**

| Berkas | Isi |
| --- | --- |
| `src/sehatrantau/graph.py` | Alur dan persimpangan. Mulai dari sini, isinya pendek |
| `src/sehatrantau/state.py` | Kolom state bersama |
| `src/sehatrantau/agents/` | Kode tiap agen, satu berkas per agen |
| `config/red_flags.yaml` | Daftar tanda bahaya |
| `config/pasien_simulasi.yaml` | Daftar keluhan mahasiswa untuk simulasi |
| `src/sehatrantau/simulasi.py` | Pembuat mahasiswa acak dan penjawab otomatis |
| `config/otc_whitelist.csv` | Daftar obat yang boleh disebut |
| `scripts/train_classifier_kaggle.py` | Pelatihan model |

## 12. Poin yang wajib diingat

1. Ada **enam agen**, satu **penjaga topik**, **lima persimpangan**, dan **dua putaran**.
2. LangGraph mengatur alur, LangChain menyediakan alat.
3. Agen berkomunikasi lewat **state bersama**.
4. Tanda bahaya diperiksa **sebelum** model klasifikasi berjalan.
5. Kita punya **klasifikasi dan RAG**, padahal tugas hanya meminta salah satu.
6. LLM mengurus bahasa, aturan memegang keputusan keselamatan.
7. Dataset Kaggle 4.920 baris, tetapi hanya **304 yang unik**.
8. Akurasi yang kita pakai adalah **90,5%** dengan tiga gejala.
9. Obat dicocokkan dengan gejala, bukan penyakit, dan tanpa dosis.
10. Simulasi memakai mahasiswa fiktif, tetapi **agen dan keputusannya asli**.
11. Ini indikasi awal, **bukan diagnosis**.

## 13. Daftar istilah

| Istilah | Arti singkat |
| --- | --- |
| Agent | Program dengan satu tugas tertentu |
| Orkestrasi | Pengaturan urutan dan jalur kerja agen |
| State | Data bersama yang dibaca dan ditulis semua agen |
| Node / edge | Langkah kerja / jalur antar langkah |
| `interrupt` | Fungsi LangGraph untuk berhenti dan menunggu jawaban pengguna |
| LLM | Model bahasa besar, seperti Qwen |
| Embedding | Deretan angka yang mewakili makna teks |
| Vector store | Basis data untuk mencari teks berdasarkan makna, di sini Chroma |
| RAG | LLM menjawab berdasarkan dokumen yang dicari lebih dulu |
| Logistic regression | Model klasifikasi yang menjumlahkan bobot tiap gejala |
| Information gain | Ukuran seberapa banyak sebuah pertanyaan mengurangi keraguan |
| Augmentasi | Membuat variasi data latih dari data yang ada |
| Validasi silang | Menguji model bergantian dengan data yang tidak ikut dilatih |
| Top-1 / top-3 | Jawaban benar ada di tebakan teratas / tiga teratas |
| Red flag | Tanda bahaya yang butuh pertolongan segera |
| Swamedikasi | Mengobati diri sendiri dengan obat bebas |
