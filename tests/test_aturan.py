"""Uji aturan deterministik tanpa LLM/internet.

Pemakaian: python -m unittest discover tests -v
"""
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from sehatrantau import alur, llm_router
from sehatrantau.agents import guard, health_info, intake, medication, nodes, reviewer, triage
from sehatrantau.graph import build_graph


def setUpModule():  # tes tidak boleh menghabiskan kuota LLM asli
    p = mock.patch("sehatrantau.llm._router", side_effect=RuntimeError("tes tanpa LLM"))
    p.start()
    unittest.addModuleCleanup(p.stop)


class Triase(unittest.TestCase):
    def test_negasi_bukan_darurat(self):
        for t in ["pilek, demam ringan, tidak ada gusi berdarah, tidak mimisan", "batuk pilek, gak pingsan, nggak kejang",
                  "flu tanpa sesak napas berat"]:
            self.assertEqual(triage.cek_aturan(t), [], t)

    def test_tetap_darurat(self):
        for t in ["sesak nafas berat", "gak bisa nafas", "batuk darah dari pagi", "aku overdosis paracetamol", "pengin mati aja",
                  "demam, tidak mimisan tapi gusi berdarah", "tidak sadar 5 menit", "tidak demam tapi kejang",
                  "dada kiri sakit kayak ditekan", "tadi tidak kejang, sekarang kejang"]:
            self.assertTrue(triage.cek_aturan(t), t)


class Obat(unittest.TestCase):
    def test_hanya_tidak_yang_jelas_aman(self):
        for v in ["tidak", "Tidak.", "gak", "nggak ada", "tidak punya", "belum pernah"]:
            self.assertFalse(medication._berisiko(v), v)
        for v in ["ya", "Ya.", "ya, alergi parasetamol", "iya punya maag", "alergi penisilin", "tidak tahu", "", None,
                  "tidak, tapi punya maag"]:
            self.assertTrue(medication._berisiko(v), v)

    def test_gejala_ke_obat(self):
        c = lambda t: sorted(medication.cocokkan_gejala([], t))
        self.assertEqual(c("sakit kepala dan meriang"), ["Parasetamol"])
        self.assertEqual(c("nyeri ulu hati"), ["Antasida"])
        self.assertEqual(c("diare sejak kemarin"), ["Oralit"])
        for t in ["sakit perut melilit", "tidak demam, cuma batuk", "lemas"]:
            self.assertEqual(c(t), [], t)

    def test_whitelist_tanpa_placeholder(self):
        self.assertEqual(medication._isi("(isi dari pedoman)", "x"), "x")
        for _, w in medication.whitelist().iterrows():
            self.assertTrue(medication._isi(w["peringatan_utama"]) and medication._isi(w["halaman_pedoman"]), w["zat_aktif"])
            self.assertIsNone(reviewer.DOSIS.search(w["peringatan_utama"]))

    def test_syarat_swamedikasi(self):
        p = {"usia": 20, "durasi_hari": 1}
        f = health_info.boleh_swamedikasi
        self.assertTrue(f({"max_severity": 4, "profile": {**p, "suhu": 38}}))
        self.assertFalse(f({"max_severity": 4, "profile": {**p, "suhu": 40.5}}))
        self.assertFalse(f({"max_severity": 5, "oos_alasan": "model_belum_ada", "profile": p}))


class Reviewer(unittest.TestCase):
    sitasi = [{"sumber": "PPK FKTP 2022", "hal": 430}]

    def test_sitasi_di_teks(self):
        c = reviewer.cek_sitasi
        self.assertEqual(c({"health_info": "Istirahat [PPK FKTP 2022 hal.430].", "citations": self.sitasi}), [])
        self.assertEqual(c({"health_info": "Tidak ditemukan di pedoman.", "citations": self.sitasi}), [])
        self.assertTrue(c({"health_info": "Istirahat saja.", "citations": self.sitasi}))
        self.assertTrue(c({"health_info": "Istirahat [PPK FKTP 2022 hal.999].", "citations": self.sitasi}))
        self.assertTrue(c({"health_info": "pesan gagal", "info_gagal": True, "citations": self.sitasi}))


