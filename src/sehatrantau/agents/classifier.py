"""3. Condition Classifier — layanan AI wajib (ML) (Guide §8.4)."""
from functools import lru_cache

import joblib
import numpy as np
import pandas as pd

from sehatrantau.settings import CLASSIFIER_PATH, DATA_LATIH_PATH, OOS_THRESHOLD, SERIOUS_PROB

DI_LUAR_DDX = ["diare", "mencret", "bab cair", "bintik merah", "mimisan", "demam naik turun",
               "tifus", "tipes", "dbd", "demam berdarah"]


@lru_cache
def load_bundle():
    """{"model", "features", "severity"} — dibuat oleh scripts/train_classifier.py."""
    return joblib.load(CLASSIFIER_PATH)


def peluang(evidences, prof) -> np.ndarray:
    """Peluang tiap penyakit, urut sesuai model.classes_."""
    b = load_bundle()
    feats = b["features"]
    x = pd.DataFrame([np.zeros(len(feats), dtype=np.uint8)], columns=feats)
    if "AGE" in x.columns:
        x["AGE"] = prof.get("usia", 20)
    if "SEX_M" in x.columns:
        x["SEX_M"] = int(prof.get("jenis_kelamin") == "M")
    for e in evidences:
        if e in x.columns:
            x[e] = 1
    return b["model"].predict_proba(x[feats])[0]


@lru_cache
def _frekuensi() -> tuple[list[str], np.ndarray]:
    """(kode gejala, seberapa sering tiap gejala muncul pada tiap penyakit) dari data latih."""
    df = pd.read_csv(DATA_LATIH_PATH)
    f = df.groupby("PATHOLOGY").mean().loc[list(load_bundle()["model"].classes_)]
    return list(f.columns), f.to_numpy().clip(0.02, 0.98)


def _sisa_ragu(j: np.ndarray) -> np.ndarray:
    """Entropi penyakit yang tersisa; j[..., jawaban, penyakit] = peluang gabungan."""
    t = j.sum(-1)
    return (t * np.log(t) - (j * np.log(j)).sum(-1)).sum(-1)


def pilih_pembeda(p: np.ndarray, frek: np.ndarray, boleh: list[int], n: int) -> list[int]:
    """Pilih n gejala yang bersama-sama paling mengurangi keraguan model (information gain, greedy)."""
    j, dipilih = np.maximum(p, 1e-9)[None, :], []
    for _ in range(min(n, len(boleh))):
        sisa = [s for s in boleh if s not in dipilih]
        f = frek[:, sisa].T[:, None, :]
        s = sisa[int(_sisa_ragu(np.concatenate([j * f, j * (1 - f)], axis=1)).argmin())]
        dipilih.append(s)
        j = np.concatenate([j * frek[:, s], j * (1 - frek[:, s])])
    return dipilih


def gejala_pembeda(evidences, prof, kecuali, n: int) -> list[str]:
    """Kode gejala yang paling membantu membedakan penyakit, mengingat gejala yang sudah disebut."""
    if not (CLASSIFIER_PATH.exists() and DATA_LATIH_PATH.exists()):
        return []
    kode, frek = _frekuensi()
    boleh = [i for i, k in enumerate(kode) if k not in kecuali and k not in evidences]
    return [kode[i] for i in pilih_pembeda(peluang(evidences, prof), frek, boleh, n)]


def run(state):
    teks = (state.get("user_message", "") + " " + " ".join(state.get("free_symptoms", []))).lower()
    if not CLASSIFIER_PATH.exists():
        print(f"[classifier] {CLASSIFIER_PATH.name} belum ada -> dianggap di luar cakupan model")
        return {"top3": [], "max_severity": 5, "out_of_scope": True, "oos_alasan": "model_belum_ada",
                "trace": ["classifier"]}

    b = load_bundle()
    # Opsi B (Kaggle) sudah mencakup dengue/tifoid/diare -> bundle menyimpan daftar kata kuncinya sendiri
    kata_oos = any(k in teks for k in b.get("oos_keywords", DI_LUAR_DDX))
    model, sev = b["model"], b["severity"]
    p = peluang(state.get("evidences", []), state.get("profile", {}))
    idx = np.argsort(p)[::-1][:3]
    top3 = [{"penyakit": str(model.classes_[i]), "p": round(float(p[i]), 3),
             "severity": int(sev.get(model.classes_[i], 5))} for i in idx]
    serius = [t["severity"] for t in top3 if t["p"] >= SERIOUS_PROB]
    if not state.get("evidences"):
        alasan = "tanpa_gejala_cocok"
    elif kata_oos:
        alasan = "kata_kunci"
    elif top3[0]["p"] < OOS_THRESHOLD:
        alasan = "keyakinan_rendah"
    else:
        alasan = ""
    return {"top3": top3, "max_severity": min(serius) if serius else 5,
            "out_of_scope": bool(alasan), "oos_alasan": alasan, "trace": ["classifier"]}
