"""Router LLM multi API key: bila satu key/provider kena limit atau gagal, pindah ke berikutnya.

Konfigurasi di .env:
    LLM_ROUTES=groq:qwen/qwen3.8-27b,groq:openai/gpt-oss-120b,google:gemini-2.5-flash
    GROQ_API_KEYS=key1,key2,key3        # boleh juga GROQ_API_KEY (satu key)
    GOOGLE_API_KEYS=key1                # opsional
    LLM_COOLDOWN_SECONDS=60             # lama istirahat bila server tidak memberi tahu kapan limit pulih
    LLM_MAX_WAIT_SECONDS=20             # batas menunggu per panggilan bila semua rute kena limit

Urutan percobaan: untuk tiap rute (provider:model) dicoba semua key provider itu berurutan,
baru pindah ke rute berikutnya. Contoh: qwen#1 -> qwen#2 -> qwen#3 -> gpt-oss#1 -> ... -> gemini#1.
Key yang kena limit (429) / quota / server error / koneksi gagal diberi cooldown lalu dilewati;
key tidak valid (401/403) diistirahatkan 1 jam. Bila semua rute gagal tetapi ada yang pulih sebelum
LLM_MAX_WAIT_SECONDS, router menunggu lalu mencoba lagi. Galat lain langsung dilempar.

Catatan: limit Groq berlaku per organisasi. Beberapa key dari satu akun berbagi kuota yang sama, jadi
cadangan yang benar-benar berguna adalah model lain, akun anggota lain, atau provider lain (Gemini).
"""
import json
import os
import re
import time

PLACEHOLDER_PREFIX = "isi_"
_cooldown: dict[str, float] = {}


def _kabar(status: str, **data):
    """Kirim status ke visualisasi (stream_mode="custom"). Di luar graf tidak ada penerimanya, jadi diabaikan."""
    try:
        from langgraph.config import get_stream_writer
        get_stream_writer()({"jenis": "llm", "status": status, **data})
    except Exception:
        pass


def _keys(provider: str) -> list[str]:
    p = provider.upper()
    raw = os.getenv(f"{p}_API_KEYS", "") + "," + os.getenv(f"{p}_API_KEY", "")
    out = []
    for k in (x.strip() for x in raw.split(",")):
        if k and not k.startswith(PLACEHOLDER_PREFIX) and k not in out:
            out.append(k)
    return out


def _routes() -> list[tuple[str, str]]:
    raw = os.getenv("LLM_ROUTES", "").strip()
    if not raw:  # kompatibel dengan konfigurasi lama (LLM_PROVIDER + LLM_MODEL)
        raw = f"{os.getenv('LLM_PROVIDER', 'groq')}:{os.getenv('LLM_MODEL', 'qwen/qwen3.8-27b')}"
    routes = []
    for item in raw.split(","):
        prov, _, model = item.strip().partition(":")
        if prov:
            routes.append((prov.strip().lower(), model.strip()))
    return routes


def _build(provider: str, model: str, key: str | None):
    if provider == "groq":
        from langchain_groq import ChatGroq
        extra = {"reasoning_format": "hidden"} if "qwen" in model.lower() else {}  # sembunyikan <think>
        return ChatGroq(model=model, api_key=key, temperature=0, max_retries=0, timeout=60, **extra)
    if provider == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(model=model, google_api_key=key, temperature=0, max_retries=0)
    if provider == "ollama":
        from langchain_ollama import ChatOllama  # pip install langchain-ollama
        return ChatOllama(model=model, temperature=0)
    raise ValueError(f"Provider tidak dikenal di LLM_ROUTES: {provider}")


def _alasan_pindah(e: Exception) -> str | None:
    """Return label alasan bila galat ini layak dipindah ke key/provider lain, else None."""
    status = getattr(e, "status_code", None) or getattr(getattr(e, "response", None), "status_code", None)
    nama = type(e).__name__.lower()
    pesan = str(e).lower()
    # dicek paling awal: pesan galat ini memuat teks buatan LLM yang bisa kebetulan berisi "429" atau "403"
    if "outputparser" in nama or any(s in pesan for s in ("tool_use_failed", "did not call a tool",
                                                         "json_validate_failed")):
        return "output terstruktur gagal"
    if status == 429 or "ratelimit" in nama or any(s in pesan for s in
                                                   ("rate limit", "rate_limit", "429", "quota", "resource_exhausted",
                                                    "tokens per", "requests per")):
        return "limit"
    if status in (401, 403) or "authentication" in nama or "permission" in nama or any(
            s in pesan for s in ("invalid api key", "api key not valid", "api_key_invalid", "401", "403")):
        return "key tidak valid"
    if (isinstance(status, int) and status >= 500) or any(s in nama for s in ("connection", "timeout",
                                                                               "internalserver", "unavailable")):
        return "server/koneksi"
    if status == 404 or "model_not_found" in pesan or "does not exist" in pesan or "decommissioned" in pesan:
        return "model tidak tersedia"
    return None


