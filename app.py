import ctypes, json, sys, traceback
from ctypes import wintypes
from html import escape
from pathlib import Path
from PyQt5.QtCore import QAbstractNativeEventFilter, QPoint, Qt, QThread, QUrl, pyqtSignal
from PyQt5.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap, QPolygon
from PyQt5.QtWidgets import (QApplication, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QMenu, QMessageBox, QPushButton, QScrollArea, QSystemTrayIcon, QVBoxLayout, QWidget)
from guia import Guia
from recomendador import Recomendador
from vision import DATOS, Vision, normalizar, ventana_juego

INVENTARIO = Path(__file__).parent / "inventario.json"
UBICACIONES = Path(__file__).parent / "ubicaciones.json"
CONFIG = Path(__file__).parent / "config.json"
TECLAS = {f"F{n}": 0x6F + n for n in range(1, 12)}      # F12 la reserva Windows
RAREZA = {"common": "#8a6a45", "uncommon": "#4f8a3c", "rare": "#3f6fb5", "veryrare": "#7a45a8",
          "visceral": "#c2255c", "none": "#555"}
ESTILO = """
QWidget{background:#15131a;color:#e8e4ee;font:10pt 'Segoe UI'}
QFrame#tarjeta{background:#201c28;border-radius:8px} QFrame#tarjeta QLabel{background:transparent}
QLabel#titulo{font:bold 15pt 'Segoe UI'} QLabel#nombre{font:bold 11pt 'Segoe UI'}
QLabel#gris{color:#a79fb5;font-size:9pt} QLabel#cambio{color:#f0b856;font-size:9pt}
QPushButton,QComboBox{background:#33293f;border:1px solid #4d3d60;border-radius:5px;padding:5px 9px}
QScrollArea{border:0} QWidget#panel{border:1px solid #6b4a8f}
QToolTip{background:#201c28;color:#e8e4ee;border:1px solid #4d3d60}
"""


class Lector(QThread):
    """Mira la pantalla cada segundo mientras DBD está en primer plano."""
    detectado = pyqtSignal(str)
    desconocido = pyqtSignal(str)
    leidas = pyqtSignal(str, list)
    vista = pyqtSignal(str, object)       # dict de Vision.vista, o None fuera de VENTAJAS
    estado = pyqtSignal(str)

    def run(self):
        try:
            v = Vision()
            avisados, previa = set(), None
            while not self.isInterruptionRequested():
                img = v.capturar()
                if img is not None:
                    v.alias = self.alias_actual()
                    k, titulo = v.killer(img)
                    if k:
                        self.detectado.emit(k)
                        if v.en_ventajas(img):
                            vista = v.vista(img)
                            ahora = {p for p in vista["celdas"] if p}
                            # Solo cuenta lo visto en dos lecturas seguidas (evita animaciones).
                            if previa and previa[0] == k and ahora & previa[1]:
                                self.leidas.emit(k, sorted(ahora & previa[1]))
                            if previa and previa[0] == k and vista == previa[2]:
                                self.vista.emit(k, vista)
                            previa = (k, ahora, vista)
                        else:
                            previa = None
                            self.vista.emit(k, None)
                    elif titulo and k is None and titulo not in avisados:
                        avisados.add(titulo)
                        self.desconocido.emit(titulo)
                self.msleep(400)
        except Exception:
            self.estado.emit("Error al leer la pantalla: " + traceback.format_exc().splitlines()[-1])

    @staticmethod
    def alias_actual():
        f = DATOS / "alias.json"
        return json.loads(f.read_text("utf8")) if f.exists() else {}


class Mapa(QWidget):
    """Dibujo del inventario (3 filas de 5) con la perk buscada marcada."""

    def __init__(self):
        super().__init__(); self.celda = None; self.setFixedSize(150, 84)

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setPen(Qt.NoPen)
        for i in range(15):
            f, c = divmod(i, 5); x, y = 15 + c * 26 + (13 if f == 1 else 0), 16 + f * 26
            p.setBrush(QColor("#f0b856" if i == self.celda else "#4d3d60"))
            p.drawPolygon(QPolygon([QPoint(x, y - 12), QPoint(x + 12, y), QPoint(x, y + 12), QPoint(x - 12, y)]))


