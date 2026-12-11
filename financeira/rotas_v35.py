"""Rotas novas: calendário, mapa, linha do tempo, IPs e planilha de ofícios."""

import datetime

from . import auditoria, bancos, ipinfo, linha_tempo, mapa, oficios, pesquisa
from .rotas import rota


def _q(q, nome, padrao=""):
    v = q.get(nome) or []
    return (v[0] if isinstance(v, list) else v) or padrao


@rota("GET", r"/api/bancos")
def r_bancos(h, q):
    h.enviar(200, {"selos": bancos.catalogo_selos()})


@rota("GET", r"/api/logos/(\d{3})")
def r_logo(h, q, compe):
    s = bancos.selo(compe)
    cor = s["cor"] if str(s["cor"]).startswith("#") else "#4F46E5"
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
           '<rect width="64" height="64" rx="12" fill="%s"/>'
           '<text x="32" y="40" text-anchor="middle" font-family="sans-serif" font-size="18" font-weight="700" fill="%s">%s</text>'
           "</svg>") % (cor, s["texto"], s["sigla"])
    h.enviar(200, svg, "image/svg+xml")


@rota("GET", r"/api/casos/(\d+)/datas")
def r_datas(h, q, c):
    origem = _q(q, "origem", "tudo")
    if origem not in ("lancamentos", "acessos", "tudo"):
        raise ValueError("origem inválida")
    h.enviar(200, pesquisa.datas(h.app.b, h.ler_caso(c), origem))


@rota("GET", r"/api/casos/(\d+)/mapa")
def r_mapa(h, q, c):
    h.enviar(200, mapa.pontos(h.app.b, h.ler_caso(c)))


@rota("GET", r"/api/casos/(\d+)/linha")
def r_linha(h, q, c):
    h.enviar(200, linha_tempo.trilhas(h.app.b, h.ler_caso(c)))


@rota("GET", r"/api/casos/(\d+)/ips")
def r_ips(h, q, c):
    caso = h.ler_caso(c)
    w, par = pesquisa.where_acessos(h.app.b, caso, {})
    ips = [r["ip"] for r in h.app.b.q(
        "SELECT DISTINCT a.ip AS ip FROM acessos a WHERE %s AND a.ip IS NOT NULL AND a.ip!=''" % w, par)]
    h.enviar(200, {"ips": ipinfo.resolver(h.app.b, ips), "aviso": ipinfo.AVISO_CIDADE})


@rota("GET", r"/api/casos/(\d+)/oficios")
def r_oficios(h, q, c):
    caso = h.ler_caso(c)
    texto, n = oficios.gerar_csv(h.app.b, caso)
    auditoria.registrar(h.app.b, caso, h.usuario, "exportar_oficios", {"linhas": n})
    nome = "IPs_para_oficios_caso_%s_%s.csv" % (caso, datetime.date.today().strftime("%d-%m-%Y"))
    h.enviar(200, texto, "text/csv; charset=utf-8",
             {"Content-Disposition": 'attachment; filename="%s"' % nome})
