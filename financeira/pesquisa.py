"""Pesquisa com filtros de múltipla seleção, totais e rankings determinísticos.

Regras de cálculo:
- Totais incluem apenas lançamentos 'aceito' e não consolidados como duplicata confirmada.
- Pendentes e rejeitados aparecem separados, fora dos totais.
- Rankings por contraparte usam o valor da parcela quando as parcelas conferem; quando há uma
  única contraparte sem valor, usam o valor do lançamento; parcelas divergentes/incompletas vão
  para a linha "não distribuído" (o valor nunca é repetido nem repartido).
"""

import csv
import io

from . import bancos, identificadores, protocolo, util

# chave -> (rótulo, tipo, expressão de valor, expressão de rótulo, papel da parte ou None)
# papel 'origem' = quem enviou o dinheiro; 'destino' = quem recebeu (recebedor).
FACETAS = [
    ("natureza", "Natureza (entrou ou saiu)", "l", "COALESCE(l.natureza,'(sem natureza)')", None, None),
    ("valor", "Valor", "l", "COALESCE(CAST(l.valor_centavos AS TEXT),'(sem valor)')", None, None),
    ("situacao", "Situação na importação", "l", "l.situacao", None, None),
    ("pessoa", "Pessoa (nome e CPF/CNPJ)", "u_pessoa", None, None, None),
    ("titular", "Titular da conta", "u_pessoa", None, None, "titular"),
    ("conta", "Conta do extrato (banco/agência/conta)", "l", "COALESCE(l.banco,'?')||' | ag '||COALESCE(l.agencia,'?')||' | conta '||COALESCE(l.conta,'?')", None, None),
    ("banco", "Banco da conta do extrato", "l", "COALESCE(l.banco,'(não informado)')", None, None),
    ("origem_pessoa", "Quem enviou o dinheiro", "u_pessoa", None, None, "origem"),
    ("origem_banco", "Banco de quem enviou", "p", "COALESCE(p.banco,'(não informado)')", None, "origem"),
    ("origem_conta", "Conta de quem enviou", "p", "COALESCE(p.banco,'?')||' | ag '||COALESCE(p.agencia,'?')||' | conta '||COALESCE(p.conta,'?')", None, "origem"),
    ("destino_pessoa", "Quem recebeu (recebedor)", "u_pessoa", None, None, "destino"),
    ("destino_banco", "Banco de quem recebeu", "p", "COALESCE(p.banco,'(não informado)')", None, "destino"),
    ("destino_conta", "Conta de quem recebeu", "p", "COALESCE(p.banco,'?')||' | ag '||COALESCE(p.agencia,'?')||' | conta '||COALESCE(p.conta,'?')", None, "destino"),
    ("pix", "Chave PIX (da transação, de quem enviou ou de quem recebeu)", "u_pix", None, None, None),
    ("tipo_operacao", "Tipo de operação", "l", "COALESCE(l.tipo_operacao,'(não informado)')", None, None),
    ("descricao", "Descrição / histórico", "l", "COALESCE(l.descricao,'(vazia)')", None, None),
    ("mes", "Mês", "l", "COALESCE(substr(l.data,1,7),'(sem data)')", None, None),
    ("data", "Data", "l", "COALESCE(l.data,'(sem data)')", None, None),
    ("ip", "IP da transação", "l", "COALESCE(l.ip,'(não informado)')", None, None),
    ("cidade", "Cidade/UF da transação", "l", "COALESCE(l.cidade,'?')||' / '||COALESCE(l.uf,'?')", None, None),
    ("status_origem", "Status informado pelo banco", "l", "COALESCE(l.status_origem,'(não informado)')", None, None),
    ("fonte", "Arquivo de origem", "l", "CAST(l.fonte_id AS TEXT)", None, None),
    ("remessa", "Remessa", "l", "COALESCE(CAST(l.remessa_id AS TEXT),'(sem remessa)')", None, None),
]
FACETA = {f[0]: f for f in FACETAS}

# Filtros antigos "contraparte" = qualquer lado (quem enviou ou quem recebeu).
_FILTROS_LADO = {
    "cp_doc": "p.doc_norm",
    "cp_nome": "p.nome_norm",
    "cp_banco": "COALESCE(p.banco,'(não informado)')",
    "cp_conta": "COALESCE(p.banco,'?')||' | ag '||COALESCE(p.agencia,'?')||' | conta '||COALESCE(p.conta,'?')",
}

ROTULO_NATUREZA = {
    "C": "C · crédito (o dinheiro entrou)",
    "D": "D · débito (o dinheiro saiu)",
}
ROTULO_PAPEL = {
    "origem": "enviou (origem)",
    "destino": "recebeu (recebedor)",
    "indefinido": "não identificado",
}


def _papel(meta):
    return meta[5] if len(meta) > 5 else None


def _sem_doc(expr):
    return "(%s IS NULL OR %s='' OR %s='(não informado)')" % (expr, expr, expr)


def _sql_pessoa(escopo, docs, nomes):
    """Trecho SQL (e parâmetros) que casa o lançamento `l` com pessoas doc:/nome:."""
    if not docs and not nomes:
        return "0", []

    def condicao(doc_expr, nome_expr):
        alt, ap = [], []
        if docs:
            alt.append("%s IN (%s)" % (doc_expr, ",".join("?" * len(docs))))
            ap += list(docs)
        if nomes:
            alt.append("(%s AND %s IN (%s))" % (_sem_doc(doc_expr), nome_expr, ",".join("?" * len(nomes))))
            ap += list(nomes)
        return "(" + " OR ".join(alt) + ")", ap

    blocos, par = [], []
    if escopo in (None, "titular"):
        sql, ap = condicao("l.titular_doc_norm", "l.titular_nome_norm")
        blocos.append(sql)
        par += ap
    if escopo != "titular":
        sql, ap = condicao("p.doc_norm", "p.nome_norm")
        papel = " AND p.papel=?" if escopo in ("origem", "destino") else ""
        blocos.append("EXISTS (SELECT 1 FROM partes p WHERE p.lancamento_id=l.id%s AND %s)" % (papel, sql))
        if papel:
            par.append(escopo)
        par += ap
    return "(" + " OR ".join(blocos) + ")", par


