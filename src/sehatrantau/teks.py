"""Pencocokan frasa bahasa sehari-hari yang sadar ejaan dan negasi (dipakai Triage & Medication)."""
import re

_BAKU = [
    (re.compile(r"\b(nggak|ngga|enggak|engga|gak|ga|gk|tdk|tak)\b"), "tidak"),
    (re.compile(r"nafas"), "napas"),
    (re.compile(r"\b(pengin|pengen|kepengen|kepingin|pingin)\b"), "ingin"),
    (re.compile(r"[ \t]+"), " "),
]
# Sengaja sempit: kata negasi harus tepat sebelum frasa. Kalimat yang meragukan
# ("tidak ada ruam atau mimisan") tetap dianggap dialami, karena alarm palsu lebih aman daripada terlewat.
_NEGASI = re.compile(
    r"(?<!\w)(tidak|bukan|tanpa|belum)"
    r"( (ada|sampai|mengalami|merasa|merasakan|disertai|gejala|tanda))* $")


def normalisasi(teks: str) -> str:
    t = str(teks).lower()
    for pola, ganti in _BAKU:
        t = pola.sub(ganti, t)
    return t


def ada_frasa(teks_normal: str, frasa: str) -> bool:
    """True bila frasa muncul minimal sekali tanpa dinegasikan. `teks_normal` sudah lewat normalisasi()."""
    f = normalisasi(frasa)
    i = teks_normal.find(f)
    while i != -1:
        if not _NEGASI.search(teks_normal[:i]):
            return True
        i = teks_normal.find(f, i + 1)
    return False
