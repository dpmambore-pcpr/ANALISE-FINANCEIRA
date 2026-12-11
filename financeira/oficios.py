"""Planilha de IPs para o gerador de ofícios da unidade. Só sai o que o analista exporta."""

import csv
import io
import zipfile

from . import bancos, ipinfo, util

CABECALHO = ["seq", "provedor_sugerido", "asn", "ip", "versao_ip", "porta", "data", "hora", "fuso",
             "data_hora_utc", "evento", "banco", "agencia", "conta", "titular_nome", "titular_doc",
             "cidade_aprox", "uf_aprox", "fonte_geo_ip", "arquivo_origem", "linha_origem", "observacao",
             "lancamentos_vinculados"]
AJUDA = ("Dados cadastrais do usuário de um IP: art. 10, § 3º, da Lei 12.965/2014 (Marco Civil da Internet) "
         "e art. 2º, § 2º, da Lei 12.830/2013; em organização criminosa, art. 15 da Lei 12.850/2013; "
         "em lavagem, art. 17-B da Lei 9.613/1998. O provedor de conexão guarda os registros por 1 ano "
         "(art. 13 do Marco Civil): confira a data antes de requisitar.")


def _linha(seq, acesso, info, fonte):
    classe = info.get("classe")
    obs = []
    if not acesso.get("porta") and info.get("versao") == 4:
        obs.append(ipinfo.ALERTA_SEM_PORTA)
    if classe and classe != "publico":
        obs.append(ipinfo.ALERTA_NAO_REQUISITAR)
    if not acesso.get("fuso"):
        obs.append(util.SEM_FUSO)
    banco = acesso.get("banco") or ""
    nome = bancos.nome_banco(banco)
    return [
        seq, info.get("provedor") or info.get("as_nome") or "", info.get("asn") or "",
        acesso.get("ip") or "", info.get("versao") or "", acesso.get("porta") or "",
        util.data_br(acesso.get("data")), acesso.get("hora") or "", acesso.get("fuso") or "",
        acesso.get("data_hora_utc") or "", acesso.get("evento") or "",
        ("%s %s" % (bancos.codigo_compe(banco) or banco, nome)).strip() if nome else banco,
        acesso.get("agencia") or "", acesso.get("conta") or "",
        acesso.get("nome") or "", util.rotulo_documento(acesso.get("doc")),
        info.get("cidade") or "", info.get("uf") or "", info.get("fonte") or "",
        fonte or "", acesso.get("linha") or "", "; ".join(obs), "",
    ]


def gerar_csv(b, caso_id, somente_publicos=True, tratar_documentacao_como_publico=False):
    from . import pesquisa
    w, par = pesquisa.where_acessos(b, caso_id, {})
    linhas = b.q("SELECT a.*, f.nome_original FROM acessos a JOIN fontes f ON f.id=a.fonte_id "
                 "WHERE %s AND a.ip IS NOT NULL AND a.ip!='' ORDER BY a.data, a.hora, a.id" % w, par)
    vistos = set()
    saida = io.StringIO()
    wr = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    wr.writerow(CABECALHO)
    seq = 0
    for a in linhas:
        info = ipinfo.classificar(a["ip"], tratar_documentacao_como_publico)
        guardado = b.q1("SELECT * FROM ip_info WHERE ip=?", (a["ip"],)) or {}
        info.update({k: guardado[k] for k in ("asn", "as_nome", "provedor", "cidade", "uf", "fonte") if guardado.get(k) not in (None, "")})
        if somente_publicos and not info["publico"]:
            continue
        chave = (a["ip"], a.get("porta") or "", a.get("data") or "", a.get("hora") or "")
        if chave in vistos:
            continue
        vistos.add(chave)
        seq += 1
        wr.writerow(_linha(seq, a, info, a["nome_original"]))
    return "\ufeff" + saida.getvalue(), seq