def _sql_nome_legado(escopo, nomes):
    """Filtro antigo por nome: casa o nome com ou sem CPF/CNPJ."""
    ph = ",".join("?" * len(nomes))
    blocos, par = [], []
    if escopo in (None, "titular"):
        blocos.append("l.titular_nome_norm IN (%s)" % ph)
        par += list(nomes)
    if escopo != "titular":
        papel = " AND p.papel=?" if escopo in ("origem", "destino") else ""
        blocos.append("EXISTS (SELECT 1 FROM partes p WHERE p.lancamento_id=l.id%s AND p.nome_norm IN (%s))" % (papel, ph))
        if papel:
            par.append(escopo)
        par += list(nomes)
    return "(" + " OR ".join(blocos) + ")", par


def _dividir_pessoa(vals):
    docs, nomes = [], []
    for v in vals or []:
        t = str(v)
        if t.startswith("doc:"):
            docs.append(t[4:])
        elif t.startswith("nome:"):
            nomes.append(t[5:])
    return docs, nomes


def _rotulo_filtro_pessoa(v):
    t = str(v)
    if t.startswith("doc:"):
        return util.rotulo_documento(t[4:]) or t
    if t.startswith("nome:"):
        return "%s — %s" % (t[5:], util.SEM_DOC)
    return t


def _enfeitar_parte(p):
    p["papel_rotulo"] = ROTULO_PAPEL.get(p.get("papel"), p.get("papel") or "")
    p["banco_rotulo"] = bancos.rotulo_banco(p.get("banco") or "")
    return p


def _where(caso_id, filtros, exceto=None):
    w0, par = util.sql_in("l.caso_id", caso_id)
    cond = [w0]
    f = filtros or {}
    for chave, meta in FACETA.items():
        _, _, tipo, expr = meta[0], meta[1], meta[2], meta[3]
        vals = f.get(chave)
        if not vals or chave == exceto:
            continue
        ph = ",".join("?" * len(vals))
        papel = _papel(meta)
        if tipo == "l":
            cond.append("%s IN (%s)" % (expr, ph))
            par += list(vals)
        elif tipo == "p":
            extra = " AND p.papel=?" if papel else ""
            cond.append("EXISTS (SELECT 1 FROM partes p WHERE p.lancamento_id=l.id AND %s IN (%s)%s)" % (expr, ph, extra))
            par += list(vals)
            if papel:
                par.append(papel)
        elif tipo == "u_doc":
            cond.append("(l.titular_doc_norm IN (%s) OR EXISTS (SELECT 1 FROM partes p WHERE p.lancamento_id=l.id AND p.doc_norm IN (%s)))" % (ph, ph))
            par += list(vals) * 2
        elif tipo == "u_nome":
            cond.append("(l.titular_nome_norm IN (%s) OR EXISTS (SELECT 1 FROM partes p WHERE p.lancamento_id=l.id AND p.nome_norm IN (%s)))" % (ph, ph))
            par += list(vals) * 2
        elif tipo == "u_pix":
            cond.append("(l.pix_chave IN (%s) OR EXISTS (SELECT 1 FROM partes p WHERE p.lancamento_id=l.id AND p.pix_chave IN (%s)))" % (ph, ph))
            par += list(vals) * 2
        elif tipo == "u_pessoa":
            docs, nomes = _dividir_pessoa(vals)
            sql, extra = _sql_pessoa(_papel(meta), docs, nomes)
            cond.append(sql)
            par += extra
    # Filtros salvos antes da unificação (CPF e nome em botões separados) continuam valendo.
    for chave, escopo, campo in (
            ("pessoa_doc", None, "doc"), ("pessoa_nome", None, "nome"),
            ("titular_doc", "titular", "doc"), ("titular_nome", "titular", "nome"),
            ("origem_doc", "origem", "doc"), ("origem_nome", "origem", "nome"),
            ("destino_doc", "destino", "doc"), ("destino_nome", "destino", "nome")):
        vals = f.get(chave)
        if not vals or chave == exceto:
            continue
        if campo == "doc":
            sql, extra = _sql_pessoa(escopo, list(vals), [])
        else:
            sql, extra = _sql_nome_legado(escopo, list(vals))
        cond.append(sql)
        par += extra
    for chave, expr in _FILTROS_LADO.items():
        vals = f.get(chave)
        if not vals or chave == exceto:
            continue
        ph = ",".join("?" * len(vals))
        cond.append("EXISTS (SELECT 1 FROM partes p WHERE p.lancamento_id=l.id AND %s IN (%s))" % (expr, ph))
        par += list(vals)
    if f.get("data_ini"):
        cond.append("l.data >= ?")
        par.append(f["data_ini"])
    if f.get("data_fim"):
        cond.append("l.data <= ?")
        par.append(f["data_fim"])
    for k, op in (("valor_min", ">="), ("valor_max", "<=")):
        if str(f.get(k) or "").strip():
            c = util.parse_valor(f[k])["centavos"]
            if c is not None:
                cond.append("l.valor_centavos %s ?" % op)
                par.append(c)
    if str(f.get("texto") or "").strip():
        t = "%" + util.normalizar_nome(f["texto"]) + "%"
        cond.append("(l.titular_nome_norm LIKE ? OR upper(COALESCE(l.descricao,'')) LIKE ? OR COALESCE(l.titular_doc_norm,'') LIKE ? "
                    "OR EXISTS (SELECT 1 FROM partes p WHERE p.lancamento_id=l.id AND (p.nome_norm LIKE ? OR COALESCE(p.doc_norm,'') LIKE ?)))")
        par += [t, t, "%" + util.so_digitos(f["texto"]) + "%" if util.so_digitos(f["texto"]) else t, t,
                "%" + util.so_digitos(f["texto"]) + "%" if util.so_digitos(f["texto"]) else t]
    if not f.get("incluir_consolidados"):
        cond.append("l.consolidado_em IS NULL")
    return " AND ".join(cond), par


