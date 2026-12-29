"""Antarmuka web chat SehatRantau (alternatif scripts/chat.py).

Pemakaian:
    python scripts/web.py [--port 8000]
lalu buka http://127.0.0.1:8000 di browser.

POST /api/mulai dan /api/jawab membalas aliran NDJSON (satu objek JSON per baris): event kerja agen dari
sehatrantau.alur untuk visualisasi, lalu baris terakhir berisi pertanyaan, laporan, atau galat.
GET /api/simulasi/pasien dan POST /api/simulasi/layani dipakai tombol "Putar simulasi" (sehatrantau.simulasi).
"""
import sys

sys.stdout.reconfigure(encoding="utf-8")
import argparse
import json
import mimetypes
import queue
import re
import threading
import traceback
import uuid
from pathlib import Path
from typing import Iterator

import uvicorn
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command
from markdown_it import MarkdownIt
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from sehatrantau import simulasi
from sehatrantau.agents.medication import ada_kondisi_khusus
from sehatrantau.alur import jalankan
from sehatrantau.graph import build_graph

WEB = Path(__file__).resolve().parent.parent / "web"
mimetypes.add_type("text/javascript", ".js")  # registry Windows kadang memberi text/plain, lalu modul JS ditolak browser
APP = build_graph(checkpointer=MemorySaver())
MD = MarkdownIt("commonmark", {"html": False}).enable("table")
SUB = re.compile(r"<sub>.*?</sub>", re.S)


SITASI = re.compile(r"\[([^\[\]<>]*\bhal\.?\s*\d[^\[\]<>]*)\]")
BAGIAN = {"Intinya": "intinya", "Informasi obat": "obat", "Kapan harus": "dokter", "Data yang dipakai": "data"}


def _html_laporan(md: str, hasil: dict) -> str:
    """Markdown -> HTML; tiap judul dan isinya dibungkus <section> supaya bagian penting bisa diberi sorotan."""
    html = SITASI.sub(r'<span class="sitasi">\1</span>', MD.render(md))
    if hasil.get("is_emergency") or hasil.get("di_luar_topik"):
        return html
    awal, *potongan = re.split(r"(?=<h[23]>)", html)
    for p in potongan:
        judul = re.match(r"<h[23]>(.*?)</h", p).group(1)
        kelas = next((k for awalan, k in BAGIAN.items() if judul.startswith(awalan)), "")
        if kelas == "intinya":  # peringatan umum di bawahnya bukan bagian dari kotak sorotan
            kelas += " baik" if hasil.get("allow_selfcare") and not ada_kondisi_khusus(hasil.get("safety_answers")) else " awas"
            p, kutip, sisa = p.partition("<blockquote>")
            sisa = kutip + sisa
        else:
            sisa = ""
        awal += f'<section class="{kelas}">{p}</section>{sisa}'
    return awal


def _respons(hasil: dict, thread: str) -> dict:
    """Ubah keluaran graf jadi JSON untuk halaman: pertanyaan lanjutan atau laporan akhir."""
    if "__interrupt__" in hasil:
        v = hasil["__interrupt__"][0].value
        return {"type": "questions", "thread": thread,
                "items": [{"kunci": k, "pertanyaan": q, "pilihan": v.get("pilihan", {}).get(k)}
                          for k, q in zip(v["kunci"], v["pertanyaan"])]}
    laporan = SUB.sub("", hasil.get("final_report", "")).strip()  # jejak agen dikirim terpisah
    return {"type": "report", "thread": thread, "html": _html_laporan(laporan, hasil),
            "darurat": bool(hasil.get("is_emergency")), "ditolak": bool(hasil.get("di_luar_topik")),
            "jalur": simulasi.jalur(hasil), "trace": hasil.get("trace", [])}


