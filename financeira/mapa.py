"""Pontos para o mapa. Coordenada de IP é inferência e vem marcada."""

import csv
import os

from . import geo, pesquisa

ATRIBUICAO = "Base cartográfica: IBGE"
AVISO_IP = "local aproximado do provedor, não do aparelho"


def _municipios():
    caminho = os.path.join(os.path.dirname(__file__), "mapa", "municipios.csv")
    out = {}
    if not os.path.isfile(caminho):
        return out
    with open(caminho, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[(r["nome"].upper(), r["uf"])] = r
            out[r["ibge"]] = r
    return out


def pontos(b, caso_id, filtros=None):
    w, par = pesquisa.where_acessos(b, caso_id, filtros or {})
    gps, sem = [], 0
    for a in b.q("SELECT a.*, f.nome_original FROM acessos a JOIN fontes f ON f.id=a.fonte_id WHERE " + w, par):
        if a.get("duplicata_de"):
            continue
        if a.get("lat_num") is None or a.get("lon_num") is None:
            sem += 1
            continue
        gps.append({
            "id": a["id"], "lat": a["lat_num"], "lon": a["lon_num"], "data": a.get("data"), "hora": a.get("hora"),
            "fuso": a.get("fuso"), "banco": a.get("banco"), "agencia": a.get("agencia"), "conta": a.get("conta"),
            "evento": a.get("evento"), "dispositivo": a.get("dispositivo"), "marcas": a.get("marcas"),
            "repeticoes": a.get("repeticoes") or 1, "arquivo": a.get("nome_original"), "linha": a.get("linha"),
            "nome": a.get("nome"), "doc": a.get("doc"),
        })
    ips = []
    for r in b.q("SELECT * FROM ip_info WHERE lat IS NOT NULL AND lon IS NOT NULL"):
        ips.append({"ip": r["ip"], "lat": r["lat"], "lon": r["lon"], "raio_km": max(r["raio_km"] or 0, 10),
                    "cidade": r["cidade"], "uf": r["uf"], "provedor": r["provedor"], "aviso": AVISO_IP, "inferencia": True})
    return {"gps": gps, "ips": ips, "sem_gps": sem, "atribuicao": ATRIBUICAO,
            "no_brasil": sum(1 for p in gps if geo.dentro_do_brasil(p["lat"], p["lon"]))}