class Laporan(unittest.TestCase):
    def test_tanpa_teks_nyasar(self):
        teks = nodes.report_writer({"user_message": "pilek", "health_info": "x", "review_passed": True}, {})["final_report"]
        self.assertNotIn("01234", teks)

    def test_intinya_di_atas(self):
        dasar = {"user_message": "pilek", "health_info": "x", "review_passed": True, "max_severity": 4,
                 "top3": [{"penyakit": "Common Cold", "p": 0.86, "severity": 4}], "profile": {"usia": 20, "durasi_hari": 5}}
        t = nodes.report_writer(dasar, {})["final_report"]
        self.assertLess(t.index("## Intinya"), t.index("BUKAN diagnosis"))
        self.assertIn("**Periksa ke dokter, Puskesmas, atau klinik kampus dalam 24 jam.** Alasannya: keluhan sudah 3 hari", t)
        aman = {**dasar, "allow_selfcare": True, "otc_info": "| Parasetamol | nyeri |"}
        t = nodes.report_writer(aman, {})["final_report"]
        self.assertIn("pantau di rumah dulu", t)
        self.assertIn("**Obat bebas:** Parasetamol", t)
        self.assertNotIn("| Parasetamol", nodes.report_writer({**aman, "review_passed": False}, {})["final_report"])
        hamil = {**aman, "otc_info": "tidak ditampilkan",
                 "safety_answers": {**dict.fromkeys(medication.PERTANYAAN_KEAMANAN, "tidak"), "hamil_menyusui": "ya"}}
        t = nodes.report_writer(hamil, {})["final_report"]
        self.assertIn("Tanyakan dulu ke apoteker atau dokter", t)
        self.assertNotIn("pantau di rumah", t)

    def test_potongan_yang_memuat_gejala_didahulukan(self):
        d = [SimpleNamespace(page_content=t) for t in ("puting susu", "Lelah\nPusing", "impetigo", "vertigo, pusing")]
        self.assertEqual(health_info.dahulukan_yang_memuat(d, ["pusing"], k=3), [d[1], d[3], d[0]])
        self.assertEqual(health_info.dahulukan_yang_memuat(d, [], k=2), d[:2])

    def test_kemungkinan_kecil_tidak_mengarahkan_pedoman(self):
        top3 = [{"penyakit": "Common Cold", "p": 0.58}, {"penyakit": "Chicken pox", "p": 0.25}, {"penyakit": "hepatitis A", "p": 0.03}]
        self.assertEqual(health_info.kandidat_penjelasan({"top3": top3}), ["Common Cold", "Chicken pox"])
        self.assertEqual(health_info.kandidat_penjelasan({"top3": top3, "out_of_scope": True}), [])

    def test_judul_penjelasan_jujur(self):
        for info, judul in (("Istirahat [PPK FKTP 2022 hal.96].", "## Penjelasan dari pedoman"),
                            ("Istirahat, tidak ditemukan di pedoman.", "## Saran umum (tanpa rujukan pedoman)")):
            t = nodes.report_writer({"user_message": "pusing", "health_info": info, "review_passed": True}, {})["final_report"]
            self.assertIn(judul, t)

    def test_subjudul_dirapikan(self):
        for awal in ("**Gambaran singkat** Pusing", "### Gambaran singkat\nPusing", "Gambaran singkat: Pusing", "**Gambaran singkat:**\nPusing"):
            self.assertEqual(nodes.rapikan_subjudul(awal), "### Gambaran singkat\n\nPusing", awal)


class Intake(unittest.TestCase):
    def _run(self, pesan):
        llm = mock.Mock()
        llm.with_structured_output.return_value.invoke.return_value = intake.Ekstraksi(
            evidences=["headache", "pain_behind_the_eyes"])
        with mock.patch("sehatrantau.llm.get_llm", return_value=llm), \
                mock.patch.object(intake, "kandidat_evidence", return_value=[("headache", ""), ("pain_behind_the_eyes", "")]):
            return intake.run({"user_message": pesan})["evidences"]

    def test_migrain_bukan_dengue(self):
        self.assertNotIn("pain_behind_the_eyes", self._run("kepala sakit sebelah sampe ke mata kiri"))
        self.assertIn("pain_behind_the_eyes", self._run("demam dan nyeri di belakang mata"))


