"""Uji simulasi otomatis: mahasiswa acak benar-benar melewati jalur yang dimaksud, tanpa LLM/internet.

Pemakaian: python -m unittest tests.test_simulasi
"""
import random
import unittest
from types import SimpleNamespace
from unittest import mock

from langgraph.checkpoint.memory import MemorySaver

from sehatrantau import simulasi
from sehatrantau.agents import guard, health_info, intake, medication, reviewer, triage
from sehatrantau.graph import build_graph
from sehatrantau.settings import CLASSIFIER_PATH, DATA_LATIH_PATH, OUTPUTS_DIR

DOC = SimpleNamespace(page_content="pilek", metadata={"source": "ppk_fktp_kmk_1186_2022.pdf", "page": 429})
KASUS = [(jalur, k["id"]) for jalur, daftar in simulasi.data()["kasus"].items() for k in daftar]


def setUpModule():  # tes tidak boleh menghabiskan kuota LLM asli
    p = mock.patch("sehatrantau.llm._router", side_effect=RuntimeError("tes tanpa LLM"))
    p.start()
    unittest.addModuleCleanup(p.stop)


class PasienAcak(unittest.TestCase):
    def test_satu_putaran_memuat_semua_jalur(self):
        for seed in range(20):
            putaran = simulasi.satu_putaran(r=random.Random(seed))
            self.assertEqual({p["jalur"] for p in putaran}, {j for babak in simulasi.PUTARAN for j in babak})
            self.assertEqual(len({p["nama"] for p in putaran}), len(putaran))
            self.assertEqual(len({p["jalur"] for p in putaran[:4]}), 4)  # variasinya langsung terlihat
            self.assertTrue(all(18 <= p["usia"] <= 22 for p in putaran))

    def test_kasus_tidak_cepat_berulang(self):
        r, tampil = random.Random(1), []
        for _ in range(6):
            putaran = simulasi.satu_putaran(tampil[-16:], r)
            self.assertEqual(len({p["kasus"] for p in putaran}), len(putaran))
            jarang = {p["kasus"] for p in putaran if p["jalur"] in ("darurat", "luar_topik", "belum_khas")}
            self.assertFalse(jarang & set(tampil[-8:]))
            tampil += [p["kasus"] for p in putaran]

    def test_data_kasus(self):
        """Menjaga config/pasien_simulasi.yaml: gejalanya dikenali, dan ceritanya tidak menambah gejala tanpa sengaja."""
        for jalur, daftar in simulasi.data()["kasus"].items():
            for k in daftar:
                for sebutan in "|".join(k.get("utama", []) + k.get("gejala", [])).split("|"):
                    self.assertTrue(not sebutan or intake.cocok_sinonim(sebutan), (k["id"], sebutan))
                for t in k.get("pemicu", []):
                    self.assertFalse(intake.cocok_sinonim(t) or triage.cek_aturan(t) or intake.RISIKO.search(t), (k["id"], t))
                for t in k.get("kalimat", []):
                    self.assertEqual(bool(triage.cek_aturan(t)), jalur == "darurat", t)
                    self.assertEqual(guard.jelas_di_luar_topik(t), jalur == "luar_topik", t)

    def test_jawaban_sesuai_datanya(self):
        p = {"keluhan": "Aku pilek.", "gejala": ["pilek", "batuk", "bersin-bersin"], "usia": 19, "jk": "F", "hari": 2,
             "suhu": 38.4, "keamanan": {"obat_lain": "ya"}}
        j = simulasi.jawab(p, ["gejala_lain", "usia", "durasi", "suhu", "alergi_obat", "obat_lain"],
                           {"gejala_lain": ["batuk", "pilek", "kram"]})
        self.assertEqual(j, {"gejala_lain": "batuk", "usia": "19 tahun", "durasi": "2 hari", "suhu": "38,4 derajat",
                             "alergi_obat": "tidak", "obat_lain": "ya"})
        self.assertEqual(simulasi.jawab(p, ["gejala_lain"], {"gejala_lain": ["kram"]})["gejala_lain"], "batuk, bersin-bersin")
        self.assertEqual(simulasi.jawab({**p, "gejala": ["pilek"]}, ["gejala_lain"], {})["gejala_lain"], "tidak ada")
        self.assertEqual(intake.ekstrak_regex("usia: 19 tahun\ndurasi: 2 hari\nsuhu: 38,4 derajat")["suhu"], 38.4)


