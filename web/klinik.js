/* Klinik 3D: tiap agen LangGraph menjadi petugas, dan pasien berjalan mengikuti edge graf yang dilewati.
   Modul ini hanya menggambar. Urutan dan waktunya diatur Alur di index.html dari event asli alur.py. */
import * as THREE from "three";
import { RoundedBoxGeometry } from "./vendor/RoundedBoxGeometry.js";

// [nama agen, peran di klinik, x, z]; baris belakang lalu berbalik ke baris depan, seperti alur grafnya
const PETUGAS = {
  guard: ["Penjaga topik", "Satpam", -10.2, -2.6],
  ask_user: ["Tanya balik", "Perawat wawancara", -8, -4.4],
  intake: ["Intake", "Resepsionis", -3.4, -4.4],
  triage: ["Triage", "Perawat triage", 1.2, -4.4],
  emergency_response: ["Respons darurat", "IGD", 6.6, -4.4],
  classifier: ["Classifier", "Laboratorium", 8.2, 2.6],
  health_info: ["Health Info", "Dokter", 4, 2.6],
  medication: ["Medication", "Apoteker", -0.2, 2.6],
  reviewer: ["Safety Reviewer", "Dokter penyelia", -4.4, 2.6],
  report_writer: ["Laporan", "Loket hasil", -8.6, 2.6],
};
const HIJAU = 0x1f9a73, MERAH = 0xd8433f, KUNING = 0xe0a020, BIRU = 0x2f7fc1, REDUP = 0xc3cdc6;
const NADA = { baik: HIJAU, awas: KUNING, bahaya: MERAH };
// Garis lantai penunjuk arah seperti di rumah sakit; satu garis untuk satu edge graf.
const GARIS = {
  "intake>ask_user": [BIRU, [-3.4, -2.7], [-4.4, -2.2], [-7, -2.2], [-8, -2.7]],
  "ask_user>intake": [HIJAU, [-8, -2.7], [-7, -3.1], [-4.4, -3.1], [-3.4, -2.7]],
  "intake>triage": [HIJAU, [-3.4, -2.7], [1.2, -2.7]],
  "triage>emergency_response": [MERAH, [1.2, -2.7], [6.6, -2.7]],
  "triage>classifier": [HIJAU, [1.2, -2.7], [1.2, -0.9], [6.1, -0.9], [6.1, 4.3], [8.2, 4.3]],
  "classifier>health_info": [HIJAU, [8.2, 4.3], [4, 4.3]],
  "health_info>medication": [BIRU, [4, 4.3], [-0.2, 4.3]],
  "medication>reviewer": [BIRU, [-0.2, 4.3], [-4.4, 4.3]],
  "health_info>reviewer": [HIJAU, [4, 4.3], [3.2, 5.2], [-3.6, 5.2], [-4.4, 4.3]],
  "reviewer>health_info": [KUNING, [-4.4, 4.3], [-3.6, 6], [3.2, 6], [4, 4.3]],
  "reviewer>report_writer": [HIJAU, [-4.4, 4.3], [-8.6, 4.3]],
  "masuk>guard": [HIJAU, [-11.4, -0.9], [-10.2, -0.9]],
  "guard>intake": [HIJAU, [-10.2, -0.9], [-3.4, -0.9], [-3.4, -2.7]],
};
// Simulasi: mahasiswa antre di jalan masuk lalu pulang lewat sisi satunya. Jalan pulang bukan edge graf, jadi tidak digaris.
const LUAR = -27;  // di luar pandangan kamera
const tempatAntre = i => [-13 - i * 1.15, -0.9];
const PULANG = {
  guard: [[-10.2, -0.9], [-9.4, -0.1], [-10.2, 0.75], [LUAR, 0.75]],
  report_writer: [[-8.6, 4.3], [-10.15, 4.3], [-10.15, 0.75], [LUAR, 0.75]],
  emergency_response: [[6.6, -2.7], [9.9, -2.7]],  // ke ambulans
};

const panggung = document.getElementById("panggung");
const tenang = matchMedia("(prefers-reduced-motion: reduce)");
const gelap = matchMedia("(prefers-color-scheme: dark)");

/* ---------- alat bantu ---------- */
const simpanan = new Map();
function bahan(warna) {
  if (!simpanan.has(warna)) simpanan.set(warna, new THREE.MeshStandardMaterial({ color: warna, roughness: 0.85 }));
  return simpanan.get(warna);
}
function pasang(induk, geo, mat, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(geo, typeof mat === "number" ? bahan(mat) : mat);
  m.position.set(x, y, z);
  m.castShadow = m.receiveShadow = true;
  induk.add(m);
  return m;
}
const kotak = (induk, w, h, d, warna, x = 0, y = 0, z = 0, r = 0.04) =>
  pasang(induk, new RoundedBoxGeometry(w, h, d, 2, Math.min(r, w / 2, h / 2, d / 2)), warna, x, y, z);
const tabung = (induk, r1, r2, h, warna, x, y, z) => pasang(induk, new THREE.CylinderGeometry(r1, r2, h, 24), warna, x, y, z);
const bola = (induk, r, warna, x, y, z) => pasang(induk, new THREE.SphereGeometry(r, 24, 18), warna, x, y, z);
function grup(induk, x = 0, y = 0, z = 0) {
  const g = new THREE.Group();
  g.position.set(x, y, z);
  induk.add(g);
  return g;
}
function kanvas(w, h, gambar) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  const ctx = c.getContext("2d"), tekstur = new THREE.CanvasTexture(c);
  tekstur.colorSpace = THREE.SRGBColorSpace;
  return { tekstur, lukis(...a) { ctx.clearRect(0, 0, w, h); gambar(ctx, ...a); tekstur.needsUpdate = true; } };
}
const layar = tekstur => new THREE.MeshBasicMaterial({ map: tekstur, transparent: true });
const jepit = x => Math.min(1, Math.max(0, x));
const lembut = t => t * t * (3 - 2 * t);
const susul = (kini, tuju, laju, dt) => kini + (tuju - kini) * (1 - Math.exp(-laju * dt));