def descrever_filtros(b, filtros):
    out = []
    f = filtros or {}
    for chave, meta in FACETA.items():
        rotulo = meta[1]
        if f.get(chave):
            vals = f[chave]
            if chave == "fonte":
                nomes = []
                for v in vals:
                    fo = b.q1("SELECT nome_original FROM fontes WHERE id=?", (int(v),))
                    nomes.append(fo["nome_original"] if fo else v)
                vals = nomes
            elif chave in ("pessoa", "titular", "origem_pessoa", "destino_pessoa"):
                vals = [_rotulo_filtro_pessoa(v) for v in vals]
            elif chave in ("pessoa_doc", "titular_doc", "cp_doc", "origem_doc", "destino_doc"):
                vals = [util.formatar_documento(v) for v in vals]
            elif chave in ("banco", "origem_banco", "destino_banco", "cp_banco"):
                vals = [bancos.rotulo_banco(v) for v in vals]
            elif chave in ("conta", "origem_conta", "destino_conta", "cp_conta"):
                vals = [bancos.rotulo_conta(v) for v in vals]
            elif chave == "natureza":
                vals = [ROTULO_NATUREZA.get(v, v) for v in vals]
            elif chave == "valor":
                fmt = []
                for v in vals:
                    try:
                        fmt.append(util.formatar_centavos(int(v)))
                    except (TypeError, ValueError):
                        fmt.append(v)
                vals = fmt
            out.append("%s: %s" % (rotulo, "; ".join(str(v) for v in vals)))
    if f.get("data_ini") or f.get("data_fim"):
        out.append("Período: %s a %s" % (f.get("data_ini") or "início", f.get("data_fim") or "fim"))
    if f.get("valor_min") or f.get("valor_max"):
        out.append("Valor: %s a %s" % (f.get("valor_min") or "-", f.get("valor_max") or "-"))
    if f.get("texto"):
        out.append("Texto: %s" % f["texto"])
    return out or ["Sem filtros (todos os registros do caso)"]


def _faceta_pessoa(b, caso_id, filtros, chave, rotulo, escopo, limite):
    """Uma pessoa por CPF/CNPJ (ou por nome, quando não há documento), com as outras grafias à parte."""
    w, par = _where(caso_id, filtros, exceto=chave)
    nucleo, params = [], []
    if escopo in (None, "titular"):
        nucleo.append(
            "SELECT CASE WHEN COALESCE(l.titular_doc_norm,'') NOT IN ('','(não informado)') "
            "THEN 'doc:'||l.titular_doc_norm ELSE 'nome:'||COALESCE(l.titular_nome_norm,'') END AS chave, "
            "COALESCE(l.titular_nome,'') AS nome, l.id AS lid FROM lancamentos l WHERE " + w)
        params += list(par)
    if escopo != "titular":
        papel = " AND p.papel=?" if escopo in ("origem", "destino") else ""
        nucleo.append(
            "SELECT CASE WHEN COALESCE(p.doc_norm,'') NOT IN ('','(não informado)') "
            "THEN 'doc:'||p.doc_norm ELSE 'nome:'||COALESCE(p.nome_norm,'') END AS chave, "
            "COALESCE(p.nome,'') AS nome, l.id AS lid FROM lancamentos l JOIN partes p ON p.lancamento_id=l.id WHERE %s%s" % (w, papel))
        params += list(par)
        if papel:
            params.append(escopo)
    base = ("SELECT * FROM (%s) WHERE chave NOT IN ('nome:','doc:','nome:(não informado)','doc:(não informado)')"
            % " UNION ALL ".join(nucleo))
    contagens = b.q("SELECT chave, COUNT(DISTINCT lid) AS n FROM (%s) GROUP BY chave ORDER BY n DESC, chave LIMIT %d"
                    % (base, limite), params)
    nomes = b.q("SELECT chave, nome, COUNT(DISTINCT lid) AS n FROM (%s) GROUP BY chave, nome" % base, params)
    por_nome = {}
    for r in nomes:
        por_nome.setdefault(r["chave"], []).append((r["n"] or 0, r["nome"] or ""))
    valores = []
    for r in contagens:
        lista = sorted(por_nome.get(r["chave"], []), key=lambda x: (-x[0], x[1]))
        principal = next((n for _, n in lista if n), "")
        doc = r["chave"][4:] if r["chave"].startswith("doc:") else ""
        outros = [n for _, n in lista if n and n != principal]
        item = {"valor": r["chave"], "rotulo": util.formatar_pessoa(principal, doc), "n": r["n"], "soma": None}
        if outros:
            item["tambem"] = "também: " + ", ".join(outros[:4])
        valores.append(item)
    return {"chave": chave, "rotulo": rotulo, "valores": valores, "truncado": len(valores) >= limite}