class Layani(unittest.TestCase):
    def setUp(self):
        self.app = build_graph(checkpointer=MemorySaver())
        for p in (mock.patch("sehatrantau.llm.get_retriever", return_value=SimpleNamespace(invoke=lambda q: [DOC])),
                  mock.patch.object(intake, "kandidat_evidence", return_value=[]), mock.patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    @unittest.skipUnless(CLASSIFIER_PATH.exists() and DATA_LATIH_PATH.exists(), "model klasifikasi belum ada")
    def test_setiap_kasus_lewat_jalurnya(self):
        r = random.Random(2026)
        with mock.patch("sehatrantau.llm._router", side_effect=AssertionError("LLM terpanggil")):
            for jalur, id_kasus in KASUS + [("khusus", None)] * 4:
                lain = [k for _, k in KASUS if k != id_kasus] if id_kasus else []  # sisakan hanya kasus yang diuji
                calon = [simulasi._pasien(r, jalur, set(), lain) for _ in range(40)]
                calon = [p for p in calon if id_kasus in (None, p["kasus"])][:5]
                self.assertEqual(len(calon), 5, id_kasus)
                for p in calon:
                    *event, akhir = simulasi.layani(self.app, p)
                    h = akhir["hasil"]
                    self.assertEqual(simulasi.jalur(h), jalur, (p["kasus"], p["keluhan"], h.get("user_answers"), h.get("top3")))
                    self.assertTrue(h.get("review_passed") or jalur in ("darurat", "luar_topik"), h.get("review_feedback"))
                    self.assertEqual(sum(e["type"] == "tunggu" for e in event), sum(e["type"] == "jawab" for e in event))

    def test_tidak_meninggalkan_jejak(self):
        sesi = OUTPUTS_DIR / "sesi"
        sebelum = set(sesi.glob("*")) if sesi.exists() else set()
        p = {"keluhan": "Pilek, batuk, sakit kepala sejak kemarin. Aku cowok, 20 tahun.", "gejala": [], "usia": 20, "jk": "M", "hari": 1}
        with mock.patch("sehatrantau.llm._router") as router:
            hasil = list(simulasi.layani(self.app, p))[-1]["hasil"]
        router.assert_not_called()
        self.assertIn("report_writer", hasil["trace"])
        self.assertEqual(set(sesi.glob("*")) if sesi.exists() else set(), sebelum)
        self.assertFalse(self.app.checkpointer.storage)

    def test_bisa_memakai_llm_asli(self):
        with mock.patch("sehatrantau.llm._router", side_effect=RuntimeError("kuota habis")) as router:
            *_, akhir = simulasi.layani(self.app, {"keluhan": "badan remuk", "usia": 20, "jk": "M", "hari": 1}, pakai_llm=True)
        self.assertTrue(router.called)
        self.assertTrue(akhir["hasil"]["info_gagal"])  # LLM gagal tetap dilaporkan gagal, bukan disamarkan


class ModeTanpaLLM(unittest.TestCase):
    """Aturan cadangan tiap agen, dipakai simulasi dan saat kuota LLM habis."""

    def test_penjaga_hanya_menolak_yang_jelas(self):
        for t in ("gara-gara ngoding python mataku perih", "stres mikirin krs", "badan rasanya remuk", "pusing mikirin presiden"):
            self.assertFalse(guard.jelas_di_luar_topik(t), t)

    def test_kata_risiko_utuh(self):
        for t, risiko in (("habis makan prasmanan", False), ("galau soal asmara", False), ("asmaku kambuh", True), ("aku hamil", True)):
            self.assertEqual(intake.ekstrak_regex(t)["kelompok_risiko"], risiko, t)

    def test_laki_laki_tidak_ditanya_hamil(self):
        for jk, n in (("M", 3), ("F", 4)):
            with mock.patch.object(medication, "interrupt", return_value={}) as tanya:
                hasil = medication.run({"profile": {"jenis_kelamin": jk}})
            self.assertEqual(len(tanya.call_args[0][0]["kunci"]), n)
            self.assertIn("kondisi khusus", hasil["otc_info"])  # tidak dijawab = dianggap berisiko
            self.assertTrue(medication.ada_kondisi_khusus(hasil["safety_answers"]))

    def test_penjelasan_pengganti_lolos_reviewer(self):
        with mock.patch("sehatrantau.llm.get_retriever", return_value=SimpleNamespace(invoke=lambda q: [DOC])), \
                simulasi.tanpa_llm():
            for hari, teks in ((1, "48 jam"), (5, "24 jam")):
                s = {"user_message": "pilek", "free_symptoms": ["pilek"], "profile": {"usia": 20, "durasi_hari": hari}}
                h = health_info.run(s)
                self.assertIn(teks, h["health_info"])
                self.assertEqual(reviewer.cek_aturan({**s, **h}), [])


if __name__ == "__main__":
    unittest.main()
