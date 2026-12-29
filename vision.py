"""Lee la pantalla (solo capturas normales; no toca el proceso del juego)."""
import asyncio, ctypes, difflib, json, re, unicodedata
from ctypes import wintypes
from pathlib import Path
import cv2, mss, numpy as np
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter

DATOS = Path(__file__).parent / "datos"
W, H = 1600, 900                      # todas las coordenadas están en esta escala
TITULO = (40, 84, 310, 670)           # y0, y1, x0, x1: nombre del killer + EQUIPAMIENTO
PESTANA = (418, 450, 245, 480)        # INVENTARIO/VENTAJAS
CELDAS = [(x, y) for y, xs in ((526, (329, 432, 536, 639, 742)),
                               (604, (384, 487, 590, 693, 797)),
                               (682, (329, 432, 536, 639, 742))) for x in xs]
EQUIPADAS = [(x, 355) for x in (299, 441, 582, 722)]
BUSCADOR = (428, 458, 670, 830)
PAG_CENTRO, PAG_PASO, PAG_Y = 562.6, 26.65, (783, 797)
LADO, MARGEN = 90, 4                  # tamaño del ícono en pantalla y holgura de búsqueda
MIN_PUNTAJE, MIN_VENTAJA = 0.70, 0.15

user32 = ctypes.windll.user32


def normalizar(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in s if not unicodedata.combining(c)))


def ventana_juego():
    """(x, y, ancho, alto) de DBD si está en primer plano; si no, None."""
    h = user32.GetForegroundWindow()
    t = ctypes.create_unicode_buffer(200)
    user32.GetWindowTextW(h, t, 200)
    if normalizar(t.value) != "deadbydaylight":
        return None
    r, p = wintypes.RECT(), wintypes.POINT(0, 0)
    user32.GetClientRect(h, ctypes.byref(r))
    user32.ClientToScreen(h, ctypes.byref(p))
    return p.x, p.y, r.right, r.bottom


def _diamante(n, r):
    y, x = np.mgrid[:n, :n] - (n - 1) / 2
    return (abs(x) + abs(y) <= r).astype(np.float32)


