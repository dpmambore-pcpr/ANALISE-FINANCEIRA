"""Gera a base cartográfica offline (contorno das UFs e centroides dos municípios) a partir do IBGE.

Roda uma vez, numa máquina com internet. O programa do analista não baixa nada.
Fonte: serviços de malhas e localidades do IBGE (servicodados.ibge.gov.br).
"""

import csv
import json
import os
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UF_JSON = os.path.join(RAIZ, "financeira", "web", "mapa", "br_uf.json")
MUN_CSV = os.path.join(RAIZ, "financeira", "mapa", "municipios.csv")
UF_SIGLA = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL",
    "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR",
    "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}


def _baixar(url):
    req = urllib.request.Request(url, headers={"User-Agent": "AnaliseBancariaLocal/3.5"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def _anel(geom):
    """O anel externo mais longo da geometria."""
    if geom["type"] == "Polygon":
        return geom["coordinates"][0]
    if geom["type"] == "MultiPolygon":
        aneis = [p[0] for p in geom["coordinates"] if p]
        return max(aneis, key=len) if aneis else []
    return []


def _douglas(pontos, tol):
    if len(pontos) < 3:
        return pontos

    def dist(p, a, b):
        ax, ay = a
        bx, by = b
        px, py = p
        dx, dy = bx - ax, by - ay
        if dx == dy == 0:
            return ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
        t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
        qx, qy = ax + t * dx, ay + t * dy
        return ((px - qx) ** 2 + (py - qy) ** 2) ** 0.5

    def rec(pts):
        if len(pts) < 3:
            return pts
        a, b = pts[0], pts[-1]
        i, d = max(((i, dist(p, a, b)) for i, p in enumerate(pts[1:-1], 1)), key=lambda x: x[1])
        if d <= tol:
            return [a, b]
        return rec(pts[:i + 1])[:-1] + rec(pts[i:])

    return rec(pontos)


def _arred(pontos):
    return [[round(x, 3), round(y, 3)] for x, y in pontos]


def _centro(anel):
    if not anel:
        return None, None
    return round(sum(p[1] for p in anel) / len(anel), 5), round(sum(p[0] for p in anel) / len(anel), 5)


def gerar():
    ufs = _baixar("https://servicodados.ibge.gov.br/api/v3/malhas/paises/BR"
                  "?intrarregiao=UF&formato=application/vnd.geo+json&qualidade=minima")
    saida = []
    for feat in ufs["features"]:
        cod = str(feat["properties"].get("codarea"))
        anel = _arred(_douglas(_anel(feat["geometry"]), 0.08))
        if len(anel) > 2 and anel[0] != anel[-1]:
            anel.append(anel[0])
        saida.append({"uf": UF_SIGLA.get(cod, cod), "cod": cod, "anel": anel})
    os.makedirs(os.path.dirname(UF_JSON), exist_ok=True)
    with open(UF_JSON, "w", encoding="utf-8") as f:
        json.dump({"atribuicao": "Base cartográfica: IBGE", "ufs": saida}, f, separators=(",", ":"))
    locs = _baixar("https://servicodados.ibge.gov.br/api/v1/localidades/municipios")
    nomes = {}
    for m in locs:
        uf = (((m.get("microrregiao") or {}).get("mesorregiao") or {}).get("UF") or {}).get("sigla") or ""
        nomes[str(m["id"])] = (m["nome"], uf)
    linhas = []
    for cod, sigla in UF_SIGLA.items():
        malha = _baixar("https://servicodados.ibge.gov.br/api/v3/malhas/estados/%s"
                        "?intrarregiao=municipio&formato=application/vnd.geo+json&qualidade=minima" % cod)
        for feat in malha["features"]:
            ibge = str(feat["properties"].get("codarea"))
            lat, lon = _centro(_anel(feat["geometry"]))
            nome, uf = nomes.get(ibge, (ibge, sigla))
            linhas.append((ibge, nome, uf or sigla, lat, lon))
    linhas.sort()
    os.makedirs(os.path.dirname(MUN_CSV), exist_ok=True)
    with open(MUN_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ibge", "nome", "uf", "lat", "lon"])
        w.writerows(linhas)
    print("UFs: %d (%d bytes)  municípios: %d" % (len(saida), os.path.getsize(UF_JSON), len(linhas)))


if __name__ == "__main__":
    gerar()