def facetas(b, caso_id, filtros, limite=5000):
    """Para cada faceta, todos os valores possíveis (até `limite`) com contagem sob os demais filtros."""
    caso_id = protocolo.escopo(b, caso_id)
    res = []
    wf, pf = util.sql_in("caso_id", caso_id)
    fontes = {str(r["id"]): r["nome_original"] for r in b.q("SELECT id, nome_original FROM fontes WHERE " + wf, pf)}
    remessas = {str(r["id"]): r["rotulo"] for r in b.q("SELECT id, rotulo FROM remessas WHERE " + wf, pf)}
    for chave, rotulo, tipo, expr, expr_rot, papel in FACETAS:
        if tipo == "u_pessoa":
            res.append(_faceta_pessoa(b, caso_id, filtros, chave, rotulo, papel, limite))
            continue
        w, par = _where(caso_id, filtros, exceto=chave)
        if chave in ("data", "mes"):
            ordem = "CASE WHEN v LIKE '(sem%' THEN 1 ELSE 0 END, v"
        else:
            ordem = "n DESC, CAST(v AS INTEGER) DESC" if chave == "valor" else "n DESC, v"
        extra_p = " AND p.papel=?" if (tipo == "p" and papel) else ""
        if tipo == "l":
            sql = ("SELECT %s AS v, %s AS r, COUNT(*) AS n, SUM(CASE WHEN l.situacao='aceito' THEN l.valor_centavos ELSE 0 END) AS s "
                   "FROM lancamentos l WHERE %s GROUP BY v ORDER BY %s LIMIT %d") % (expr, expr_rot or "NULL", w, ordem, limite)
        elif tipo == "p":
            sql = ("SELECT %s AS v, %s AS r, COUNT(DISTINCT l.id) AS n, NULL AS s FROM lancamentos l JOIN partes p ON p.lancamento_id=l.id "
                   "WHERE %s%s GROUP BY v ORDER BY %s LIMIT %d") % (expr, expr_rot or "NULL", w, extra_p, ordem, limite)
            if papel:
                par = par + [papel]
        else:
            col_l, col_p, col_lr, col_pr = {
                "u_doc": ("l.titular_doc_norm", "p.doc_norm", "l.titular_doc", "p.doc"),
                "u_nome": ("l.titular_nome_norm", "p.nome_norm", "l.titular_nome", "p.nome"),
                "u_pix": ("l.pix_chave", "p.pix_chave", "l.pix_chave", "p.pix_chave"),
            }[tipo]
            sql = ("SELECT v, MIN(r) AS r, COUNT(DISTINCT lid) AS n, NULL AS s FROM ("
                   "SELECT %s AS v, %s AS r, l.id AS lid FROM lancamentos l WHERE %s AND %s IS NOT NULL "
                   "UNION ALL SELECT %s, %s, l.id FROM lancamentos l JOIN partes p ON p.lancamento_id=l.id WHERE %s AND %s IS NOT NULL"
                   ") GROUP BY v ORDER BY %s LIMIT %d") % (col_l, col_lr, w, col_l, col_p, col_pr, w, col_p, ordem, limite)
            par = par + par
        valores = []
        for r in b.q(sql, par):
            rot = r["r"] or r["v"]
            if chave == "fonte":
                rot = fontes.get(r["v"], r["v"])
            elif chave == "remessa":
                rot = remessas.get(r["v"], r["v"])
            elif chave in ("pessoa_doc", "titular_doc", "cp_doc", "origem_doc", "destino_doc") and r["v"] and util.so_digitos(r["v"]) == r["v"]:
                rot = util.formatar_documento(r["v"])
            elif chave in ("banco", "origem_banco", "destino_banco", "cp_banco"):
                rot = bancos.rotulo_banco(r["v"])
            elif chave in ("conta", "origem_conta", "destino_conta", "cp_conta"):
                rot = bancos.rotulo_conta(r["v"])
            elif chave == "data":
                rot = util.data_br(r["v"])
            elif chave == "mes":
                rot = util.mes_br(r["v"])
            elif chave == "natureza":
                rot = ROTULO_NATUREZA.get(r["v"], r["v"])
            elif chave == "valor":
                try:
                    rot = util.formatar_centavos(int(r["v"]))
                except (TypeError, ValueError):
                    rot = r["v"]
            valores.append({"valor": r["v"], "rotulo": rot, "n": r["n"], "soma": r["s"]})
        res.append({"chave": chave, "rotulo": rotulo, "valores": valores, "truncado": len(valores) >= limite})
    return res


def _ranking(b, w, par, natureza, filtros, limite=10):
    sql = ("SELECT COALESCE(p.doc_norm, 'NOME:'||COALESCE(p.nome_norm,'?')) AS k, MIN(p.nome) AS nome, MIN(p.doc) AS doc, "
           "COUNT(DISTINCT l.id) AS n, SUM(CASE WHEN l.parcelas_estado='conferidas' THEN p.valor_centavos ELSE l.valor_centavos END) AS s "
           "FROM lancamentos l JOIN partes p ON p.lancamento_id=l.id "
           "WHERE %s AND l.situacao='aceito' AND l.natureza=? AND l.parcelas_estado IN ('conferidas','unica') "
           "GROUP BY k ORDER BY s DESC LIMIT %d") % (w, limite)
    linhas = b.q(sql, par + [natureza])
    nd = b.q1("SELECT COUNT(*) AS n, COALESCE(SUM(l.valor_centavos),0) AS s FROM lancamentos l WHERE %s AND l.situacao='aceito' "
              "AND l.natureza=? AND l.parcelas_estado IN ('divergentes','incompletas')" % w, par + [natureza])
    sem = b.q1("SELECT COUNT(*) AS n, COALESCE(SUM(l.valor_centavos),0) AS s FROM lancamentos l WHERE %s AND l.situacao='aceito' "
               "AND l.natureza=? AND l.parcelas_estado='sem_parcelas'" % w, par + [natureza])
    return {"itens": [{"nome": r["nome"], "doc": r["doc"], "n": r["n"], "soma": r["s"], "soma_fmt": util.formatar_centavos(r["s"])}
                      for r in linhas],
            "nao_distribuido": {"n": nd["n"], "soma": nd["s"], "soma_fmt": util.formatar_centavos(nd["s"])},
            "sem_contraparte": {"n": sem["n"], "soma": sem["s"], "soma_fmt": util.formatar_centavos(sem["s"])}}


