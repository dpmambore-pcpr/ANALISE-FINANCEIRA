"""Registro das rotas do servidor local.

Separado de servidor.py para que mapa, IPs e pacotes declarem as suas rotas no próprio módulo.
"""

import re

ROTAS = []


def rota(metodo, padrao):
    def dec(f):
        ROTAS.append((metodo, re.compile("^" + padrao + "$"), f))
        return f
    return dec