class Vision:
    def __init__(self):
        self.killers = json.loads((DATOS / "killers.json").read_text("utf8"))
        self.nombres = {normalizar(v[i]): k for k, v in self.killers.items() for i in ("es", "en")}
        f = DATOS / "alias.json"
        self.alias = json.loads(f.read_text("utf8")) if f.exists() else {}
        motor = None
        for tag in ("es-ES", "es-MX"):
            motor = motor or OcrEngine.try_create_from_language(Language(tag))
        self.ocr = motor or OcrEngine.try_create_from_user_profile_languages()
        if not self.ocr:
            raise RuntimeError("Windows no tiene un idioma de OCR instalado")
        self.mascara = _diamante(LADO, LADO * 0.43)
        self.plantillas = {}
        for f in sorted((DATOS / "iconos").glob("*.png")):
            im = cv2.imdecode(np.fromfile(f, np.uint8), cv2.IMREAD_UNCHANGED)
            blanco = im[..., :3].min(2).astype(np.float32) * (im[..., 3] / 255.0)
            self.plantillas[f.stem] = self._vector(cv2.resize(blanco, (LADO, LADO), interpolation=cv2.INTER_AREA))

    def _vector(self, im):
        v = im[self.mascara > 0].astype(np.float32)
        v = v - v.mean()
        return v / (np.linalg.norm(v) + 1e-6)

    def capturar(self):
        """Captura la ventana de DBD solo si está en primer plano; si no, None."""
        z = ventana_juego()
        if not z or z[2] < 800 or abs(z[2] / z[3] - 16 / 9) > 0.03:
            return None
        with mss.mss() as s:
            return np.asarray(s.grab(dict(left=z[0], top=z[1], width=z[2], height=z[3])))[..., :3]

    def leer(self, img, zona):
        e = img.shape[1] / W
        y0, y1, x0, x1 = (round(v * e) for v in zona)
        rec = cv2.resize(img[y0:y1, x0:x1], None, fx=3 / e, fy=3 / e, interpolation=cv2.INTER_CUBIC)
        bgra = cv2.cvtColor(rec, cv2.COLOR_BGR2BGRA)
        w = DataWriter()
        w.write_bytes(bgra.tobytes())
        bmp = SoftwareBitmap.create_copy_from_buffer(w.detach_buffer(), BitmapPixelFormat.BGRA8,
                                                     bgra.shape[1], bgra.shape[0])

        async def f():
            return await self.ocr.recognize_async(bmp)
        return [l.text for l in asyncio.run(f()).lines]

    def killer(self, img):
        """(id del killer o None, título leído). Título None si no es la pantalla de equipamiento."""
        lineas = self.leer(img, TITULO)
        norm = [normalizar(l) for l in lineas]
        if len(norm) < 2 or not any(difflib.get_close_matches(l, ("equipamiento", "loadout"), 1, 0.75) for l in norm[1:]):
            return None, None
        if norm[0] in self.alias:
            return self.alias[norm[0]], lineas[0]
        m = difflib.get_close_matches(norm[0], self.nombres, 1, 0.85)
        return (self.nombres[m[0]] if m else None), lineas[0]

    def recordar(self, titulo, killer):
        """killer vacío = ignorar ese nombre (por ejemplo, un superviviente)."""
        self.alias[normalizar(titulo)] = killer
        (DATOS / "alias.json").write_text(json.dumps(self.alias, ensure_ascii=False, indent=1), "utf8")

    def en_ventajas(self, img):
        t = normalizar("".join(self.leer(img, PESTANA)))
        return "ventajas" in t or "perks" in t

    def pagina(self, img):
        """Número de la página marcada bajo el inventario, o None si no se distingue."""
        g = cv2.cvtColor(cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        franja = g[PAG_Y[0]:PAG_Y[1]]
        brillo = lambda x, r: float(np.median(franja[:, round(x) - r:round(x) + r + 1]))
        for n in range(14, 0, -1):        # la mayor cantidad de recuadros que calza
            xs = [PAG_CENTRO + (i - (n - 1) / 2) * PAG_PASO for i in range(n)]
            cajas = [brillo(x, 6) for x in xs]
            if all(c - max(brillo(x - PAG_PASO / 2, 1), brillo(x + PAG_PASO / 2, 1)) > 8 for c, x in zip(cajas, xs)):
                o = sorted(cajas)
                return cajas.index(o[-1]) + 1 if n > 1 and o[-1] - o[-2] > 15 else None
        return None

    def vista(self, img):
        """Estado de la pestaña VENTAJAS: equipadas, celdas y página (None si hay una búsqueda activa)."""
        r = [x[0] for x in self.perks(img, EQUIPADAS + CELDAS)]
        libre = normalizar("".join(self.leer(img, BUSCADOR))) in ("buscar", "search")
        return dict(equipadas=r[:4], celdas=r[4:], pagina=self.pagina(img) if libre else None)

    def perks(self, img, puntos=CELDAS):
        """Lista de (perk o None, puntaje, ventaja sobre la segunda) por celda."""
        g = cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA).min(2).astype(np.float32)
        # Una perk puede tener dos íconos (NOMBRE.png y NOMBRE__2.png) si el juego lo cambió.
        archivos = list(self.plantillas)
        claves = sorted({a.split("__")[0] for a in archivos})
        de = np.array([claves.index(a.split("__")[0]) for a in archivos])
        T = np.stack([self.plantillas[a] for a in archivos])
        res = []
        for cx, cy in puntos:
            mejor = np.full(len(claves), -1.0)
            for dy in range(-MARGEN, MARGEN + 1):
                for dx in range(-MARGEN, MARGEN + 1):
                    y, x = cy - LADO // 2 + dy, cx - LADO // 2 + dx
                    np.maximum.at(mejor, de, T @ self._vector(g[y:y + LADO, x:x + LADO]))
            o = np.argsort(-mejor)
            p, v = mejor[o[0]], mejor[o[0]] - mejor[o[1]]
            res.append((claves[o[0]] if p >= MIN_PUNTAJE and v >= MIN_VENTAJA else None, float(p), float(v), claves[o[0]]))
        return res
