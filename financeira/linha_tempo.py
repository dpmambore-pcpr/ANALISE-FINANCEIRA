"""Trilhas da linha do tempo, uma por conta, no horário de Brasília quando o fuso existe."""

from . import pesquisa, util


def trilhas(b, caso_id, filtros=None):
    w, par = pesquisa.where_lancamentos(b, caso_id, filtros or {})
    grupos = {}
    for r in b.q("SELECT l.* FROM lancamentos l WHERE %s ORDER BY l.data, l.hora, l.id" % w, par):
        chave = (r.get("banco") or "?", r.get("agencia") or "?", r.get("conta") or "?")
        g = grupos.setdefault(chave, {"banco": chave[0], "agencia": chave[1], "conta": chave[2],
                                      "pessoa": util.formatar_pessoa(r.get("titular_nome"), r.get("titular_doc")),
                                      "itens": []})
        data, hora, convertido = util.em_brasilia(r.get("data"), r.get("hora"), r.get("fuso")) if r.get("hora") else (r.get("data"), None, False)
        g["itens"].append({
            "id": r["id"], "data": data, "hora": hora, "natureza": r.get("natureza"),
            "valor_centavos": r.get("valor_centavos"), "situacao": r.get("situacao"),
            "fuso_informado": bool(r.get("fuso")), "hora_inferida": r.get("hora_inferida"),
            "inferencia": bool(r.get("hora_inferida")),
        })
    hist = {}
    for g in grupos.values():
        for item in g["itens"]:
            if not item["data"]:
                continue
            h = hist.setdefault(item["data"], {"data": item["data"], "cred": 0, "deb": 0})
            if item["situacao"] == "aceito" and item["natureza"] == "C":
                h["cred"] += item["valor_centavos"] or 0
            elif item["situacao"] == "aceito" and item["natureza"] == "D":
                h["deb"] += item["valor_centavos"] or 0
    return {"trilhas": list(grupos.values()), "histograma": [hist[k] for k in sorted(hist)]}