class PenjagaTopik(unittest.TestCase):
    def _run(self, pesan, kesehatan=None):
        """kesehatan: jawaban LLM; None = LLM mati."""
        llm = mock.Mock()
        llm.with_structured_output.return_value.invoke.return_value = guard.Topik(tentang_kesehatan=bool(kesehatan))
        galat = RuntimeError("tanpa LLM") if kesehatan is None else None
        with mock.patch("sehatrantau.llm.get_llm", return_value=llm, side_effect=galat) as m:
            return guard.run({"user_message": pesan}), m.called

    def test_keluhan_lewat_tanpa_llm(self):
        for t in ["pilek dari kemarin", "diare 5x sehari", "pengin mati aja", "dada kiri sakit kayak ditekan"]:
            r, pakai_llm = self._run(t, kesehatan=False)  # jawaban LLM yang keliru tidak boleh menolak keluhan ini
            self.assertFalse(r["di_luar_topik"] or pakai_llm, t)

    def test_di_luar_topik_ditolak(self):
        for t in ["siapa presiden indonesia hari ini", "buatkan kode python", "resep nasi goreng dong", "halo"]:
            r, _ = self._run(t, kesehatan=False)
            self.assertTrue(r["di_luar_topik"], t)
            self.assertIn("119", r["final_report"])

    def test_llm_mati_tidak_menolak(self):
        self.assertFalse(self._run("badan rasanya remuk")[0]["di_luar_topik"])

    def test_graf_berhenti_di_penjaga(self):
        llm = mock.Mock()
        llm.with_structured_output.return_value.invoke.return_value = guard.Topik(tentang_kesehatan=False)
        with mock.patch("sehatrantau.llm.get_llm", return_value=llm):
            h = build_graph().invoke({"user_message": "siapa presiden indonesia hari ini"})
        self.assertEqual(h["trace"], ["guard"])


class GejalaLain(unittest.TestCase):
    """Intake menanyakan gejala lain hanya bila perlu, dan jawabannya masuk ke model."""

    def _run(self, pesan, **jawaban):
        with mock.patch("sehatrantau.llm.get_llm", side_effect=RuntimeError("tanpa LLM")), \
                mock.patch.object(intake, "kandidat_evidence", return_value=[]):
            return intake.run({"user_message": pesan, "user_answers": jawaban})

    def test_hanya_bila_gejala_kurang(self):
        self.assertIn("gejala_lain", self._run("sakit kepala")["missing_info"])
        self.assertNotIn("gejala_lain", self._run("batuk, pilek, sakit tenggorokan")["missing_info"])
        self.assertNotIn("gejala_lain", self._run("sakit kepala", gejala_lain="tidak ada")["missing_info"])

    def test_tanda_bahaya_tidak_ditunda(self):
        self.assertEqual(self._run("dada kiri sakit kayak ditekan")["missing_info"], [])
        self.assertEqual(self._run("demam", gejala_lain="mimisan")["missing_info"], [])
        self.assertIn("usia", self._run("demam, tidak ada mimisan")["missing_info"])

    def test_jawaban_jadi_gejala(self):
        r = self._run("sakit kepala", gejala_lain="mual, mata berair")
        self.assertLessEqual({"headache", "nausea", "watering_from_eyes"}, set(r["evidences"]))
        self.assertIn("mual", r["free_symptoms"])
        self.assertEqual(self._run("sakit kepala", gejala_lain="tidak ada")["evidences"], ["headache"])

    def test_pilihan_bisa_dikenali_kembali(self):
        for e in (["headache"], ["itching"], ["cough"], ["mild_fever", "fatigue"], []):
            p = intake.pilihan_gejala(e, {})
            self.assertEqual(len(p), len(set(p)), p)
            for nama in p:
                self.assertTrue(set(intake.cocok_sinonim(nama)) - set(e), nama)