/* ---------- orang ---------- */
function orang(induk, { kulit = 0xc98d63, baju, celana = 0x33424a, jas, jilbab, rambut = 0x2a1d18, panjang, kacamata, stetoskop, ransel }) {
  const g = grup(induk), kaki = [], lengan = [];
  for (const s of [-1, 1]) {
    const k = grup(g, 0.14 * s, 0.62, 0);
    pasang(k, new THREE.CapsuleGeometry(0.11, 0.34, 4, 12), celana, 0, -0.26, 0);
    kotak(k, 0.2, 0.12, 0.32, 0x2b2f33, 0, -0.55, 0.05, 0.05);
    kaki.push(k);
  }
  const badan = grup(g, 0, 0.62, 0);
  pasang(badan, new THREE.CapsuleGeometry(0.29, 0.36, 6, 20), jas ?? baju, 0, 0.32, 0).scale.z = 0.82;
  if (jas) {
    kotak(badan, 0.18, 0.42, 0.06, baju, 0, 0.4, 0.22, 0.03);
    tabung(badan, 0.29, 0.34, 0.34, jas, 0, 0, 0).scale.z = 0.82;
  }
  for (const s of [-1, 1]) {
    const l = grup(badan, 0.35 * s, 0.55, 0);
    l.rotation.z = 0.14 * s;
    pasang(l, new THREE.CapsuleGeometry(0.085, 0.36, 4, 12), jas ?? baju, 0, -0.2, 0);
    bola(l, 0.09, kulit, 0, -0.45, 0);
    lengan.push(l);
  }
  const kepala = grup(badan, 0, 0.98, 0);
  bola(kepala, 0.31, kulit, 0, 0, 0);
  for (const s of [-1, 1]) {
    bola(kepala, 0.035, 0x1b1b1b, 0.11 * s, 0.02, 0.29);
    if (kacamata) pasang(kepala, new THREE.TorusGeometry(0.075, 0.012, 8, 24), 0x22282c, 0.11 * s, 0.02, 0.31);
  }
  pasang(kepala, new THREE.TorusGeometry(0.07, 0.012, 6, 16, Math.PI), 0x7a3b2c, 0, -0.08, 0.285).rotation.z = Math.PI;
  if (jilbab) {
    const kain = bahan(jilbab).clone();
    kain.side = THREE.DoubleSide; kain.userData.sendiri = true;
    pasang(kepala, new THREE.SphereGeometry(0.36, 28, 20, 0, Math.PI * 2, 0, Math.PI * 0.62), kain, 0, 0.02, -0.03).rotation.x = -1.1;
    tabung(kepala, 0.27, 0.42, 0.34, jilbab, 0, -0.36, -0.02).scale.z = 0.85;
  } else {
    pasang(kepala, new THREE.SphereGeometry(0.335, 28, 18, 0, Math.PI * 2, 0, Math.PI * 0.5), rambut, 0, 0.03, -0.03).rotation.x = -0.35;
    if (panjang) pasang(kepala, new THREE.CapsuleGeometry(0.24, 0.3, 4, 14), rambut, 0, -0.2, -0.17).scale.z = 0.55;
  }
  if (stetoskop) {
    pasang(badan, new THREE.TorusGeometry(0.2, 0.02, 8, 24, Math.PI), 0x2b3a44, 0, 0.58, 0.2).rotation.z = Math.PI;
    tabung(badan, 0.045, 0.045, 0.03, 0xb9c4c9, 0.02, 0.36, 0.27).rotation.x = Math.PI / 2;
  }
  if (ransel) kotak(badan, 0.42, 0.5, 0.22, ransel, 0, 0.34, -0.33, 0.09);
  return { g, badan, kepala, kaki, lengan, fase: Math.random() * 6 };
}
// Penampilan acak untuk mahasiswa simulasi; sebagian memakai jas almamater.
function rupaMahasiswa(jk) {
  const pilih = a => a[Math.floor(Math.random() * a.length)], mungkin = p => Math.random() < p, jilbab = jk === "F" && mungkin(0.5);
  return {
    kulit: pilih([0xc98d63, 0xb87a50, 0xd9a57c, 0xa9683f, 0xe0b48f]),
    baju: pilih([0xf0b429, 0xe4685a, 0x34507a, 0x7fa37a, 0x9a86c4, 0x8a9299, 0x2b8c94, 0xf1efe8, 0xe39bb0]),
    celana: pilih([0x33424a, 0x3d5a80, 0x5b4a3a, 0x24292e, 0x7d8791]),
    jas: mungkin(0.2) ? 0x8d2230 : undefined,
    rambut: pilih([0x1d1512, 0x2a1d18, 0x3a2a20]), panjang: jk === "F",
    jilbab: jilbab ? pilih([0x3d6b8e, 0x8d5b74, 0x5d6b4f, 0xd8c3a5, 0x2f3e46, 0xb5838d]) : undefined,
    kacamata: mungkin(0.3), ransel: mungkin(0.85) ? pilih([0xd1495b, 0x2f3e46, 0x3a7ca5, 0xe0a020, 0x6b705c]) : undefined,
  };
}
// gaya: diam, kerja (tangan di meja), bicara, pegang (membawa kartu pasien)
function gerakkan(o, gaya, t, dt, jalan = 0) {
  const p = t + o.fase, hidup = tenang.matches ? 0 : 1;
  let a = 0.05, b = 0.05;
  if (gaya === "kerja") { a = -1.15 + 0.16 * Math.sin(p * 11) * hidup; b = -1.15 + 0.16 * Math.cos(p * 12) * hidup; }
  if (gaya === "bicara") { a = -1.35 + 0.28 * Math.sin(p * 4.2) * hidup; b = -0.25; }
  if (gaya === "pegang") a = b = -1.05;
  if (jalan) {
    const s = Math.sin(t * 10) * 0.6;
    o.kaki[0].rotation.x = s; o.kaki[1].rotation.x = -s;
    if (gaya !== "pegang") { a = -s; b = s; }
  } else o.kaki.forEach(k => { k.rotation.x = susul(k.rotation.x, 0, 12, dt); });
  o.lengan[0].rotation.x = susul(o.lengan[0].rotation.x, a, 12, dt);
  o.lengan[1].rotation.x = susul(o.lengan[1].rotation.x, b, 12, dt);
  o.badan.position.y = 0.62 + hidup * (jalan ? Math.abs(Math.sin(t * 10)) * 0.05 : Math.sin(p * 1.8) * 0.008);
  o.kepala.rotation.x = susul(o.kepala.rotation.x, gaya === "kerja" ? 0.22 : 0, 6, dt);
  o.kepala.rotation.z = hidup * (gaya === "bicara" ? Math.sin(p * 3) * 0.06 : Math.sin(p * 0.7) * 0.03);
}

