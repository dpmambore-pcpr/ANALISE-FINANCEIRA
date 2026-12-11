"""Datas brasileiras, pessoa unificada e migração do banco antigo."""
import os
import sqlite3
import tempfile
import unittest

from financeira import util
from financeira.banco import Banco


class DatasBR(unittest.TestCase):
    def test_data_e_mes(self):
        self.assertEqual(util.data_br("2026-08-11"), "11/08/2026")
        self.assertEqual(util.mes_br("2026-08"), "ago/2026")
        self.assertEqual(util.mes_br("2026-12-25"), "dez/2026")

    def test_fuso_e_pessoa(self):
        self.assertEqual(util.fuso_minutos("UTC-03:00"), -180)
        self.assertEqual(util.para_utc("2026-08-11", "08:29:24", "UTC-03:00"), "2026-08-11T11:29:24Z")
        self.assertIn("11/08/2026", util.data_hora_br("2026-08-11", "08:29:24", "UTC-03:00"))
        self.assertIn("sem CPF/CNPJ", util.formatar_pessoa("PESSOA SEM DOCUMENTO", ""))
        self.assertEqual(util.formatar_pessoa("", "00000000191"), "000.000.001-91")
        self.assertIn("—", util.formatar_pessoa("PESSOA ALFA", "00000000272"))

    def test_conta_e_cep(self):
        self.assertEqual(util.casar_conta("001", "4321", "98765", "001", "4321", "98765-4"), "igual")
        self.assertEqual(util.casar_conta("001", "4321", "98765", "001", "4321", "987650"), "SIMBA com DV")
        self.assertEqual(util.formatar_cep("1310100"), "01310-100")

    def test_banco_antigo_ganha_colunas(self):
        pasta = tempfile.mkdtemp()
        caminho = os.path.join(pasta, "antigo.sqlite")
        con = sqlite3.connect(caminho)
        con.execute("CREATE TABLE acessos (id INTEGER PRIMARY KEY, caso_id INTEGER, data TEXT, hora TEXT, ip TEXT)")
        con.commit()
        con.close()
        b = Banco(caminho)
        try:
            cols = {r[1] for r in b.con.execute("PRAGMA table_info(acessos)")}
            for nome in ("lat_num", "lon_num", "marcas", "data_hora_utc", "tipo_registro"):
                self.assertIn(nome, cols)
            tabelas = {r[0] for r in b.con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for nome in ("sessoes", "vinculos_lanc_sessao", "ip_info", "agencias_ref", "contas_ref"):
                self.assertIn(nome, tabelas)
        finally:
            b.fechar()


if __name__ == "__main__":
    unittest.main()