class Atajo(QAbstractNativeEventFilter):
    """Tecla global de Windows (RegisterHotKey): no instala ganchos ni toca el juego."""
    ID, WM_HOTKEY, NOREPEAT = 1, 0x0312, 0x4000

    def __init__(self, accion):
        super().__init__()
        self.accion = accion

    def usar(self, tecla):
        ctypes.windll.user32.UnregisterHotKey(None, self.ID)
        return bool(ctypes.windll.user32.RegisterHotKey(None, self.ID, self.NOREPEAT, TECLAS[tecla]))

    def nativeEventFilter(self, tipo, msg):
        if tipo == b"windows_generic_MSG":
            m = wintypes.MSG.from_address(int(msg))
            if m.message == self.WM_HOTKEY and m.wParam == self.ID:
                self.accion()
                return True, 0
        return False, 0


class App(QWidget):
    """Panel acoplado sobre el juego. Es una ventana normal de Windows que no roba el foco."""

    def __init__(self, leer_pantalla=True):
        super().__init__()
        self.setObjectName("panel")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_AlwaysShowToolTips)    # ayudas aunque el foco lo tenga el juego
        self.acoplar(None)
        self.rec = Recomendador()
        self.killers = json.loads((DATOS / "killers.json").read_text("utf8"))
        self.inv = json.loads(INVENTARIO.read_text("utf8")) if INVENTARIO.exists() else {}
        self.ubic = json.loads(UBICACIONES.read_text("utf8")) if UBICACIONES.exists() else {}
        self.pendiente = self.guia = self.guia_killer = None

        self.combo = QComboBox()
        for k, v in sorted(self.killers.items(), key=lambda x: x[1]["es"]):
            self.combo.addItem(f'{v["es"]}  ({v["en"]})', k)
        self.combo.currentIndexChanged.connect(self.cambio_killer)
        cerrar = QPushButton("✕"); cerrar.setToolTip("Ocultar"); cerrar.clicked.connect(self.hide)
        borrar = QPushButton("Releer perks")
        borrar.setToolTip("Olvida las perks leídas de este killer")
        borrar.clicked.connect(self.olvidar)
        self.tecla = QComboBox(); self.tecla.addItems(TECLAS)
        self.tecla.setToolTip("Tecla que muestra u oculta esta ventana, incluso dentro del juego")
        uso = QPushButton("Uso en NightLight")
        uso.setToolTip("Abre en el navegador las estadísticas de la comunidad")
        uso.clicked.connect(self.nightlight)
        abajo = QHBoxLayout()
        abajo.addWidget(QLabel("Mostrar/ocultar con")); abajo.addWidget(self.tecla)
        salir = QPushButton("Salir"); salir.setToolTip("Cierra el programa por completo"); salir.clicked.connect(self.salir)
        abajo.addStretch(); abajo.addWidget(uso); abajo.addWidget(salir)
        arriba = QHBoxLayout()
        arriba.addWidget(self.combo, 1); arriba.addWidget(borrar); arriba.addWidget(cerrar)

        self.fuente = QComboBox()
        self.fuente.addItem("Builds de Otzdarva", "otz"); self.fuente.addItem("Builds de Gaming Toolkits", "gt")
        self.fuente.currentIndexChanged.connect(self.pintar)
        self.info = QLabel(); self.info.setWordWrap(True); self.info.setObjectName("gris")
        # Aviso para nombres que no conoce (la traducción del juego puede variar).
        self.aviso = QFrame(); self.aviso.setObjectName("tarjeta")
        self.aviso_txt = QLabel(); self.aviso_txt.setWordWrap(True)
        si = QPushButton("Es el killer elegido arriba"); no = QPushButton("Ignorar")
        si.clicked.connect(lambda: self.responder(self.combo.currentData()))
        no.clicked.connect(lambda: self.responder(""))
        a = QGridLayout(self.aviso); a.addWidget(self.aviso_txt, 0, 0, 1, 2); a.addWidget(si, 1, 0); a.addWidget(no, 1, 1)
        self.aviso.hide()

        self.g_panel = QFrame(); self.g_panel.setObjectName("tarjeta")
        self.g_titulo = QLabel(); self.g_titulo.setObjectName("nombre")
        self.g_ico = QLabel(); self.g_ico.setFixedSize(84, 84)
        self.g_txt = QLabel(); self.g_txt.setWordWrap(True)
        self.g_mapa = Mapa(); self.g_fin = QPushButton("Cancelar"); self.g_fin.clicked.connect(self.terminar_guia)
        gg = QGridLayout(self.g_panel)
        gg.addWidget(self.g_titulo, 0, 0, 1, 2); gg.addWidget(self.g_fin, 0, 2)
        gg.addWidget(self.g_ico, 1, 0); gg.addWidget(self.g_txt, 1, 1); gg.addWidget(self.g_mapa, 1, 2)
        gg.setColumnStretch(1, 1); self.g_panel.hide()

        self.zona = QScrollArea(); self.zona.setWidgetResizable(True)
        raiz = QVBoxLayout(self)
        raiz.addLayout(arriba); raiz.addWidget(self.fuente); raiz.addWidget(self.info); raiz.addWidget(self.aviso); raiz.addWidget(self.g_panel); raiz.addWidget(self.zona, 1)
        raiz.addLayout(abajo)
        self.accesorios = json.loads((DATOS / "accesorios.json").read_text("utf8"))
        self.acc_otz = json.loads((DATOS / "accesorios_otz.json").read_text("utf8"))
        self.pintar()

        self.atajo = Atajo(self.alternar)
        QApplication.instance().installNativeEventFilter(self.atajo)
        guardada = json.loads(CONFIG.read_text("utf8")).get("tecla") if CONFIG.exists() else None
        self.tecla.setCurrentText(guardada if guardada in TECLAS else "F8")
        self.cambiar_tecla(self.tecla.currentText())
        self.tecla.currentTextChanged.connect(self.cambiar_tecla)

        self.bandeja = QSystemTrayIcon(QIcon(str(DATOS / "iconos" / "Hex_Ruin.png")), self)
        self.bandeja.setToolTip("Builds DBD")
        menu = QMenu(self); menu.addAction("Mostrar / ocultar", self.alternar); menu.addAction("Salir", self.salir)
        self.bandeja.setContextMenu(menu)
        self.bandeja.activated.connect(lambda m: m == QSystemTrayIcon.Trigger and self.alternar())
        self.bandeja.show()

        self.lector = None
        if leer_pantalla:
            self.lector = Lector()
            self.lector.detectado.connect(self.elegir)
            self.lector.leidas.connect(self.guardar)
            self.lector.vista.connect(self.al_ver)
            self.lector.desconocido.connect(self.preguntar)
            self.lector.estado.connect(self.info.setText)
            self.lector.start()

    def acoplar(self, zona):
        """Lado derecho del juego (o de la pantalla): no tapa lo que la app necesita leer."""
        if not zona:
            p = QApplication.primaryScreen().availableGeometry()
            zona = p.x(), p.y(), p.width(), p.height()
        x, y, w, h = zona
        ancho = min(620, int(w * 0.42)); m = int(h * 0.02)
        self.setFixedSize(ancho, h - 2 * m)
        self.move(x + w - ancho - m, y + m)

    def alternar(self):
        if self.isVisible():
            self.hide()
            return
        self.acoplar(ventana_juego())
        # WS_EX_NOACTIVATE: los clics en el panel no le quitan el foco al juego.
        u, h = ctypes.windll.user32, int(self.winId())
        u.SetWindowLongW(h, -20, u.GetWindowLongW(h, -20) | 0x08000000)
        self.show()
        # HWND_TOPMOST con SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
        ctypes.windll.user32.SetWindowPos(wintypes.HWND(int(self.winId())), wintypes.HWND(-1), 0, 0, 0, 0, 0x13)

    def cambiar_tecla(self, t):
        if self.atajo.usar(t):
            CONFIG.write_text(json.dumps({"tecla": t}), "utf8")
            self.setWindowTitle("Builds DBD"); self.tecla_ok = True
        else:
            self.tecla_ok = False
            self.info.setText(f"{t} está ocupada por otro programa: elige otra tecla abajo.")

    def nightlight(self):
        n = self.killers[self.combo.currentData()]["en"].replace("The ", "", 1)
        self.hide()
        QDesktopServices.openUrl(QUrl("https://nightlight.gg/killers/" + n if n.isalpha() and n.isascii()
                                      else "https://nightlight.gg/killers"))

    def salir(self):
        self.close()

    def elegir(self, k):
        i = self.combo.findData(k)
        if i >= 0 and i != self.combo.currentIndex():
            self.combo.setCurrentIndex(i)

    def guardar(self, k, nuevas):
        antes = set(self.inv.get(k, []))
        if not set(nuevas) <= antes:
            self.inv[k] = sorted(antes | set(nuevas))
            self.escribir()
            self.pintar()

    def escribir(self):
        INVENTARIO.write_text(json.dumps(self.inv, indent=1), "utf8")

    def olvidar(self):
        if self.inv.pop(self.combo.currentData(), None) is not None:
            self.escribir()
        if self.ubic.pop(self.combo.currentData(), None) is not None:
            self.escribir_ubic()
        self.pintar()

    def escribir_ubic(self):
        UBICACIONES.write_text(json.dumps(self.ubic, indent=1), "utf8")

    def cambio_killer(self):
        if self.guia and self.guia_killer != self.combo.currentData():
            self.terminar_guia()
        self.pintar()

    def equipar(self, b):
        k = self.combo.currentData()
        self.guia_killer, self.guia = k, Guia(b["nombre"], b["final"], self.ubic.setdefault(k, {}))
        self.pintar_guia(self.guia.paso(None)); self.g_panel.show()

    def terminar_guia(self):
        self.guia = None; self.g_panel.hide()

    def al_ver(self, k, vista):
        if vista and vista["pagina"]:
            u = self.ubic.setdefault(k, {}); antes = dict(u); pag = vista["pagina"]
            # Lo que ya no está en esta página se olvida: el orden cambia al desbloquear perks.
            for p in [p for p, (q, _) in u.items() if q == pag and p not in vista["celdas"]]:
                del u[p]
            u.update({p: [pag, i] for i, p in enumerate(vista["celdas"]) if p})
            if u != antes:
                self.escribir_ubic()
        if self.guia and k == self.guia_killer:
            self.pintar_guia(self.guia.paso(vista))

    def pintar_guia(self, r):
        self.g_fin.setText("Cerrar" if r["lista"] else "Cancelar")
        self.g_mapa.celda = r["celda"]; self.g_mapa.setVisible(r["celda"] is not None); self.g_mapa.update()
        self.g_ico.setVisible(not r["lista"])
        if r["lista"]:
            self.g_titulo.setText(f"✓ Build completa: {self.guia.nombre}")
            self.g_txt.setText("Las 4 perks están equipadas.")
            return
        self.g_titulo.setText(f"Equipando {self.guia.nombre} ({r['hechas']}/4)")
        self.g_ico.setPixmap(QPixmap(str(DATOS / "iconos" / f"{r['perk']}.png")).scaled(
            84, 84, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        pasos = f"<b style='font-size:12pt'>{escape(self.rec.perks[r['perk']]['es'])}</b><br>"
        if r["espacio"]:
            pasos += f"1. Haz clic en el espacio {r['espacio']} de VENTAJAS<br>2. "
        self.g_txt.setText(pasos + escape(r["texto"]))

    def preguntar(self, titulo):
        self.pendiente = titulo
        self.aviso_txt.setText(f"El juego muestra «{titulo}» y no lo reconozco. "
                               "Elige arriba qué killer es y confírmalo; lo recordaré.")
        self.aviso.show()

    def responder(self, killer):
        a = Lector.alias_actual(); a[normalizar(self.pendiente)] = killer
        (DATOS / "alias.json").write_text(json.dumps(a, ensure_ascii=False, indent=1), "utf8")
        self.aviso.hide()

    def pintar(self):
        k = self.combo.currentData()
        propias = self.inv.get(k)
        if propias:
            tengo = set(propias)
            self.info.setText(f"{len(tengo)} perks leídas para este killer. Pasa por todas las páginas "
                              "de VENTAJAS para completar la lista.")
        elif self.inv:
            tengo = set().union(*map(set, self.inv.values()))
            self.info.setText("Aún no leo las perks de este killer: uso las que vi en otros. "
                              "Abre VENTAJAS y pasa las páginas para afinar.")
        else:
            tengo = None
            self.info.setText("Aún no sé qué perks tienes: muestro las builds ideales. "
                              "Abre EQUIPAMIENTO > VENTAJAS en el juego y pasa las páginas.")
        caja = QWidget(); col = QVBoxLayout(caja); col.setContentsMargins(0, 0, 0, 0)
        fuente = self.fuente.currentData()
        for i, b in enumerate(self.rec.recomendar(k, tengo, fuente)[:5]):
            col.addWidget(self.tarjeta(b, i == 0))
            if i == 0 and fuente == "otz":
                col.addWidget(self.panel_accesorios(k))
        col.addStretch()
        self.zona.setWidget(caja)

    def tarjeta(self, b, principal):
        f = QFrame(); f.setObjectName("tarjeta"); g = QGridLayout(f)
        t = QLabel(("Mejor opción: " if principal else "") + b["nombre"])
        t.setObjectName("titulo" if principal else "nombre")
        g.addWidget(t, 0, 0, 1, 4)
        s = QLabel(("Build para este killer" if b["killer"] else "Build general")
                   + (f' · parche {b["parche"]}' if b.get("parche") else " · Otzdarva"))
        if b.get("notas"):
            s.setText(s.text() + " · pasa el mouse para ver sus consejos (inglés)")
            for q in (t, s):
                q.setToolTip("".join(f"<p>{escape(n)}</p>" for n in b["notas"]))
        s.setObjectName("gris"); g.addWidget(s, 1, 0, 1, 4)
        for c, p in enumerate(b["final"]):
            d = self.rec.perks[p]; ico = QLabel(alignment=Qt.AlignCenter)
            px = QPixmap(str(DATOS / "iconos" / f"{p}.png")); n = 96 if principal else 64
            if not px.isNull():
                ico.setPixmap(px.scaled(n, n, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            g.addWidget(ico, 2, c)
            x = QLabel(d["es"], alignment=Qt.AlignCenter); x.setWordWrap(True); x.setToolTip(d["en"])
            g.addWidget(x, 3, c, Qt.AlignTop)
            if p in b["cambios"]:
                y = QLabel("en vez de " + self.rec.perks[b["cambios"][p]]["es"], alignment=Qt.AlignCenter)
                y.setWordWrap(True); y.setObjectName("cambio"); g.addWidget(y, 4, c, Qt.AlignTop)
            g.setColumnStretch(c, 1)
        # Las builds generales no traen accesorios: se usan los de la primera build propia del killer.
        k = self.combo.currentData()
        eq = QPushButton("Equipar build"); eq.clicked.connect(lambda _, b=b: self.equipar(b))
        g.addWidget(eq, 6, 0, 1, 4)
        if b["fuente"] == "gt":
            ids = b["accesorios"] or next(x["accesorios"] for x in self.rec.builds
                                          if x["killer"] == k and x["fuente"] == "gt")
            for c, i in enumerate(ids):
                g.addLayout(self.accesorio(i), 5, c * 2, 1, 2)
        return f

    def icono_accesorio(self, i, n=44):
        d = self.accesorios[i]; ico = QLabel()
        px = QPixmap(str(DATOS / "accesorios" / f"{i}.png"))
        if not px.isNull():
            ico.setPixmap(px.scaled(n, n, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        # Selector propio: así el color de fondo no se hereda al cuadro de ayuda.
        ico.setStyleSheet(f"QLabel{{background:{RAREZA.get(d['rareza'], '#555')};border-radius:4px}}")
        ico.setFixedSize(n + 4, n + 4); ico.setAlignment(Qt.AlignCenter)
        ico.setToolTip(self.ayuda(d))
        return ico

    @staticmethod
    def ayuda(d):
        t = f"<b>{escape(d['es'])}</b> ({escape(d['en'])})<br>" + escape(d["texto"]).replace("\n", "<br>")
        return t + (f"<p><b>Otz:</b> {escape(d['otz'])}</p>" if d.get("otz") else "")

    def accesorio(self, i):
        d = self.accesorios[i]; fila = QHBoxLayout()
        x = QLabel(f"{escape(d['es'])}<br><span style='color:#a79fb5'>{escape(d['en'])}</span>")
        x.setWordWrap(True); x.setToolTip(self.ayuda(d))
        fila.addWidget(self.icono_accesorio(i)); fila.addWidget(x, 1)
        return fila

    def panel_accesorios(self, k):
        f = QFrame(); f.setObjectName("tarjeta"); g = QGridLayout(f)
        t = QLabel("Accesorios según Otz"); t.setObjectName("nombre"); g.addWidget(t, 0, 0, 1, 3)
        o = self.acc_otz[k]
        for r, (c, n) in enumerate((("best", "Mejor combo"), ("solid", "Combo sólido"),
                                    ("good", "Buen valor"), ("fun", "Para divertirse")), 1):
            e = QLabel(n); e.setObjectName("gris"); g.addWidget(e, r, 0)
            for j, i in enumerate(o["combos"][c], 1):
                g.addLayout(self.accesorio(i), r, j)
        e = QLabel("Los 8 mejores, en orden"); e.setObjectName("gris"); e.setWordWrap(True); g.addWidget(e, 5, 0)
        fila = QHBoxLayout()
        for i in o["mejores"]:
            fila.addWidget(self.icono_accesorio(i, 36))
        fila.addStretch(); g.addLayout(fila, 5, 1, 1, 2)
        g.setColumnStretch(1, 1); g.setColumnStretch(2, 1)
        return f

    def closeEvent(self, e):
        ctypes.windll.user32.UnregisterHotKey(None, Atajo.ID); self.bandeja.hide()
        if self.lector:
            self.lector.requestInterruption(); self.lector.wait(4000)
        e.accept(); QApplication.quit()


if __name__ == "__main__":
    q = QApplication(sys.argv); q.setStyleSheet(ESTILO); q.setQuitOnLastWindowClosed(False)
    ctypes.windll.kernel32.CreateMutexW(None, False, "BuildsDBD")
    if ctypes.windll.kernel32.GetLastError() == 183:       # ya hay una copia abierta
        QMessageBox.information(None, "Builds DBD", "Ya está abierta: usa la tecla configurada (F8) "
                                "o el ícono junto al reloj.")
        sys.exit()
    w = App()
    if w.tecla_ok:
        w.bandeja.showMessage("Builds DBD lista", f"Presiona {w.tecla.currentText()} dentro del juego "
                              "para mostrar u ocultar las builds.")
    else:
        w.alternar()
    sys.exit(q.exec_())