/* ---------- gedung ---------- */
function bangunGedung(dunia) {
  const lantai = pasang(dunia, new THREE.BoxGeometry(23, 0.3, 13.4), 0xe8ebe3, 0, -0.15, 0.6);
  lantai.castShadow = false;
  const petak = new THREE.GridHelper(23, 23, 0xd3d9d0, 0xd9ded6);
  petak.scale.z = 13.4 / 23; petak.position.set(0, 0.004, 0.6); petak.material.transparent = true; dunia.add(petak);
  // dinding krem dengan lis hijau, gaya puskesmas
  const dinding = (w, d, x, z) => {
    kotak(dunia, w, 1.15, d, 0x3aa583, x, 0.575, z, 0.02);
    kotak(dunia, w, 1.5, d, 0xf3efdb, x, 1.9, z, 0.02);
    kotak(dunia, w + 0.02, 0.09, d + 0.05, 0xffffff, x, 1.17, z, 0.02);
  };
  dinding(20.2, 0.22, -1.4, -6);
  dinding(0.22, 3.9, -11.5, -4.1);
  dinding(0.22, 5.6, -11.5, 4.5);
  kotak(dunia, 1.3, 0.02, 2.2, 0x7b8f86, -10.7, 0.015, -0.9, 0.01);  // keset di pintu masuk
  pasang(dunia, new THREE.BoxGeometry(28, 0.3, 3.86), 0xd3dbd1, -25.5, -0.155, -0.22).castShadow = false;  // jalan masuk
  for (let i = 0; i < 4; i++) {  // titik antre
    const [x, z] = tempatAntre(i), titik = pasang(dunia, new THREE.CircleGeometry(0.38, 28), 0x9fc3dc, x, 0.006, z);
    titik.rotation.x = -Math.PI / 2; titik.castShadow = false;
  }
  for (const x of [-5.7, -1.1, 3.6]) {  // jendela
    kotak(dunia, 1.7, 1, 0.1, 0xffffff, x, 1.95, -5.9, 0.03);
    kotak(dunia, 1.5, 0.8, 0.12, 0xa9d6e8, x, 1.95, -5.88, 0.02);
    kotak(dunia, 0.05, 0.8, 0.14, 0xffffff, x, 1.95, -5.87, 0.01);
  }
  const salib = grup(dunia, -8, 2.05, -5.84);
  kotak(salib, 0.62, 0.2, 0.06, HIJAU, 0, 0, 0, 0.02); kotak(salib, 0.2, 0.62, 0.06, HIJAU, 0, 0, 0, 0.02);
  for (const [x, z] of [[-10.7, -5.2], [-10.7, 6.5], [10.6, 6.4]]) {  // tanaman
    tabung(dunia, 0.3, 0.22, 0.45, 0xb9683f, x, 0.22, z);
    for (let i = 0; i < 6; i++) {
      pasang(dunia, new THREE.SphereGeometry(0.26, 12, 10), i % 2 ? 0x2f8a52 : 0x47a566,
             x + Math.cos(i * 1.05) * 0.2, 0.72 + (i % 3) * 0.16, z + Math.sin(i * 1.05) * 0.2).scale.set(0.8, 1.25, 0.8);
    }
  }
  for (let i = 0; i < 4; i++) {  // kursi tunggu
    const k = grup(dunia, -10.85, 0, 1.7 + i * 0.75);
    kotak(k, 0.55, 0.08, 0.6, BIRU, 0, 0.45, 0); kotak(k, 0.08, 0.55, 0.6, BIRU, -0.27, 0.75, 0);
    tabung(k, 0.03, 0.03, 0.45, 0x8d979b, 0, 0.22, 0);
  }
  return petak;
}

// Kurva lewat titik-titik [x, z] dengan sudut membulat; dipakai untuk pita lantai dan langkah orang.
function buatJalur(titik) {
  const p = titik.map(([x, z]) => new THREE.Vector3(x, 0, z)), jalur = new THREE.CurvePath();
  let dari = p[0];
  for (let i = 1; i < p.length - 1; i++) {
    const mundur = p[i].distanceTo(p[i - 1]), maju = p[i].distanceTo(p[i + 1]), r = Math.min(0.6, mundur / 2, maju / 2);
    const a = p[i].clone().lerp(p[i - 1], r / mundur), b = p[i].clone().lerp(p[i + 1], r / maju);
    jalur.add(new THREE.LineCurve3(dari, a));
    jalur.add(new THREE.QuadraticBezierCurve3(a, p[i], b));
    dari = b;
  }
  jalur.add(new THREE.LineCurve3(dari, p.at(-1)));
  return jalur;
}
function buatGaris(dunia, [warna, ...titik]) {
  const jalur = buatJalur(titik);
  const panjang = jalur.getLength(), n = Math.ceil(panjang * 8), v = [], idx = [];
  for (let i = 0; i <= n; i++) {
    const c = jalur.getPointAt(i / n), s = jalur.getTangentAt(i / n);
    v.push(c.x + s.z * 0.08, 0, c.z - s.x * 0.08, c.x - s.z * 0.08, 0, c.z + s.x * 0.08);
    if (i < n) { const j = i * 2; idx.push(j, j + 2, j + 1, j + 1, j + 2, j + 3); }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(v, 3));
  geo.setIndex(idx);
  const mat = new THREE.MeshBasicMaterial({ color: REDUP, side: THREE.DoubleSide });
  const m = new THREE.Mesh(geo, mat);
  dunia.add(m);
  const nyala = ya => { mat.color.setHex(ya ? warna : REDUP); m.position.y = ya ? 0.02 : 0.012; };
  nyala(false);
  return { jalur, panjang, nyala };
}