def _alirkan(sumber: Iterator[dict], thread: str) -> StreamingResponse:
    """Graf dijalankan utuh di satu thread; event-nya diteruskan ke browser begitu terjadi."""
    antre: queue.Queue = queue.Queue()

    def kerja():
        try:
            for ev in sumber:
                antre.put(_respons(ev["hasil"], thread) if ev["type"] == "akhir" else ev)
        except Exception as e:  # mis. model/vector store belum dibuat
            traceback.print_exc()
            antre.put({"type": "error", "message": f"{type(e).__name__}: {e}"})
        finally:
            antre.put(None)

    def baris():
        while (ev := antre.get()) is not None:
            yield json.dumps(ev, ensure_ascii=False) + "\n"

    threading.Thread(target=kerja, daemon=True).start()
    return StreamingResponse(baris(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})


def _konsultasi(masukan, thread: str) -> StreamingResponse:
    return _alirkan(jalankan(APP, masukan, {"configurable": {"thread_id": thread}}), thread)


def _panaskan():
    """Muat embedding, model, dan vector store sebelum server dibuka, supaya keluhan pertama tidak menunggu belasan detik."""
    print("Memuat model dan pedoman...")
    try:
        from sehatrantau.agents.classifier import load_bundle
        from sehatrantau.agents.intake import kandidat_evidence
        from sehatrantau.llm import get_vectorstore
        kandidat_evidence("demam")
        load_bundle()
        for koleksi in ("ppk", "obat"):
            get_vectorstore(koleksi)
    except Exception as e:  # tiap agen punya mode aman sendiri
        print(f"Pemuatan awal dilewati: {e}")


# Browser wajib menanyakan versi terbaru; tanpa ini index.html baru bisa berjalan dengan klinik.js lama dari cache.
SELALU_CEK = {"Cache-Control": "no-cache"}


class Aset(StaticFiles):
    def file_response(self, *a, **kw):
        r = super().file_response(*a, **kw)
        r.headers.update(SELALU_CEK)
        return r


async def index(_: Request):
    return FileResponse(WEB / "index.html", headers=SELALU_CEK)


async def mulai(req: Request):
    data = await req.json()
    pesan = (data.get("message") or "").strip()
    if not pesan:
        return JSONResponse({"type": "error", "message": "Keluhan masih kosong."}, status_code=400)
    return _konsultasi({"user_message": pesan}, f"web-{uuid.uuid4().hex[:8]}")


async def jawab(req: Request):
    data = await req.json()
    thread = data.get("thread")
    # sesi hilang saat server dinyalakan ulang; tanpa cek ini graf berjalan lagi dengan keluhan kosong
    if not thread or not APP.get_state({"configurable": {"thread_id": thread}}).interrupts:
        return JSONResponse({"type": "error", "message": "Sesi ini sudah berakhir. Tulis ulang keluhanmu."},
                            status_code=400)
    return _konsultasi(Command(resume=data.get("jawaban") or {}), thread)


async def pasien_simulasi(req: Request):
    """Satu putaran mahasiswa acak. Jalur yang diharapkan tidak ikut dikirim: yang tampil adalah keputusan graf."""
    tampil = [k for k in req.query_params.get("tampil", "").split(",") if k]
    return JSONResponse([{k: v for k, v in p.items() if k != "jalur"} for p in simulasi.satu_putaran(tampil)])


async def layani_simulasi(req: Request):
    data = await req.json()
    return _alirkan(simulasi.layani(APP, data["pasien"], bool(data.get("llm"))), "simulasi")


app = Starlette(routes=[
    Route("/", index),
    Route("/api/mulai", mulai, methods=["POST"]),
    Route("/api/jawab", jawab, methods=["POST"]),
    Route("/api/simulasi/pasien", pasien_simulasi),
    Route("/api/simulasi/layani", layani_simulasi, methods=["POST"]),
    Mount("/aset", Aset(directory=WEB)),
])

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    _panaskan()
    print(f"SehatRantau web: http://{a.host}:{a.port}")
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")