class Alur(unittest.TestCase):
    def test_event_jalur_darurat(self):
        app, cfg = build_graph(checkpointer=MemorySaver()), {"configurable": {"thread_id": "uji"}}
        with mock.patch("sehatrantau.llm.get_llm", side_effect=RuntimeError("tanpa LLM")), \
                mock.patch.object(intake, "kandidat_evidence", return_value=[]):
            langsung = list(alur.jalankan(app, {"user_message": "dada kiri sakit kayak ditekan"},
                                          {"configurable": {"thread_id": "uji-langsung"}}))
            awal = list(alur.jalankan(app, {"user_message": "demam"}, cfg))
            lanjut = list(alur.jalankan(app, Command(resume={"gejala_lain": "mimisan"}), cfg))
        self.assertEqual([e["node"] for e in langsung if e["type"] == "selesai"],
                         ["guard", "intake", "triage", "emergency_response"])
        self.assertIn("tanda bahaya", next(e["alasan"] for e in langsung if e.get("node") == "triage"))
        self.assertEqual([(e["type"], e.get("node")) for e in awal],
                         [("mulai", "guard"), ("selesai", "guard"), ("mulai", "intake"), ("selesai", "intake"),
                          ("mulai", "ask_user"), ("tunggu", "ask_user"), ("akhir", None)])
        self.assertEqual(len(awal[5]["tanya"]), 4)
        self.assertIn("__interrupt__", awal[-1]["hasil"])
        self.assertEqual([e["node"] for e in lanjut if e["type"] == "selesai"],
                         ["ask_user", "intake", "triage", "emergency_response"])
        self.assertTrue(all(e["alasan"] for e in lanjut if e["type"] == "mulai" and e["dari"]))
        self.assertNotIn("__interrupt__", lanjut[-1]["hasil"])
        self.assertTrue(lanjut[-1]["hasil"]["is_emergency"])

    def test_setiap_cabang_graf_punya_alasan(self):
        for e in build_graph().get_graph().edges:
            if not e.source.startswith("__") and not e.target.startswith("__"):
                self.assertTrue(alur.alasan_pindah(e.source, e.target, {}), (e.source, e.target))


class Galat(Exception):
    pass


class Router(unittest.TestCase):
    def setUp(self):
        llm_router._cooldown.clear()
        env = {"LLM_ROUTES": "groq:a,groq:b", "GROQ_API_KEYS": "k1,k2", "GROQ_API_KEY": "", "LLM_MAX_WAIT_SECONDS": "2"}
        with mock.patch.dict("os.environ", env):
            self.r = llm_router.LLMRouter()
        self.r._model = lambda slot: slot[0]
        self.addCleanup(llm_router._cooldown.clear)

    def test_menunggu_limit_singkat(self):
        t0 = time.time()

        def fn(label, _):
            if time.time() - t0 < 0.4:
                raise Galat("429 rate limit, please try again in 500ms")
            return label
        self.assertEqual(self.r._run(fn), "groq:a#1")

    def test_limit_panjang_langsung_menyerah(self):
        t0 = time.time()
        with self.assertRaises(RuntimeError):
            self.r._run(mock.Mock(side_effect=Galat("429 rate limit, try again in 14m24s")))
        self.assertLess(time.time() - t0, 1)

    def test_output_gagal_pindah_model(self):
        dicoba = []

        def fn(label, _):
            dicoba.append(label)
            if label.startswith("groq:a"):
                raise Galat("tool_use_failed 403")
            return label
        self.assertEqual(self.r._run(fn), "groq:b#1")
        self.assertEqual(dicoba, ["groq:a#1", "groq:b#1"])

    def test_detik_pulih(self):
        for teks, n in [("try again in 7.5s", 7.5), ("try again in 450ms", 0.45), ("try again in 1m2.5s", 62.5),
                        ("try again in 2h24m0s", 8640), ("lain", None)]:
            self.assertEqual(llm_router._detik_pulih(Galat(teks)), n, teks)


if __name__ == "__main__":
    unittest.main()
