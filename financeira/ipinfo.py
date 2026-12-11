"""Tipo do IP, provedor e local aproximado. Nada sai do computador se a consulta online estiver desligada."""

import ipaddress
import json
import os

from . import util

_DOC_V4 = [ipaddress.ip_network(x) for x in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")]
_CGNAT = ipaddress.ip_network("100.64.0.0/10")
_DOC_V6 = ipaddress.ip_network("2001:db8::/32")
_ULA = ipaddress.ip_network("fc00::/7")
ALERTA_SEM_PORTA = "Sem porta lógica: por causa do CGNAT, a operadora pode não conseguir identificar o assinante. Peça a porta ao banco."
ALERTA_NAO_REQUISITAR = "não requisitar"
AVISO_CIDADE = "local aproximado do provedor, não do aparelho"


def classificar(ip, tratar_documentacao_como_publico=False):
    texto = str(ip or "").strip()
    try:
        end = ipaddress.ip_address(texto)
    except ValueError:
        return {"ip": texto, "versao": None, "classe": "invalido", "publico": 0, "prefixo64": None,
                "alertas": ["IP não reconhecido"]}
    versao = end.version
    doc = any(end in rede for rede in _DOC_V4) or end in _DOC_V6
    if end.is_loopback:
        classe = "loopback"
    elif end.is_link_local:
        classe = "link_local"
    elif end.is_multicast:
        classe = "multicast"
    elif versao == 6 and end in _ULA:
        classe = "ula"
    elif versao == 4 and end in _CGNAT:
        classe = "cgnat"
    elif doc:
        classe = "documentacao"
    elif end.is_private:
        classe = "privado"
    elif end.is_reserved or end.is_unspecified:
        classe = "reservado"
    else:
        classe = "publico"
    publico = classe == "publico" or (doc and tratar_documentacao_como_publico)
    prefixo = None
    if versao == 6:
        prefixo = str(ipaddress.ip_network((end, 64), strict=False).network_address)
    alertas = []
    if classe in ("privado", "cgnat", "loopback", "link_local", "ula", "reservado", "multicast") or (doc and not tratar_documentacao_como_publico):
        alertas.append(ALERTA_NAO_REQUISITAR)
    return {"ip": texto, "versao": versao, "classe": classe, "publico": 1 if publico else 0,
            "prefixo64": prefixo, "alertas": alertas}


def pasta_ref(pasta_dados):
    return os.path.join(os.path.dirname(os.path.abspath(pasta_dados)), "dados_ref", "ip")


def provedores(pasta_dados=None):
    caminho = os.path.join(os.path.dirname(__file__), "provedores_br.json")
    if pasta_dados:
        local = os.path.join(pasta_dados, "provedores_br.json")
        if os.path.isfile(local):
            caminho = local
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def resolver(b, ips, tratar_documentacao_como_publico=False):
    """Preenche ip_info a partir da classificação e, se houver, das bases offline já carregadas."""
    saida = []
    for ip in ips:
        if not ip:
            continue
        info = classificar(ip, tratar_documentacao_como_publico)
        base = b.q1("SELECT * FROM ip_info WHERE ip=?", (info["ip"],)) or {}
        if not base:
            b.x("INSERT OR REPLACE INTO ip_info(ip, versao, classe, publico, prefixo64, fonte, consultado_em) VALUES (?,?,?,?,?,?,?)",
                (info["ip"], info["versao"], info["classe"], info["publico"], info["prefixo64"], "classificacao", util.agora_iso()))
        info.update({k: base.get(k) for k in ("asn", "as_nome", "provedor", "pais", "uf", "cidade", "lat", "lon", "raio_km", "fonte") if base.get(k)})
        info["aviso_cidade"] = AVISO_CIDADE if info.get("cidade") else ""
        saida.append(info)
    return saida
