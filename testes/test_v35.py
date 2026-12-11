"""Calendário, mapa, IPs e planilha de ofícios com os exemplos fictícios."""
import csv
import io
import os
import unittest

from financeira import geo, ipinfo, oficios, pesquisa
from testes.base import CasoTeste, exemplo

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Coordenada(unittest.TestCase):
    def test_bradesco_reconstruida(self):
        lat, lon, marcas = geo.bradesco_sadifpix(".240459123456", ".523830654321")
        self.assertAlmostEqual(lat, -24.0459123456)
        self.assertAlmostEqual(lon, -52.3830654321)
        self.assertIn("formato_reconstruido", marcas)
        self.assertIn("sinal_inferido", marcas)

    def test_sem_gps(self):
        lat, lon, marcas = geo.bradesco_sadifpix(".000000000000", ".000000000000")
        self.assertIsNone(lat)
        self.assertIn("sem_gps", marcas)


class IP(unittest.TestCase):
    def test_classes(self):
        self.assertEqual(ipinfo.classificar("10.222.177.4")["classe"], "privado")
        self.assertEqual(ipinfo.classificar("100.64.1.1")["classe"], "cgnat")
        doc = ipinfo.classificar("203.0.113.45")
        self.assertEqual(doc["classe"], "documentacao")
        self.assertEqual(doc["publico"], 0)
        self.assertEqual(ipinfo.classificar("203.0.113.45", True)["publico"], 1)
        v6 = ipinfo.classificar("2001:db8:9926:cfaf::1")
        self.assertEqual(v6["classe"], "documentacao")
        self.assertTrue(v6["prefixo64"])


class TelasNovas(CasoTeste):
    def test_datas_do_extrato(self):
        self.importar_tabela(exemplo("EXEMPLO_FICTICIO_extrato.csv"))
        dias = pesquisa.datas(self.app.b, self.caso, "lancamentos")
        chaves = {d["data"] for d in dias}
        self.assertIn("2026-03-01", chaves)
        self.assertTrue(all(d["n_lanc"] >= 1 for d in dias))

    def test_mapa_e_oficios(self):
        self.importar_tabela(exemplo("EXEMPLO_FICTICIO_acessos_ip_geo.csv"), "acessos",
                             ajuste={"data": "Data/Hora"})
        from financeira import mapa
        pts = mapa.pontos(self.app.b, self.caso)
        self.assertGreaterEqual(len(pts["gps"]), 1)
        self.assertTrue(all(p["lat"] < 0 and p["lon"] < 0 for p in pts["gps"]))
        self.assertIn("IBGE", pts["atribuicao"])
        vazio, n = oficios.gerar_csv(self.app.b, self.caso)
        self.assertEqual(n, 0)
        texto, n = oficios.gerar_csv(self.app.b, self.caso, tratar_documentacao_como_publico=True)
        self.assertGreater(n, 0)
        self.assertTrue(texto.startswith("\ufeff"))
        linhas = list(csv.reader(io.StringIO(texto.lstrip("\ufeff")), delimiter=";"))
        self.assertEqual(linhas[0], oficios.CABECALHO)
        self.assertIn("203.0.113.10", texto)

    def test_base_do_mapa(self):
        import json
        caminho = os.path.join(RAIZ, "financeira", "web", "mapa", "br_uf.json")
        self.assertLess(os.path.getsize(caminho), 400_000)
        with open(caminho, encoding="utf-8") as f:
            base = json.load(f)
        self.assertEqual(len(base["ufs"]), 27)
        self.assertIn("IBGE", base["atribuicao"])
        mun = os.path.join(RAIZ, "financeira", "mapa", "municipios.csv")
        with open(mun, encoding="utf-8") as f:
            linhas = f.read().splitlines()
        self.assertGreater(len(linhas), 5500)
        self.assertTrue(any(l.startswith("4114005,Mamborê,PR,") for l in linhas))


if __name__ == "__main__":
    unittest.main()
