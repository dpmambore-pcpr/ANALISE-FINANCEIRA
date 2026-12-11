"""Reconhece o arquivo pelo conteúdo e pelo perfil, para o analista só confirmar."""

import json
import os
import zipfile

from . import adaptadores, util

LIXO = ("thumbs.db", "desktop.ini", ".ds_store")


def eh_lixo(nome):
    base = os.path.basename(str(nome or "").replace("\\", "/")).lower()
    if base in LIXO or base.startswith("~$") or base.startswith(".~lock"):
        return True
    return "__macosx/" in str(nome or "").replace("\\", "/").lower()


def tipo_real(caminho):
    with open(caminho, "rb") as f:
        magia = f.read(8)
        resto = f.read(4096)
    if magia.startswith(b"PK"):
        try:
            with zipfile.ZipFile(caminho) as z:
                nomes = set(z.namelist())
        except zipfile.BadZipFile:
            return "zip"
        if "[Content_Types].xml" in nomes and any(n.startswith("word/") for n in nomes):
            return "docx"
        if "[Content_Types].xml" in nomes and any(n.startswith("xl/") for n in nomes):
            return "xlsx"
        if "mimetype" in nomes:
            return "ods"
        return "zip"
    if magia.startswith(b"%PDF"):
        return "pdf"
    amostra = (magia + resto).lstrip().lower()
    if amostra.startswith(b"<html") or b"<table" in amostra[:500]:
        return "html_xls"
    if amostra.startswith(b"<?xml") or amostra.startswith(b"<workbook"):
        return "xml2003"
    if magia.startswith(b"\xd0\xcf\x11\xe0"):
        return "xls_biff"
    if amostra.startswith(b"{") or amostra.startswith(b"["):
        return "json"
    if magia.startswith(b"\x89PNG") or magia.startswith(b"\xff\xd8"):
        return "imagem"
    return "delimitado"


def _nota(perfil, cabecalho, nome):
    det = perfil.get("deteccao") or {}
    norm = [util.normalizar_cabecalho(c) for c in cabecalho]
    pontos, motivos = 0.0, []
    exigidas = [util.normalizar_cabecalho(c) for c in det.get("cabecalho_igual") or perfil.get("colunas_obrigatorias") or []]
    if exigidas:
        acertos = sum(1 for c in exigidas if c in norm)
        pontos += acertos / len(exigidas)
        if acertos == len(exigidas):
            motivos.append("cabeçalho igual ao perfil %s" % perfil.get("nome", ""))
    if not exigidas and not det:
        return 0, []
    if det.get("nome_arquivo"):
        import re
        if re.search(det["nome_arquivo"], nome or "", re.I):
            pontos += 0.4
            motivos.append("o nome do arquivo combina com o perfil")
    minimo = det.get("pontuacao_minima", 0.8 if exigidas else 1)
    return pontos, motivos if pontos >= minimo else []


def avaliar(b, cabecalho, nome="", caminho_no_pacote=None):
    """Devolve o melhor perfil, ou o palpite genérico, com a confiança e os motivos em português."""
    if eh_lixo(nome):
        return {"tipo": "ignorado", "adaptador": None, "confianca": "alta", "motivos": ["ignorado: arquivo temporário"]}
    melhor, nota, motivos = None, 0, []
    for p in adaptadores.perfis_embutidos():
        n, m = _nota(p, cabecalho, nome or "")
        if n > nota and m:
            melhor, nota, motivos = p, n, m
    if melhor:
        return {"tipo": melhor.get("adaptador"), "adaptador": melhor.get("adaptador"),
                "perfil": {"id": melhor.get("id") or melhor.get("nome"), "nome": melhor.get("nome")},
                "banco": (melhor.get("fixos") or {}).get("banco") or melhor.get("instituicao"),
                "confianca": "alta" if nota >= 0.8 else "media", "motivos": motivos,
                "mapeamento": melhor.get("mapeamento") or {}}
    tipo = adaptadores.adivinhar_tipo(cabecalho)
    return {"tipo": tipo, "adaptador": tipo if tipo in ("extrato", "acessos", "cadastro", "rif") else "extrato",
            "perfil": None, "confianca": "baixa", "motivos": ["nenhum perfil conhecido; vale conferir as colunas"],
            "mapeamento": {}}
