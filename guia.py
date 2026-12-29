"""Guía para equipar una build a mano: solo dice qué hacer; los clics los hace el jugador."""


class Guia:
    def __init__(self, nombre, perks, ubicaciones):
        self.nombre, self.perks, self.ubic = nombre, list(perks), ubicaciones
        self.equipadas = [None] * 4

    def paso(self, vista):
        """vista: lo que se ve en VENTAJAS (dict de Vision.vista) o None si no está en esa pestaña."""
        if vista:
            self.equipadas = vista["equipadas"]
        faltan = [p for p in self.perks if p not in self.equipadas]
        r = dict(hechas=len(self.perks) - len(faltan), lista=not faltan, perk=None, celda=None, texto="", espacio=None)
        if not faltan:
            return r
        if not vista:
            r.update(perk=faltan[0], texto="Abre EQUIPAMIENTO > VENTAJAS en el juego.")
            return r
        aqui = [p for p in faltan if p in vista["celdas"]]
        actual = vista["pagina"]
        # Primero lo que ya está a la vista; después, la página conocida más cercana.
        conocidas = sorted((p for p in faltan if p in self.ubic),
                           key=lambda p: abs(self.ubic[p][0] - (actual or 1)))
        perk = (aqui or conocidas or faltan)[0]
        r["perk"] = perk
        r["espacio"] = next(i for i, p in enumerate(self.equipadas) if p not in self.perks) + 1
        if aqui:
            r["celda"] = vista["celdas"].index(perk)
            r["texto"] = f"Está en esta página: fila {r['celda'] // 5 + 1}, la {r['celda'] % 5 + 1}.ª"
        elif perk in self.ubic:
            pag, r["celda"] = self.ubic[perk]
            r["texto"] = (f"Ve a la página {pag}" + (f" (estás en la {actual})" if actual else "")
                          + f": fila {r['celda'] // 5 + 1}, la {r['celda'] % 5 + 1}.ª")
        else:
            r["texto"] = "Aún no sé en qué página está. Pasa las páginas y te aviso cuando la vea."
        return r
