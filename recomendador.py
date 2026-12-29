"""Elige la mejor build posible para un killer según las perks disponibles."""
import json
from collections import Counter
from pathlib import Path

DATOS = Path(__file__).parent / "datos"
# Solo sirven si la build lleva otro maleficio.
NECESITA_MALEFICIO = {"HexUndying", "K26P03"}


class Recomendador:
    def __init__(self):
        lee = lambda f: json.loads((DATOS / f).read_text("utf8"))
        self.perks = lee("perks.json")
        self.builds = lee("builds.json")["builds"]
        self.uso = Counter(p for b in self.builds for p in b["perks"])

    def _valida(self, perks):
        malef = [p for p in perks if self.perks[p]["maleficio"] and p not in NECESITA_MALEFICIO]
        return bool(malef) or not NECESITA_MALEFICIO & set(perks)

    def _reemplazo(self, falta, actuales, killer, tengo, prohibidas):
        rf = self.perks[falta]["roles"]
        mejor, nota = None, -1.0
        for p in tengo - set(actuales) - prohibidas:
            if not self._valida(actuales + [p]):
                continue
            r = self.perks[p]["roles"]
            # Función compartida (la principal pesa más) + popularidad en las builds.
            n = len(set(rf) & set(r)) / len(set(rf) | set(r)) + (0.5 if r[0] == rf[0] else 0)
            n += min(self.uso[p], 10) / 10 * 0.6
            n += 0.3 if any(b["killer"] == killer and p in b["perks"] for b in self.builds) else 0
            if n > nota or (n == nota and p < mejor):
                mejor, nota = p, n
        return mejor

    def recomendar(self, killer, tengo=None, fuente="otz"):
        """tengo=None: inventario desconocido, devuelve las builds ideales tal cual."""
        res = []
        orden = 0
        for b in self.builds:
            if b["killer"] not in (killer, None) or b["fuente"] != fuente:
                continue
            final = [p for p in b["perks"] if tengo is None or p in tengo]
            cambios, del_autor = {}, 0
            for f in b["perks"]:
                if f in final:
                    continue
                # Primero las alternativas que da el propio autor de la build.
                alt = next((a for a in b["alts"].get(f, []) if a in tengo and a not in final
                            and a not in b["perks"]), None)
                if alt:
                    final.append(alt); cambios[alt] = f; del_autor += 1
                    continue
                r = self._reemplazo(f, final, killer, tengo, set(b["perks"]))
                if r:
                    final.append(r)
                    cambios[r] = f
            if not self._valida(final):
                continue
            propias = len(final) - len(cambios)
            buenas = propias + 0.85 * del_autor
            nota = buenas + 0.45 * (len(cambios) - del_autor) + (1.3 * buenas / 4 if b["killer"] else 0)
            # A igualdad, respeta el orden del autor; las de principiante van al final.
            nota -= 0.05 * orden + (0.8 if "Beginner" in b["nombre"] else 0)
            orden += 1
            res.append(dict(b, final=final, cambios=cambios, nota=nota))
        return sorted(res, key=lambda r: -r["nota"])