def totais(b, caso_id, filtros):
    caso_id = protocolo.escopo(b, caso_id)
    w, par = _where(caso_id, filtros)
    t = b.q1("SELECT "
             "COALESCE(SUM(CASE WHEN l.situacao='aceito' AND l.natureza='C' THEN l.valor_centavos END),0) AS cred, "
             "SUM(CASE WHEN l.situacao='aceito' AND l.natureza='C' THEN 1 ELSE 0 END) AS n_cred, "
             "COALESCE(SUM(CASE WHEN l.situacao='aceito' AND l.natureza='D' THEN l.valor_centavos END),0) AS deb, "
             "SUM(CASE WHEN l.situacao='aceito' AND l.natureza='D' THEN 1 ELSE 0 END) AS n_deb, "
             "SUM(CASE WHEN l.situacao='pendente' THEN 1 ELSE 0 END) AS n_pend, "
             "COALESCE(SUM(CASE WHEN l.situacao='pendente' THEN l.valor_centavos END),0) AS pend, "
             "SUM(CASE WHEN l.situacao='rejeitado' THEN 1 ELSE 0 END) AS n_rej, COUNT(*) AS n, "
             "MIN(l.data) AS dmin, MAX(l.data) AS dmax, COUNT(DISTINCT l.fonte_id) AS n_fontes "
             "FROM lancamentos l WHERE " + w, par)
    for k in ("n_cred", "n_deb", "n_pend", "n_rej"):
        t[k] = t[k] or 0
    out = {
        "creditos": t["cred"], "creditos_fmt": util.formatar_centavos(t["cred"]), "n_creditos": t["n_cred"],
        "debitos": t["deb"], "debitos_fmt": util.formatar_centavos(t["deb"]), "n_debitos": t["n_deb"],
        "pendentes": t["pend"], "pendentes_fmt": util.formatar_centavos(t["pend"]), "n_pendentes": t["n_pend"],
        "n_rejeitados": t["n_rej"], "n_registros": t["n"], "periodo": [t["dmin"], t["dmax"]], "n_fontes": t["n_fontes"],
        "origens": _ranking(b, w, par, "C", filtros), "destinos": _ranking(b, w, par, "D", filtros),
        "avisos": [],
    }
    f = filtros or {}
    chaves_pessoa = ("cp_doc", "cp_nome", "pessoa_doc", "pessoa_nome", "origem_doc", "destino_doc",
                     "origem_nome", "destino_nome", "pessoa", "titular", "origem_pessoa", "destino_pessoa")
    if any(f.get(k) for k in chaves_pessoa):
        cond, cpar = [], []
        for chave, col in (("cp_doc", "p.doc_norm"), ("cp_nome", "p.nome_norm"), ("pessoa_doc", "p.doc_norm"), ("pessoa_nome", "p.nome_norm"),
                           ("origem_doc", "p.doc_norm"), ("destino_doc", "p.doc_norm"), ("origem_nome", "p.nome_norm"), ("destino_nome", "p.nome_norm")):
            if f.get(chave):
                cond.append("%s IN (%s)" % (col, ",".join("?" * len(f[chave]))))
                cpar += list(f[chave])
        for chave, escopo in (("pessoa", None), ("titular", "titular"), ("origem_pessoa", "origem"), ("destino_pessoa", "destino")):
            if f.get(chave):
                docs, nomes = _dividir_pessoa(f[chave])
                sql, extra = _sql_pessoa(escopo, docs, nomes)
                cond.append(sql)
                cpar += extra
        sql = ("SELECT l.natureza AS nat, SUM(CASE WHEN l.parcelas_estado='conferidas' THEN p.valor_centavos ELSE l.valor_centavos END) AS s "
               "FROM lancamentos l JOIN partes p ON p.lancamento_id=l.id WHERE %s AND l.situacao='aceito' "
               "AND l.parcelas_estado IN ('conferidas','unica') AND (%s) GROUP BY l.natureza") % (w, " OR ".join(cond))
        atrib = {r["nat"]: r["s"] for r in b.q(sql, par + cpar)}
        out["atribuivel_contrapartes"] = {"C": util.formatar_centavos(atrib.get("C", 0)), "D": util.formatar_centavos(atrib.get("D", 0))}
        out["avisos"].append("Com filtro de quem enviou ou recebeu, os totais mostram o valor integral dos lançamentos em que a pessoa aparece. "
                             "O valor atribuível às pessoas selecionadas (somente parcelas conferidas) é %s em créditos e %s em débitos."
                             % (out["atribuivel_contrapartes"]["C"], out["atribuivel_contrapartes"]["D"]))
    contas = b.q("SELECT COALESCE(l.banco,'?')||' | ag '||COALESCE(l.agencia,'?')||' | conta '||COALESCE(l.conta,'?') AS conta, "
                 "MIN(l.titular_nome) AS titular, "
                 "COALESCE(SUM(CASE WHEN l.situacao='aceito' AND l.natureza='C' THEN l.valor_centavos END),0) AS c, "
                 "COALESCE(SUM(CASE WHEN l.situacao='aceito' AND l.natureza='D' THEN l.valor_centavos END),0) AS d, COUNT(*) AS n "
                 "FROM lancamentos l WHERE %s GROUP BY conta ORDER BY n DESC LIMIT 50" % w, par)
    out["por_conta"] = [dict(r, c_fmt=util.formatar_centavos(r["c"]), d_fmt=util.formatar_centavos(r["d"]),
                             conta=bancos.rotulo_conta(r["conta"])) for r in contas]
    if len(contas) > 1:
        out["avisos"].append("A seleção reúne %d contas. Se houver transferências entre elas, a mesma operação pode aparecer como "
                             "débito em uma e crédito em outra; o total geral não elimina essa repetição." % len(contas))
    wd, pd = util.sql_in("d.caso_id", caso_id)
    dup = b.q1("SELECT COUNT(*) AS n FROM duplicatas d WHERE " + wd + " AND d.estado='pendente' AND "
               "(d.lanc_a IN (SELECT l.id FROM lancamentos l WHERE %s) OR d.lanc_b IN (SELECT l.id FROM lancamentos l WHERE %s))" % (w, w),
               pd + par + par)
    if dup["n"]:
        out["avisos"].append("%d par(es) de duplicatas prováveis ainda sem revisão envolvem registros desta seleção." % dup["n"])
    if t["n_pend"]:
        out["avisos"].append("%d registro(s) pendente(s) (%s) estão fora dos totais; veja o motivo em Detalhes." % (t["n_pend"], out["pendentes_fmt"]))
    nd = out["origens"]["nao_distribuido"]["n"] + out["destinos"]["nao_distribuido"]["n"]
    if nd:
        out["avisos"].append("%d lançamento(s) com parcelas divergentes ou incompletas não foram distribuídos entre quem enviou e quem recebeu." % nd)
    return out