/* ---------- meja tiap petugas: kerja() saat agen mulai, hasil(ev) saat selesai, tiap(t, dt) tiap bingkai ---------- */
function meja(g, lebar = 2.2) {
  kotak(g, lebar, 0.8, 0.66, 0xd8b684, 0, 0.4, 0);
  kotak(g, lebar + 0.14, 0.08, 0.8, 0xfbfaf5, 0, 0.84, 0);
}
const ALAT = {
  guard(g) {  // pos di pintu masuk dengan lampu: hijau boleh masuk, kuning ditolak
    kotak(g, 0.8, 0.95, 0.5, 0x2c4a63, 0, 0.475, 0, 0.05); kotak(g, 0.92, 0.07, 0.62, 0xfbfaf5, 0, 0.98, 0, 0.02);
    const mat = new THREE.MeshStandardMaterial({ color: REDUP, emissive: 0x000000, roughness: 0.4 });
    tabung(g, 0.03, 0.03, 0.2, 0x8d979b, 0.27, 1.1, 0); pasang(g, new THREE.SphereGeometry(0.1, 20, 14), mat, 0.27, 1.27, 0);
    const lampu = (warna, cahaya) => { mat.color.setHex(warna); mat.emissive.setHex(cahaya); };
    const padam = () => lampu(REDUP, 0x000000);
    return { reset: padam, kerja: padam, hasil(ev) { const w = NADA[ev.nada]; lampu(w, w); } };
  },
  intake(g) {
    meja(g);
    kotak(g, 0.62, 0.42, 0.05, 0x2d3a40, 0.72, 1.2, 0.05, 0.03); tabung(g, 0.03, 0.03, 0.16, 0x8d979b, 0.72, 0.94, 0.05);
    for (let i = 0; i < 4; i++) kotak(g, 0.36, 0.03, 0.46, i % 2 ? 0xffffff : 0xf3d98b, -0.72, 0.9 + i * 0.032, 0, 0.005);
    return {};
  },
  ask_user(g) {
    meja(g, 1.5);
    const tanda = kanvas(128, 128, c => {
      c.fillStyle = "#2f7fc1"; c.beginPath(); c.arc(64, 64, 58, 0, 7); c.fill();
      c.fillStyle = "#fff"; c.font = "bold 86px Segoe UI, sans-serif"; c.textAlign = "center"; c.textBaseline = "middle"; c.fillText("?", 64, 68);
    });
    tanda.lukis();
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tanda.tekstur }));
    s.scale.setScalar(0.5); g.add(s);
    const tutup = () => { s.visible = false; };
    return { reset: tutup, hasil: tutup, kerja() { s.visible = true; },
             tiap(t) { s.position.set(1, 1.5 + (tenang.matches ? 0 : Math.sin(t * 3) * 0.06), 0.2); } };
  },
  triage(g) {
    meja(g);
    let warna = "#4ee0a8", aktif = false;
    const ekg = kanvas(192, 112, (c, t) => {
      c.fillStyle = "#0d1f1a"; c.fillRect(0, 0, 192, 112);
      c.strokeStyle = warna; c.lineWidth = 4; c.beginPath();
      for (let x = 0; x <= 192; x += 2) {
        const f = (x / 96 + t * 0.9) % 1;
        const y = !aktif ? 0 : f < 0.1 ? Math.sin(f * 31) * 6 : f > 0.2 && f < 0.26 ? -38 : f >= 0.26 && f < 0.32 ? 22 : f > 0.5 && f < 0.64 ? -Math.sin((f - 0.5) * 22) * 9 : 0;
        c.lineTo(x, 62 + y);
      }
      c.stroke();
    });
    kotak(g, 0.92, 0.6, 0.12, 0xeef2f0, 0.62, 1.22, 0, 0.05); tabung(g, 0.05, 0.08, 0.08, 0x8d979b, 0.62, 0.9, 0);
    pasang(g, new THREE.PlaneGeometry(0.78, 0.46), layar(ekg.tekstur), 0.62, 1.22, 0.065).castShadow = false;
    kotak(g, 0.3, 0.16, 0.24, BIRU, -0.7, 0.96, 0.05);  // tensimeter
    return { reset() { warna = "#4ee0a8"; aktif = false; ekg.lukis(0); }, kerja() { aktif = true; },
             hasil(ev) { if (ev.nada === "bahaya") warna = "#ff5d57"; }, tiap(t) { if (aktif) ekg.lukis(tenang.matches ? 0 : t); } };
  },
  emergency_response(g) {
    kotak(g, 2.1, 0.16, 0.86, 0xffffff, -0.1, 0.72, 0.1, 0.06); kotak(g, 2.2, 0.08, 0.92, 0x9fb0b5, -0.1, 0.6, 0.1);
    kotak(g, 0.46, 0.12, 0.62, 0xbfe0ee, -0.84, 0.85, 0.1, 0.06); kotak(g, 1, 0.05, 0.9, MERAH, 0.4, 0.82, 0.1, 0.03);
    for (const x of [-0.95, 0.75]) for (const z of [-0.2, 0.4]) tabung(g, 0.03, 0.03, 0.56, 0x8d979b, x, 0.28, z);
    const a = grup(g, 3.6, 0, 0.5);  // ambulans di luar gedung, menghadap jalan keluar
    a.rotation.y = Math.PI / 2;
    kotak(a, 0.05, 0.17, 0.56, MERAH, -0.76, 1.3, -0.35, 0.01); kotak(a, 0.05, 0.56, 0.17, MERAH, -0.76, 1.3, -0.35, 0.01);
    kotak(a, 1.5, 1.3, 2.1, 0xffffff, 0, 1, -0.35, 0.12); kotak(a, 1.46, 0.85, 0.9, 0xffffff, 0, 0.75, 0.95, 0.14);
    kotak(a, 1.3, 0.42, 0.1, 0x35505c, 0, 1.36, 0.86, 0.04).rotation.x = -0.5; kotak(a, 1.53, 0.16, 2.14, MERAH, 0, 0.85, -0.35, 0.02);
    kotak(a, 0.5, 0.16, 0.05, MERAH, 0, 0.75, 1.41, 0.01); kotak(a, 0.16, 0.5, 0.05, MERAH, 0, 0.75, 1.41, 0.01);
    for (const x of [-0.7, 0.7]) for (const z of [-0.9, 0.85]) tabung(a, 0.28, 0.28, 0.2, 0x2b2f33, x, 0.28, z).rotation.z = Math.PI / 2;
    const lampu = [-0.35, 0.35].map(x => {
      const m = new THREE.MeshStandardMaterial({ color: x < 0 ? MERAH : BIRU, emissive: x < 0 ? 0xff2a22 : 0x2a6cff, emissiveIntensity: 0 });
      pasang(a, new RoundedBoxGeometry(0.5, 0.16, 0.24, 2, 0.05), m, x, 1.74, 0.45);
      return m;
    });
    const sinar = new THREE.PointLight(0xff3b30, 0, 14, 1.4);
    sinar.position.set(2.4, 2.6, 1.4); g.add(sinar);
    let siaga = false, berangkat = null;
    return { reset() { siaga = false; }, kerja() { siaga = true; },
             berangkat() { berangkat = performance.now(); },  // membawa pasien simulasi, lalu mundur lagi ke tempatnya
             tiap(t) {
               const d = berangkat === null ? 0 : (performance.now() - berangkat) / 1000, nyala = siaga || berangkat !== null;
               a.position.x = 3.6 + (tenang.matches ? 0 : 17 * (lembut(jepit(d / 2)) - lembut(jepit((d - 4) / 2.5))));
               if (d > 6.5) berangkat = null;
               const k = tenang.matches ? 0.5 : (Math.sin(t * 6) + 1) / 2;  // sekitar 1 Hz, aman untuk yang peka kilat
               lampu[0].emissiveIntensity = nyala ? k * 2.4 : 0; lampu[1].emissiveIntensity = nyala ? (1 - k) * 2.4 : 0;
               sinar.intensity = nyala ? k * 45 : 0;
             } };
  },
  classifier(g) {
    meja(g);
    kotak(g, 1.2, 0.05, 0.5, 0x2d3a40, -0.35, 0.9, 0.06, 0.02);
    const batang = [HIJAU, 0x5ab8d6, 0xb58bd8].map((warna, i) =>
      ({ m: kotak(g, 0.26, 1, 0.26, warna, -0.71 + i * 0.36, 0, 0.06, 0.03), tinggi: 0.03, tuju: 0.03 }));
    for (let i = 0; i < 3; i++) tabung(g, 0.05, 0.05, 0.3, [0xe2574f, 0x5ab8d6, 0xe9b949][i], 0.6 + i * 0.17, 1.06, 0.05);
    kotak(g, 0.6, 0.07, 0.22, 0xffffff, 0.77, 0.94, 0.05, 0.02);
    let sibuk = false;
    return { reset() { sibuk = false; batang.forEach(b => { b.tuju = 0.03; }); }, kerja() { sibuk = true; },
             hasil(ev) {  // tinggi batang = peluang tiga teratas dari model
               sibuk = false;
               const p = [...(ev.catatan[0]?.nilai ?? "").matchAll(/(\d+)%/g)].map(x => x[1] / 100);
               batang.forEach((b, i) => { b.tuju = 0.03 + (p[i] ?? 0) * 1.2; });
             },
             tiap(t, dt) {
               batang.forEach((b, i) => {
                 b.tinggi = susul(b.tinggi, sibuk ? 0.4 + (tenang.matches ? 0 : 0.3 * Math.sin(t * (5 + i * 1.7) + i)) : b.tuju, 7, dt);
                 b.m.scale.y = b.tinggi; b.m.position.y = 0.925 + b.tinggi / 2;
               });
             } };
  },
  health_info(g) {
    meja(g);
    const buku = grup(g, -0.6, 1, 0.05);
    for (const s of [-1, 1]) {
      kotak(buku, 0.4, 0.05, 0.52, 0xffffff, 0.19 * s, 0, 0, 0.01).rotation.z = 0.28 * s;
      kotak(buku, 0.42, 0.02, 0.56, HIJAU, 0.19 * s, -0.04, 0, 0.005).rotation.z = 0.28 * s;
    }
    const lembar = kotak(buku, 0.38, 0.015, 0.5, 0xf7f3e2, 0, 0.04, 0, 0.004);
    lembar.geometry.translate(0.19, 0, 0);
    // halaman pedoman yang benar-benar diambil RAG, dengan nomornya
    const halaman = [...Array(5)].map((_, i) => {
      const k = kanvas(160, 200, (c, no) => {
        c.fillStyle = "#fffdf4"; c.fillRect(0, 0, 160, 200); c.fillStyle = "#1f9a73"; c.fillRect(0, 0, 160, 18);
        c.fillStyle = "#14251f"; c.textAlign = "center"; c.font = "26px Segoe UI, sans-serif"; c.fillText("hal.", 80, 72);
        c.font = "bold 54px Segoe UI, sans-serif"; c.fillText(no, 80, 126);
        c.fillStyle = "#cfd8d2"; for (let y = 148; y < 190; y += 14) c.fillRect(22, y, 116, 5);
      });
      const mat = layar(k.tekstur);
      mat.side = THREE.DoubleSide;
      const m = pasang(g, new THREE.PlaneGeometry(0.5, 0.62), mat);
      m.castShadow = false;
      return { k, m, muncul: 0, ada: false, i };
    });
    let sibuk = false, jumlah = 0;
    const simpan = () => halaman.forEach(h => { h.ada = false; });
    return { reset() { sibuk = false; simpan(); }, kerja() { sibuk = true; simpan(); },
             hasil(ev) {
               sibuk = false;
               const no = ((ev.catatan.find(c => c.kunci === "pedoman")?.nilai ?? "").replace(/\+.*/, "").match(/\d+/g) ?? []).slice(0, 5);
               jumlah = no.length;
               no.forEach((n, i) => { halaman[i].k.lukis(n); halaman[i].ada = true; });
             },
             tiap(t, dt) {
               buku.position.y = susul(buku.position.y, sibuk ? 1.22 : 1, 5, dt);
               lembar.rotation.z = sibuk && !tenang.matches ? lembut(t * 1.6 % 1) * Math.PI : 0.28;
               halaman.forEach(h => {
                 h.muncul = susul(h.muncul, h.ada ? 1 : 0, 5 - h.i * 0.6, dt);
                 h.m.visible = h.muncul > 0.02; h.m.scale.setScalar(Math.max(h.muncul, 0.001));
                 h.m.position.set(-0.6 * (1 - h.muncul) + (h.i - (jumlah - 1) / 2) * 0.56 * h.muncul, 1.05 + 0.2 * h.muncul, 0.44);
               });
             } };
  },
  medication(g) {
    meja(g);
    const rak = grup(g, 0, 0, -1.75);
    kotak(rak, 2.3, 1.9, 0.1, 0xd8b684, 0, 0.95, -0.2);
    for (let y = 0; y < 4; y++) kotak(rak, 2.3, 0.06, 0.4, 0xfbfaf5, 0, 0.3 + y * 0.5, 0);
    const obat = new THREE.InstancedMesh(new THREE.BoxGeometry(0.17, 0.24, 0.18), new THREE.MeshStandardMaterial({ roughness: 0.7 }), 30);
    const warna = [0x4fae7d, 0x4b93d1, 0xffffff, 0xe9b949, 0xe9e3d3], mm = new THREE.Matrix4();
    for (let i = 0; i < 30; i++) {
      obat.setMatrixAt(i, mm.makeTranslation(-0.98 + (i % 10) * 0.218, 0.45 + Math.floor(i / 10) * 0.5, 0.02));
      obat.setColorAt(i, new THREE.Color(warna[(i * 7) % 5]));
    }
    rak.add(obat);
    const pilihan = [...Array(4)].map((_, i) => {  // satu kotak untuk tiap zat aktif yang disebut
      const k = grup(g, -0.75 + i * 0.5, 0, 0.12);
      kotak(k, 0.36, 0.26, 0.2, i % 2 ? BIRU : HIJAU, 0, 0, 0, 0.02); kotak(k, 0.37, 0.09, 0.21, 0xffffff, 0, 0, 0, 0.01);
      return { k, ada: false, y: 2 };
    });
    const simpan = () => pilihan.forEach(p => { p.ada = false; });
    return { reset: simpan, kerja: simpan,
             hasil(ev) {
               const n = ev.nada === "baik" ? ev.ringkas.split(",").length : 0;
               pilihan.forEach((p, i) => { p.ada = i < n; p.y = 1.9 + i * 0.3; });
             },
             tiap(t, dt) { pilihan.forEach(p => { p.k.visible = p.ada; p.y = susul(p.y, 1.02, 6, dt); p.k.position.y = p.y; }); } };
  },
  reviewer(g) {
    meja(g);
    kotak(g, 0.5, 0.03, 0.62, 0xffffff, -0.45, 0.9, 0.02, 0.005);
    const cap = grup(g, -0.45, 0.97, 0.02);
    tabung(cap, 0.13, 0.13, 0.08, 0x7a3b2c, 0, 0, 0); tabung(cap, 0.04, 0.05, 0.2, 0x7a3b2c, 0, 0.13, 0); bola(cap, 0.075, 0x7a3b2c, 0, 0.26, 0);
    const putusan = kanvas(128, 128, (c, lolos) => {
      c.fillStyle = lolos ? "#1f9a73" : "#d08a10"; c.beginPath(); c.arc(64, 64, 58, 0, 7); c.fill();
      c.strokeStyle = "#fff"; c.lineWidth = 13; c.lineCap = c.lineJoin = "round"; c.beginPath();
      if (lolos) { c.moveTo(36, 66); c.lineTo(57, 86); c.lineTo(93, 44); }
      else { c.arc(64, 64, 27, 0.6, 5.4); c.moveTo(82, 28); c.lineTo(84, 48); c.lineTo(64, 50); }
      c.stroke();
    });
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: putusan.tekstur }));
    s.position.set(0.55, 1.35, 0.2); g.add(s);
    let sibuk = false, besar = 0, tuju = 0;
    return { reset() { sibuk = false; tuju = 0; }, kerja() { sibuk = true; tuju = 0; },
             hasil(ev) { sibuk = false; putusan.lukis(ev.nada === "baik"); tuju = 0.6; },
             tiap(t, dt) {
               cap.position.y = sibuk && !tenang.matches ? 0.97 + Math.abs(Math.sin(t * 4)) * 0.35 : 0.97;
               besar = susul(besar, tuju, 9, dt); s.visible = besar > 0.02; s.scale.setScalar(Math.max(besar, 0.001));
             } };
  },
  report_writer(g) {
    meja(g);
    kotak(g, 0.8, 0.36, 0.5, 0x3c4a50, 0.5, 1.06, 0, 0.06); kotak(g, 0.64, 0.04, 0.1, 0x10171a, 0.5, 1.08, 0.24, 0.01);
    const kertas = kotak(g, 0.5, 0.015, 0.62, 0xffffff, 0.5, 1.07, 0, 0.004);
    let keluar = 0, tuju = 0;
    return { reset() { tuju = keluar = 0; }, kerja() { tuju = 0.5; }, hasil() { tuju = 1; },
             tiap(t, dt) { keluar = susul(keluar, tuju, 4, dt); kertas.position.z = keluar * 0.5; kertas.visible = keluar > 0.02; } };
  },
};
const SERAGAM = {
  guard: { baju: 0xf3f5f6, celana: 0x22303c, rambut: 0x22303c, kulit: 0xb87a50 },
  intake: { baju: 0x1b9aa0 },
  ask_user: { baju: 0x8cc6e0, jilbab: 0x3d7ea6, kulit: 0xd9a57c },
  triage: { baju: 0x2c5f9e, celana: 0x2c5f9e, stetoskop: true, kulit: 0xb87a50 },
  emergency_response: { baju: 0xe2622f, celana: 0x2d3a40, rambut: 0x1d1512 },
  classifier: { jas: 0xffffff, baju: 0x8e6bb8, kacamata: true, kulit: 0xd9a57c },
  health_info: { jas: 0xffffff, baju: 0x3a7fb5, stetoskop: true },
  medication: { jas: 0xffffff, baju: 0x3aa583, jilbab: 0x2e8b68, kulit: 0xd9a57c },
  reviewer: { jas: 0x2f4858, baju: 0xffffff, rambut: 0xa9adb0, kacamata: true },
  report_writer: { baju: 0xd9822b, kulit: 0xb87a50 },
};