def _detik_pulih(e: Exception) -> float | None:
    """Lama menunggu yang disebut server (header Retry-After atau "try again in 1m2.5s"), None bila tidak ada."""
    header = getattr(getattr(e, "response", None), "headers", None) or {}
    try:
        return float(header.get("retry-after"))
    except (TypeError, ValueError):
        pass
    if m := re.search(r"try again in (?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)(ms|s))?", str(e).lower()):
        jam, menit, n, unit = m.groups()
        detik = int(jam or 0) * 3600 + int(menit or 0) * 60 + float(n or 0) / (1000 if unit == "ms" else 1)
        return detik or None
    return None


class LLMRouter:
    def __init__(self):
        self.cooldown = float(os.getenv("LLM_COOLDOWN_SECONDS", 60))
        self.max_tunggu = float(os.getenv("LLM_MAX_WAIT_SECONDS", 20))
        self.slots = []  # (label, provider, model, key)
        for prov, model in _routes():
            keys = [None] if prov == "ollama" else _keys(prov)
            for i, k in enumerate(keys, 1):
                self.slots.append((f"{prov}:{model}#{i}", prov, model, k))
        if not self.slots:
            raise RuntimeError("Belum ada API key LLM yang diisi di .env (GROQ_API_KEYS / GOOGLE_API_KEYS) "
                               "-> mode tanpa LLM")
        self._models = {}
        self.last_used = None

    def _model(self, slot):
        label, prov, model, key = slot
        if label not in self._models:
            self._models[label] = _build(prov, model, key)
        return self._models[label]

    def _run(self, fn):
        gagal = []
        model_gagal = set()  # output terstruktur gagal: temperature 0, jadi key lain dengan model sama akan gagal juga
        batas = time.time() + self.max_tunggu
        while True:
            for slot in self.slots:
                label, prov, model, _ = slot
                if (prov, model) in model_gagal or _cooldown.get(label, 0) > time.time():
                    continue
                nama = model.split("/")[-1]
                _kabar("panggil", model=nama)
                try:
                    hasil = fn(self._model(slot), prov)
                    if self.last_used != label:
                        print(f"[llm] memakai {label}")
                    self.last_used = label
                    return hasil
                except Exception as e:
                    alasan = _alasan_pindah(e)
                    if alasan is None:
                        raise
                    if alasan == "output terstruktur gagal":
                        model_gagal.add((prov, model))
                    elif alasan in ("key tidak valid", "model tidak tersedia"):
                        _cooldown[label] = time.time() + 3600
                    else:
                        _cooldown[label] = time.time() + (_detik_pulih(e) or self.cooldown)
                    gagal.append(f"{label} ({alasan})")
                    _kabar("pindah", model=nama, alasan=alasan)
                    print(f"[llm] {label} {alasan} -> pindah ke rute berikutnya")
            pulih = min((_cooldown.get(s[0], 0) for s in self.slots if s[1:3] not in model_gagal), default=None)
            if pulih is None or pulih > batas:
                _kabar("gagal")
                raise RuntimeError("Semua rute LLM gagal: " + ("; ".join(gagal) or "semua key masih kena limit"))
            tunggu = max(0.0, pulih - time.time()) + 0.3
            _kabar("tunggu", detik=round(tunggu, 1))
            print(f"[llm] semua rute kena limit, menunggu {tunggu:.0f} detik")
            time.sleep(tunggu)

    def invoke(self, x, config=None, **kw):
        return self._run(lambda m, prov: m.invoke(x, config=config, **kw))

    def with_structured_output(self, schema, **kw):
        return _Structured(self, schema, kw)

    def status(self) -> list[dict]:
        now = time.time()
        return [{"rute": s[0], "siap": _cooldown.get(s[0], 0) <= now,
                 "cooldown_sisa_detik": max(0, round(_cooldown.get(s[0], 0) - now))} for s in self.slots]


class _Structured:
    def __init__(self, router, schema, kw):
        self.router, self.schema, self.kw = router, schema, kw

    def invoke(self, x, config=None, **kw):
        def jalan(m, prov):
            # Di Groq, gpt-oss sering menolak tool calling (tool_use_failed) dan qwen gagal di json_schema;
            # mode JSON + skema di prompt berhasil di keduanya. Pydantic tetap memvalidasi hasilnya.
            if prov == "groq" and isinstance(x, str) and not self.kw:
                skema = json.dumps(self.schema.model_json_schema(), ensure_ascii=False)
                prompt = (f"{x}\n\nBalas HANYA dengan satu objek JSON berisi data (bukan skemanya), "
                          f"sesuai JSON Schema ini:\n{skema}")
                return m.with_structured_output(self.schema, method="json_mode").invoke(prompt, config=config, **kw)
            return m.with_structured_output(self.schema, **self.kw).invoke(x, config=config, **kw)

        return self.router._run(jalan)