def registros(b, caso_id, filtros, limite=500, deslocamento=0, ordem="data"):
    caso_id = protocolo.escopo(b, caso_id)
    w, par = _where(caso_id, filtros)
    ordens = {"data": "l.data, l.hora, l.id", "valor": "l.valor_centavos DESC, l.id", "linha": "l.fonte_id, l.local, l.linha"}
    linhas = b.q("SELECT l.id, l.data, l.hora, l.fuso, l.natureza, l.valor_centavos, l.situacao, l.motivo, l.titular_nome, "
                 "l.titular_doc, l.banco, l.agencia, l.conta, l.descricao, l.tipo_operacao, l.pix_chave, l.ip, l.local, l.linha, "
                 "l.fonte_id, l.parcelas_estado, l.status_origem, l.chave_local, f.nome_original AS fonte_nome, f.sha256 "
                 "FROM lancamentos l JOIN fontes f ON f.id=l.fonte_id WHERE %s ORDER BY %s LIMIT ? OFFSET ?"
                 % (w, ordens.get(ordem, ordens["data"])), par + [limite, deslocamento])
    ids = [r["id"] for r in linhas]
    partes = {}
    if ids:
        for p in b.q("SELECT lancamento_id, papel, nome, doc, banco, agencia, conta, pix_chave, valor_centavos FROM partes "
                     "WHERE lancamento_id IN (%s) ORDER BY lancamento_id, ordem" % ",".join("?" * len(ids)), ids):
            partes.setdefault(p["lancamento_id"], []).append(p)
    for r in linhas:
        r["valor_fmt"] = util.formatar_centavos(r["valor_centavos"])
        r["banco_rotulo"] = bancos.rotulo_banco(r.get("banco") or "")
        r["natureza_rotulo"] = ROTULO_NATUREZA.get(r.get("natureza"), r.get("natureza") or "?")
        r["partes"] = [_enfeitar_parte(dict(p)) for p in partes.get(r["id"], [])]
    total = b.q1("SELECT COUNT(*) AS n FROM lancamentos l WHERE " + w, par)["n"]
    return {"linhas": linhas, "total": total, "limite": limite, "deslocamento": deslocamento}


def detalhe(b, lanc_id):
    l = b.q1("SELECT l.*, f.nome_original AS fonte_nome, f.sha256, f.caminho_no_pacote, f.pai_id, r.rotulo AS remessa "
             "FROM lancamentos l JOIN fontes f ON f.id=l.fonte_id LEFT JOIN remessas r ON r.id=l.remessa_id WHERE l.id=?", (lanc_id,))
    if not l:
        return None
    l["valor_fmt"] = util.formatar_centavos(l["valor_centavos"])
    l["banco_rotulo"] = bancos.rotulo_banco(l.get("banco") or "")
    l["natureza_rotulo"] = ROTULO_NATUREZA.get(l.get("natureza"), l.get("natureza") or "?")
    l["partes"] = b.q("SELECT * FROM partes WHERE lancamento_id=? ORDER BY ordem", (lanc_id,))
    for p in l["partes"]:
        p["valor_fmt"] = util.formatar_centavos(p["valor_centavos"])
        _enfeitar_parte(p)
    l["duplicatas"] = b.q("SELECT * FROM duplicatas WHERE lanc_a=? OR lanc_b=?", (lanc_id, lanc_id))
    return l


def exportar_csv(b, caso_id, filtros, limite=200000):
    caso_id = protocolo.escopo(b, caso_id)
    w, par = _where(caso_id, dict(filtros or {}, incluir_consolidados=True))
    saida = io.StringIO()
    wr = csv.writer(saida, delimiter=";")
    wr.writerow(["id", "data", "data_iso", "hora", "fuso", "natureza", "valor", "situacao", "motivo", "consolidado_em",
                 "pessoa", "titular", "cpf_cnpj_titular",
                 "banco", "agencia", "conta", "descricao", "tipo_operacao", "chave_pix", "ip", "origem_destino (papel|nome|doc|banco|ag|conta|parcela)",
                 "estado_parcelas", "arquivo", "sha256", "local", "linha", "chave_local"])
    for r in b.q("SELECT l.*, f.nome_original, f.sha256 FROM lancamentos l JOIN fontes f ON f.id=l.fonte_id WHERE %s "
                 "ORDER BY l.data, l.hora, l.id LIMIT ?" % w, par + [limite]):
        ps = b.q("SELECT * FROM partes WHERE lancamento_id=? ORDER BY ordem", (r["id"],))
        cps = " || ".join("%s|%s|%s|%s|%s|%s|%s" % (p["papel"], p["nome"] or "", p["doc"] or "", p["banco"] or "", p["agencia"] or "",
                                                     p["conta"] or "", util.formatar_centavos(p["valor_centavos"])) for p in ps)
        wr.writerow([r["id"], util.data_br(r["data"]), r["data"], r["hora"], r["fuso"], r["natureza"], util.formatar_centavos(r["valor_centavos"]), r["situacao"],
                     r["motivo"], r["consolidado_em"], util.formatar_pessoa(r["titular_nome"], r["titular_doc"]),
                     r["titular_nome"], r["titular_doc"], r["banco"], r["agencia"], r["conta"],
                     r["descricao"], r["tipo_operacao"], r["pix_chave"], r["ip"], cps, r["parcelas_estado"], r["nome_original"],
                     r["sha256"], r["local"], r["linha"], r["chave_local"]])
    return "\ufeff" + saida.getvalue()


# ---------------------------------------------------------------- pesquisa geral (todos os documentos)

ROTULO_TABELA = {
    "lancamentos": "Extrato (lançamento)", "partes": "Extrato (origem/destino)", "titulares": "Cadastro / titulares",
    "acessos": "Acesso / IP / geolocalização", "paginas": "Texto de PDF", "rif_comunicacoes": "RIF - comunicação",
    "rif_envolvidos": "RIF - envolvido",
}


def facetas_identificadores(b, caso_id, busca=None, tabelas=None, limite=5000):
    caso_id = protocolo.escopo(b, caso_id)
    w0, par = util.sql_in("caso_id", caso_id)
    cond = [w0]
    if busca:
        cond.append("(valor_norm LIKE ? OR upper(valor_original) LIKE ?)")
        t = "%" + str(busca).strip().upper() + "%"
        par += ["%" + (util.so_digitos(busca) or util.normalizar_nome(busca) or busca) + "%", t]
    if tabelas:
        cond.append("tabela IN (%s)" % ",".join("?" * len(tabelas)))
        par += list(tabelas)
    out = []
    for tipo, rotulo in identificadores.TIPOS.items():
        linhas = b.q("SELECT valor_norm AS v, MIN(valor_original) AS r, COUNT(*) AS n, COUNT(DISTINCT fonte_id) AS nf, "
                     "GROUP_CONCAT(DISTINCT tabela) AS tabs FROM ocorrencias_ident WHERE %s AND tipo=? "
                     "GROUP BY valor_norm ORDER BY n DESC, v LIMIT %d" % (" AND ".join(cond), limite), par + [tipo])
        if not linhas:
            continue
        for r in linhas:
            if tipo in ("cpf", "cnpj"):
                r["r"] = util.formatar_documento(r["v"])
            elif tipo in ("banco", "conta"):
                r["r"] = bancos.rotulo_conta(r["r"] or r["v"])
            r["origens"] = [ROTULO_TABELA.get(t, t) for t in (r.pop("tabs") or "").split(",") if t]
        out.append({"tipo": tipo, "rotulo": rotulo, "valores": linhas, "truncado": len(linhas) >= limite})
    return out