/* ---------- panggung ---------- */
function buat() {
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  const kanvas3d = renderer.domElement;
  kanvas3d.setAttribute("aria-hidden", "true");
  panggung.prepend(kanvas3d);

  const dunia = new THREE.Scene(), kamera = new THREE.PerspectiveCamera(32, 1, 0.5, 200);
  const langit = new THREE.HemisphereLight(), matahari = new THREE.DirectionalLight();
  matahari.position.set(7, 15, 10); matahari.castShadow = true;
  matahari.shadow.mapSize.set(2048, 2048); matahari.shadow.bias = -0.0006; matahari.shadow.normalBias = 0.03;
  Object.assign(matahari.shadow.camera, { left: -15, right: 15, top: 12, bottom: -12, far: 50 });
  dunia.add(langit, matahari);
  function suasana() {  // siang atau malam mengikuti tema
    const m = gelap.matches;
    dunia.background = new THREE.Color(m ? 0x14211d : 0xcfe4dd);
    langit.color.setHex(m ? 0x9fc4d8 : 0xffffff); langit.groundColor.setHex(m ? 0x24382f : 0xc9d6c9); langit.intensity = m ? 0.95 : 1.9;
    matahari.color.setHex(m ? 0xffd9a0 : 0xfff3dd); matahari.intensity = m ? 1.35 : 2;
    petak.material.opacity = m ? 0.12 : 1;
  }
  const petak = bangunGedung(dunia);
  suasana();
  gelap.addEventListener("change", suasana);

  const garis = Object.fromEntries(Object.entries(GARIS).map(([k, v]) => [k, buatGaris(dunia, v)]));

  const pos = {};
  for (const [id, [nama, peran, x, z]] of Object.entries(PETUGAS)) {
    const g = grup(dunia, x, 0, z), o = orang(g, SERAGAM[id]);
    o.g.position.z = -0.85;
    const cincin = pasang(dunia, new THREE.RingGeometry(0.5, 0.64, 40), new THREE.MeshBasicMaterial({ color: REDUP }), x, 0.03, z + 1.7);
    cincin.rotation.x = -Math.PI / 2; cincin.castShadow = false;
    const papan = document.createElement("div");
    papan.className = "papan";
    papan.innerHTML = `<div class="ucap" hidden></div><div class="plat"><b>${nama}</b><span>${peran}</span></div>`;
    panggung.append(papan);
    pos[id] = { g, o, cincin, papan, ucap: papan.firstChild, alat: ALAT[id](g), gaya: "diam",
                kepala: new THREE.Vector3(x, 2.15, z - 0.85), berdiri: new THREE.Vector3(x, 0, z + 1.7) };
  }

  const tokoh = new Set();  // semua yang bisa berjalan: pasien yang dilayani, yang antre, dan yang sedang pulang
  function tambah(rupa, [x, z]) {
    const o = orang(dunia, rupa), kartu = grup(o.badan, 0, 0.3, 0.46), m = { o, kartu, langkah: null, arah: Math.PI / 2 };
    kartu.rotation.x = -0.5; kartu.visible = false;
    kotak(kartu, 0.42, 0.54, 0.03, 0x8a5a35, 0, 0, 0, 0.02); kotak(kartu, 0.36, 0.46, 0.02, 0xffffff, 0, -0.01, -0.02, 0.005);
    kotak(kartu, 0.14, 0.06, 0.06, 0x9fb0b5, 0, 0.26, 0, 0.01);
    o.g.position.set(x, 0, z); o.g.rotation.y = m.arah;
    tokoh.add(m);
    return m;
  }
  function hapus(m) {  // bebaskan juga memori GPU-nya, karena simulasi bisa berjalan lama
    tokoh.delete(m); dunia.remove(m.o.g);
    m.o.g.traverse(b => { b.geometry?.dispose(); if (b.material?.userData.sendiri) b.material.dispose(); });
  }
  const pintu = [-11.4, -0.9], bawaan = tambah({ baju: 0xf0b429, celana: 0x3d5a80, ransel: 0xd1495b }, pintu);
  const pulang = Object.fromEntries(Object.entries(PULANG).map(([k, v]) => [k, buatJalur(v)]));
  const ucapPasien = document.createElement("div"), tandaNama = document.createElement("div");
  tandaNama.className = "nama-pasien"; tandaNama.hidden = true;
  panggung.append(tandaNama, ucapPasien);

  let aktif = bawaan, di = null, menunggu = false, ikuti = true, geser = { x: 0, y: 0 }, laju = 1;
  let ramai = false;  // simulasi: mahasiswa datang bergantian
  const antre = [], tuju = new THREE.Vector3(), lihat = new THREE.Vector3(0, 0, 0.4);
  let jarak = 30, yaw = 0, pitch = 0.72, langsung = true;

  const terlihat = () => panggung.offsetParent !== null && !document.hidden;
  function bicara(el, teks, kelas = "") {
    el.className = `ucap ${el === ucapPasien ? "pasien " : ""}${kelas}`;
    el.textContent = teks; el.hidden = !teks;
  }
  function status(id, kelas, warna, gaya) {
    const p = pos[id];
    p.papan.dataset.status = kelas; p.cincin.material.color.setHex(warna); p.gaya = gaya;
  }

  function jalan(m, jalur, lama, usai, rata = false) {  // mengembalikan lama perjalanan dalam ms sebelum dipercepat
    if (!terlihat() || tenang.matches) {
      m.langkah = null; m.o.g.position.copy(jalur.getPointAt(1));
      usai?.();
      return 0;
    }
    m.langkah = { jalur, t0: performance.now(), lama: lama / laju, usai, rata };
    return lama;
  }
  function berjalan(kunci, ke) {
    const g = garis[kunci];
    di = ke; menunggu = false;
    bicara(ucapPasien, "");
    if (!g || !aktif) return 0;
    g.nyala(true);
    if (!kunci.startsWith("masuk>")) return jalan(aktif, g.jalur, Math.min(2000, 520 + g.panjang * 130));
    const { x, z } = aktif.o.g.position, masuk = buatJalur([[x, z], [x + 0.01, z], [-10.2, -0.9]]);  // dari pintu atau dari antrean
    return jalan(aktif, masuk, 450 + masuk.getLength() * 180);
  }
  function majukanAntrean() {
    antre.forEach((m, i) => {
      const p = m.o.g.position, [x, z] = tempatAntre(i), jarak = Math.abs(p.x - x);
      if (jarak > 0.02) jalan(m, buatJalur([[p.x, p.z], [x, z]]), jarak * 300, null, true);
    });
  }
  function reset() {
    di = null; menunggu = false;
    for (const id in pos) { status(id, "", REDUP, "diam"); bicara(pos[id].ucap, ""); pos[id].alat.reset?.(); }
    for (const k in garis) garis[k].nyala(false);
    bicara(ucapPasien, "");
    if (ramai) return;  // pasien simulasi diatur panggil() dan pulang()
    aktif = bawaan; bawaan.langkah = null; bawaan.kartu.visible = false;
    bawaan.o.g.position.set(pintu[0], 0, pintu[1]); bawaan.o.g.rotation.y = Math.PI / 2;
  }
  function simulasi(ya) {
    ramai = ya; bawaan.o.g.visible = !ya; tandaNama.hidden = true;
    for (const m of [...tokoh]) if (m !== bawaan) hapus(m);
    antre.length = 0; aktif = null;
    reset();
  }

  /* ---------- kamera: mengikuti pasien, bisa digeser ---------- */
  function atur(dt) {
    const aspek = kamera.aspect, tv = Math.tan(THREE.MathUtils.degToRad(kamera.fov / 2));
    let j, y = geser.x, p = 0.72 + geser.y;
    if (ikuti && (di || ramai)) {  // di antara dua pasien simulasi, kamera diam di tempat terakhir
      const s = pos[di];
      if (aktif?.langkah) tuju.copy(aktif.o.g.position); else if (s) tuju.copy(s.berdiri).lerp(s.g.position, 0.6);
      tuju.y = 1.25; j = 3.6 / (tv * Math.min(1, aspek * 0.85)); y += 0.62; p -= 0.24;
    } else {
      tuju.set(ramai ? -2.5 : 0, 0, ramai ? -1 : 0.3); j = Math.max((ramai ? 14.8 : 12.6) / (tv * aspek), 6.9 / tv);  // antrean ikut terlihat
    }
    const l = langsung || tenang.matches ? 1e3 : 3.2;
    langsung = false;
    for (const s of ["x", "y", "z"]) lihat[s] = susul(lihat[s], tuju[s], l, dt);
    jarak = susul(jarak, j, l, dt); yaw = susul(yaw, y, l, dt); pitch = susul(pitch, THREE.MathUtils.clamp(p, 0.25, 1.35), l, dt);
    const datar = Math.cos(pitch) * jarak;
    kamera.position.set(lihat.x + Math.sin(yaw) * datar, lihat.y + Math.sin(pitch) * jarak, lihat.z + Math.cos(yaw) * datar);
    kamera.lookAt(lihat);
    kamera.updateMatrixWorld();
  }
  let pegang = null;
  kanvas3d.onpointerdown = e => { pegang = { x: e.clientX, y: e.clientY, gx: geser.x, gy: geser.y }; kanvas3d.setPointerCapture(e.pointerId); };
  kanvas3d.onpointermove = e => {
    if (!pegang) return;
    geser.x = THREE.MathUtils.clamp(pegang.gx - (e.clientX - pegang.x) * 0.006, -1.2, 1.2);
    geser.y = THREE.MathUtils.clamp(pegang.gy + (e.clientY - pegang.y) * 0.004, -0.4, 0.6);
  };
  kanvas3d.onpointerup = kanvas3d.onpointercancel = () => { pegang = null; };

  let lebar = 0, tinggi = 0;
  const v = new THREE.Vector3();
  function tempel(el, titik, samping, geserKiri = 0.5) {  // letakkan elemen HTML di atas titik 3D, tetap di dalam panggung
    v.copy(titik).project(kamera);
    const w = el.offsetWidth, h = el.offsetHeight, x = (v.x + 1) / 2 * lebar, y = (1 - v.y) / 2 * tinggi;
    const luar = v.z > 1 || x < -20 || x > lebar + 20 || y < 0 || y > tinggi + 40;
    el.style.visibility = luar ? "hidden" : "";
    if (luar) return;
    const kiri = Math.min(Math.max(samping ? x + 26 : x - w * geserKiri, 8), Math.max(8, lebar - w - 8));
    const atas = Math.min(Math.max(samping ? y - h / 2 : y - h, 8), tinggi - h - 8);
    el.style.transform = `translate(${Math.round(kiri)}px, ${Math.round(atas)}px)`;
  }
  new ResizeObserver(() => {
    lebar = panggung.clientWidth; tinggi = panggung.clientHeight;
    if (!lebar || !tinggi) return;
    renderer.setSize(lebar, tinggi);
    kamera.aspect = lebar / tinggi; kamera.updateProjectionMatrix();
    panggung.classList.toggle("sempit", lebar < 380);
    panggung.classList.toggle("sedang", lebar >= 380 && lebar < 700);
    langsung = true;
  }).observe(panggung);

  let lalu = performance.now();
  const mulut = new THREE.Vector3();
  renderer.setAnimationLoop(() => {
    const kini = performance.now(), dt = Math.min(0.05, (kini - lalu) / 1000), t = kini / 1000;
    lalu = kini;
    if (!terlihat() || !lebar) return;
    for (const m of tokoh) {
      const g = m.o.g, l = m.langkah;
      if (l) {
        const f = Math.min(1, (kini - l.t0) / l.lama), s = l.rata ? f : lembut(f), a = l.jalur.getTangentAt(s);
        g.position.copy(l.jalur.getPointAt(s));
        m.arah = Math.atan2(a.x, a.z);
        if (f >= 1) { m.langkah = null; l.usai?.(); }
      } else if (m === aktif && di) { g.position.copy(pos[di].berdiri); m.arah = Math.PI; }
      else m.arah = Math.PI / 2;
      const beda = m.arah - g.rotation.y;
      g.rotation.y += Math.atan2(Math.sin(beda), Math.cos(beda)) * (1 - Math.exp(-10 * dt));
      gerakkan(m.o, m.kartu.visible ? "pegang" : m === aktif && menunggu ? "bicara" : "diam", t, dt, l ? 1 : 0);
    }
    for (const id in pos) {
      const p = pos[id];
      gerakkan(p.o, p.gaya, t, dt);
      p.alat.tiap?.(t, dt);
      p.cincin.scale.setScalar(id === di && !aktif?.langkah && !tenang.matches ? 1 + Math.sin(t * 4) * 0.06 : 1);
    }
    atur(dt);
    renderer.render(dunia, kamera);
    for (const id in pos) { pos[id].papan.classList.toggle("di-sini", id === di); tempel(pos[id].papan, pos[id].kepala, false, id === "guard" ? 1.05 : 0.5); }  // satpam di pojok: papannya ke kiri supaya tidak menimpa "Tanya balik"
    if (!aktif) return;
    if (!ucapPasien.hidden) tempel(ucapPasien, mulut.copy(aktif.o.g.position).setY(1.5), true);
    if (!tandaNama.hidden) tempel(tandaNama, mulut.copy(aktif.o.g.position).setY(2.02), false);
  });

  reset();
  return {  // dipanggil Alur; pindah() dan keluhan() mengembalikan lama animasinya
    aktif: terlihat,
    reset,
    keluhan(teks) { const l = berjalan("masuk>guard", "guard"); bicara(ucapPasien, teks); return l; },
    jawab(teks) { menunggu = false; bicara(ucapPasien, teks); },
    pindah: (dari, ke) => berjalan(`${dari}>${ke}`, ke),
    kerja(id, teks) {
      di = id;
      for (const k in pos) if (k !== id) { bicara(pos[k].ucap, ""); pos[k].gaya = "diam"; }
      status(id, "jalan", HIJAU, "kerja"); bicara(pos[id].ucap, teks + "…", "pikir"); pos[id].alat.kerja?.();
    },
    info(id, teks) { bicara(pos[id].ucap, teks, "pikir"); },
    tunggu(id, teks) { menunggu = true; status(id, "tunggu", KUNING, "bicara"); bicara(pos[id].ucap, teks, "awas"); bicara(ucapPasien, ""); },
    selesai(ev) {
      status(ev.node, ev.nada, NADA[ev.nada], "bicara"); bicara(pos[ev.node].ucap, ev.ringkas, ev.nada); pos[ev.node].alat.hasil?.(ev);
      bicara(ucapPasien, "");
      if (ev.node === "intake" && aktif) aktif.kartu.visible = true;
    },
    galat() { menunggu = false; if (di) { status(di, "bahaya", MERAH, "diam"); bicara(pos[di].ucap, "Terjadi galat", "bahaya"); } },
    ikuti(ya) { ikuti = ya; geser = { x: 0, y: 0 }; },
    // simulasi: datang() menambah satu mahasiswa ke ujung antrean, panggil() memulai gilirannya, pulang() mengakhirinya
    simulasi,
    laju(kali) { laju = kali; },
    datang(jk) {
      if (!ramai) simulasi(true);
      const m = tambah(rupaMahasiswa(jk), [LUAR, -0.9]);
      antre.push(m); majukanAntrean();
      return m;
    },
    panggil(m, nama, jk) {
      if (!ramai) simulasi(true);
      aktif = tokoh.has(m) ? m : tambah(rupaMahasiswa(jk), tempatAntre(0));
      aktif.langkah = null;
      if (antre.includes(m)) antre.splice(antre.indexOf(m), 1);
      majukanAntrean();
      tandaNama.textContent = nama; tandaNama.hidden = false;
    },
    pulang(dari) {
      const m = aktif;
      aktif = di = null; tandaNama.hidden = true;
      bicara(ucapPasien, "");
      if (!m || !ramai) return;
      const naik = dari === "emergency_response", jalur = pulang[dari];
      jalan(m, jalur, naik ? 1000 : jalur.getLength() * 170, () => { hapus(m); if (naik) pos[dari].alat.berangkat(); }, !naik);
    },
  };
}

try {
  window.Klinik = buat();
} catch (e) {
  console.warn("Klinik 3D tidak bisa dibuka:", e);
  window.tanpa3D();
}