def _contexto(b, tabela, reg_id):
    if tabela == "lancamentos":
        r = b.q1("SELECT data, hora, natureza, valor_centavos, titular_nome, descricao FROM lancamentos WHERE id=?", (reg_id,))
        if r:
            return "%s %s %s %s - %s - %s" % (r["data"] or "", r["hora"] or "", r["natureza"] or "?", util.formatar_centavos(r["valor_centavos"]),
                                             r["titular_nome"] or "", r["descricao"] or "")
    if tabela == "partes":
        r = b.q1("SELECT p.papel, p.nome, p.valor_centavos, l.data, l.natureza, l.valor_centavos AS vl, l.titular_nome, l.id AS lid "
                 "FROM partes p JOIN lancamentos l ON l.id=p.lancamento_id WHERE p.id=?", (reg_id,))
        if r:
            return "%s de lançamento %s %s %s (titular %s); parcela %s [lançamento %d]" % (
                ROTULO_PAPEL.get(r["papel"], r["papel"]), r["data"] or "", r["natureza"] or "?", util.formatar_centavos(r["vl"]), r["titular_nome"] or "?",
                util.formatar_centavos(r["valor_centavos"]) or "não informada", r["lid"])
    if tabela == "acessos":
        r = b.q1("SELECT * FROM acessos WHERE id=?", (reg_id,))
        if r:
            return "%s %s %s IP %s %s %s %s" % (r["data"] or "", r["hora"] or "", r["fuso"] or "", r["ip"] or "-",
                                                ("lat/long %s,%s" % (r["latitude"], r["longitude"])) if r["latitude"] else "",
                                                r["cidade"] or "", r["evento"] or "")
    if tabela == "titulares":
        r = b.q1("SELECT * FROM titulares WHERE id=?", (reg_id,))
        if r:
            return "%s (%s) vínculo %s, banco %s ag %s conta %s" % (r["nome"], r["doc"], r["tipo_vinculo"] or "?", bancos.rotulo_banco(r["banco"] or "?"),
                                                                    r["agencia"] or "?", r["conta"] or "?")
    if tabela == "paginas":
        r = b.q1("SELECT pagina FROM paginas WHERE id=?", (reg_id,))
        if r:
            return "página %d do PDF" % r["pagina"]
    if tabela == "rif_envolvidos":
        r = b.q1("SELECT * FROM rif_envolvidos WHERE id=?", (reg_id,))
        if r:
            return "Comunicação %s: %s (%s), %s" % (r["id_comunicacao"], r["nome"], r["doc"], r["tipo_envolvido"] or "")
    if tabela == "rif_comunicacoes":
        r = b.q1("SELECT * FROM rif_comunicacoes WHERE id=?", (reg_id,))
        if r:
            return "Comunicação %s de %s, recebida %s" % (r["id_comunicacao"], r["comunicante_nome"] or "?", r["data_recebimento"] or "?")
    return ""


def ocorrencias(b, caso_id, selecionados, limite=3000):
    caso_id = protocolo.escopo(b, caso_id)
    if not selecionados:
        return []
    cond = " OR ".join("(o.tipo=? AND o.valor_norm=?)" for _ in selecionados)
    wo, po = util.sql_in("o.caso_id", caso_id)
    par = list(po)
    for s in selecionados:
        par += [s["tipo"], s["valor"]]
    linhas = b.q("SELECT o.*, f.nome_original AS fonte_nome, f.sha256 FROM ocorrencias_ident o JOIN fontes f ON f.id=o.fonte_id "
                 "WHERE " + wo + " AND (%s) ORDER BY o.tipo, o.valor_norm, o.fonte_id, o.local, o.linha LIMIT ?" % cond, par + [limite])
    for r in linhas:
        r["origem"] = ROTULO_TABELA.get(r["tabela"], r["tabela"])
        r["contexto"] = _contexto(b, r["tabela"], r["registro_id"])
    return linhas


# ---------------------------------------------------------------- acessos (IP / geolocalização)

FACETAS_ACESSO = [("ip", "IP"), ("data", "Data"), ("cidade", "Cidade"), ("uf", "UF"), ("dispositivo", "Dispositivo"),
                  ("evento", "Evento"), ("pessoa", "Pessoa"), ("banco", "Banco"), ("fonte_id", "Arquivo")]


def _where_acessos(caso_id, filtros, exceto=None):
    w0, par = util.sql_in("a.caso_id", caso_id)
    cond, par = [w0], par
    for k, _ in FACETAS_ACESSO:
        vals = (filtros or {}).get(k)
        if vals and k != exceto:
            if k == "pessoa":
                docs, nomes = _dividir_pessoa(vals)
                alt, ap = [], []
                if docs:
                    alt.append("norm_doc(a.doc) IN (%s)" % ",".join("?" * len(docs)))
                    ap += docs
                if nomes:
                    alt.append("(%s AND norm_nome(a.nome) IN (%s))" % (_sem_doc("norm_doc(a.doc)"), ",".join("?" * len(nomes))))
                    ap += list(nomes)
                if alt:
                    cond.append("(" + " OR ".join(alt) + ")")
                    par += ap
            else:
                cond.append("COALESCE(CAST(a.%s AS TEXT),'(vazio)') IN (%s)" % (k, ",".join("?" * len(vals))))
                par += list(vals)
    for legado, expr in (("nome", "upper(COALESCE(a.nome,''))"), ("doc", "COALESCE(a.doc,'')")):
        vals = (filtros or {}).get(legado)
        if vals and legado != exceto:
            cond.append("%s IN (%s)" % (expr, ",".join("?" * len(vals))))
            par += [v.upper() if legado == "nome" else v for v in vals]
    f = filtros or {}
    if f.get("data_ini"):
        cond.append("a.data >= ?")
        par.append(f["data_ini"])
    if f.get("data_fim"):
        cond.append("a.data <= ?")
        par.append(f["data_fim"])
    return " AND ".join(cond), par


def where_lancamentos(b, caso_id, filtros):
    """(SQL, parâmetros) dos lançamentos do caso. A tabela tem o apelido `l`."""
    return _where(protocolo.escopo(b, caso_id), filtros)


def datas(b, caso_id, origem="tudo"):
    """Dias que existem no caso, para o calendário. origem: lancamentos, acessos ou tudo."""
    caso_id = protocolo.escopo(b, caso_id)
    por = {}

    def dia(chave):
        return por.setdefault(chave, {"data": chave, "n_lanc": 0, "cred": 0, "deb": 0, "n_acessos": 0, "n_geo": 0})

    if origem in ("lancamentos", "tudo"):
        w, par = _where(caso_id, {})
        for r in b.q("SELECT l.data AS d, "
                     "SUM(CASE WHEN l.situacao='aceito' AND l.natureza='C' THEN 1 ELSE 0 END) AS nc, "
                     "SUM(CASE WHEN l.situacao='aceito' AND l.natureza='D' THEN 1 ELSE 0 END) AS nd, "
                     "COALESCE(SUM(CASE WHEN l.situacao='aceito' AND l.natureza='C' THEN l.valor_centavos END),0) AS cred, "
                     "COALESCE(SUM(CASE WHEN l.situacao='aceito' AND l.natureza='D' THEN l.valor_centavos END),0) AS deb, "
                     "COUNT(*) AS n FROM lancamentos l WHERE %s AND l.data IS NOT NULL AND l.data!='' GROUP BY l.data" % w, par):
            item = dia(r["d"])
            item["n_lanc"] = r["n"]
            item["cred"] = r["cred"]
            item["deb"] = r["deb"]
    if origem in ("acessos", "tudo"):
        w, par = _where_acessos(caso_id, {})
        for r in b.q("SELECT a.data AS d, COUNT(*) AS n, SUM(CASE WHEN a.lat_num IS NOT NULL THEN 1 ELSE 0 END) AS geo "
                     "FROM acessos a WHERE %s AND a.data IS NOT NULL AND a.data!='' GROUP BY a.data" % w, par):
            item = dia(r["d"])
            item["n_acessos"] = r["n"]
            item["n_geo"] = r["geo"] or 0
    return [por[k] for k in sorted(por)]


def where_acessos(b, caso_id, filtros):
    """(SQL, parâmetros) dos acessos, IPs e geolocalizações. A tabela tem o apelido `a`."""
    return _where_acessos(protocolo.escopo(b, caso_id), filtros)


def acessos(b, caso_id, filtros, limite=2000):
    caso_id = protocolo.escopo(b, caso_id)
    wf, pf = util.sql_in("caso_id", caso_id)
    fontes = {str(r["id"]): r["nome_original"] for r in b.q("SELECT id, nome_original FROM fontes WHERE " + wf, pf)}
    facs = []
    for k, rot in FACETAS_ACESSO:
        w, par = _where_acessos(caso_id, filtros, exceto=k)
        if k == "pessoa":
            rows = b.q("SELECT COALESCE(a.doc,'') AS doc, COALESCE(a.nome,'') AS nome, COUNT(*) AS n "
                       "FROM acessos a WHERE %s GROUP BY doc, nome" % w, par)
            grupos = {}
            for r in rows:
                docn = util.norm_doc(r["doc"]) or ""
                if docn:
                    chave = "doc:" + docn
                elif (r["nome"] or "").strip():
                    chave = "nome:" + (util.normalizar_nome(r["nome"]) or r["nome"])
                else:
                    continue
                g = grupos.setdefault(chave, {"n": 0, "nomes": {}})
                g["n"] += r["n"]
                if r["nome"]:
                    g["nomes"][r["nome"]] = g["nomes"].get(r["nome"], 0) + r["n"]
            valores = []
            for chave, g in sorted(grupos.items(), key=lambda kv: (-kv[1]["n"], kv[0]))[:5000]:
                ordenados = sorted(g["nomes"].items(), key=lambda x: (-x[1], x[0]))
                nome = ordenados[0][0] if ordenados else ""
                doc = chave[4:] if chave.startswith("doc:") else ""
                item = {"valor": chave, "rotulo": util.formatar_pessoa(nome, doc), "n": g["n"]}
                outros = [n for n, _ in ordenados[1:5]]
                if outros:
                    item["tambem"] = "também: " + ", ".join(outros)
                valores.append(item)
            facs.append({"chave": k, "rotulo": rot, "valores": valores})
            continue
        vals = b.q("SELECT COALESCE(CAST(a.%s AS TEXT),'(vazio)') AS v, COUNT(*) AS n FROM acessos a WHERE %s GROUP BY v "
                   "ORDER BY n DESC, v LIMIT 5000" % (k, w), par)
        for v in vals:
            if k == "fonte_id":
                v["rotulo"] = fontes.get(v["v"], v["v"])
            elif k == "banco":
                v["rotulo"] = bancos.rotulo_banco(v["v"])
            elif k == "data" and v["v"] not in ("(vazio)", ""):
                v["rotulo"] = util.data_br(v["v"])
            else:
                v["rotulo"] = v["v"]
        facs.append({"chave": k, "rotulo": rot, "valores": [{"valor": v["v"], "rotulo": v["rotulo"], "n": v["n"]} for v in vals]})
    w, par = _where_acessos(caso_id, filtros)
    linhas = b.q("SELECT a.*, f.nome_original AS fonte_nome, f.sha256 FROM acessos a JOIN fontes f ON f.id=a.fonte_id WHERE %s "
                 "ORDER BY a.data, a.hora, a.id LIMIT ?" % w, par + [limite])
    total = b.q1("SELECT COUNT(*) AS n FROM acessos a WHERE " + w, par)["n"]
    return {"facetas": facs, "linhas": linhas, "total": total}
