"""O visual usa as cores do tema e o contraste continua legível."""
import os
import re
import unittest
from pathlib import Path

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSS = os.path.join(RAIZ, "financeira", "web", "estilo.css")
APP = os.path.join(RAIZ, "financeira", "web", "app.js")


def _lin(h):
    h = h.lstrip("#")
    def canal(i):
        c = int(h[i:i + 2], 16) / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = canal(0), canal(2), canal(4)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(a, b):
    hi, lo = max(_lin(a), _lin(b)), min(_lin(a), _lin(b))
    return (hi + 0.05) / (lo + 0.05)


def _bloco(css, seletor):
    i = css.find(seletor)
    return css[i:css.find("}", i)]


class Tema(unittest.TestCase):
    def test_contraste_e_hex_so_no_tema(self):
        css = Path(CSS).read_text(encoding="utf-8")
        claro, escuro = _bloco(css, ":root {"), _bloco(css, ':root[data-tema="escuro"]')
        self.assertIn("#0b1424", escuro)
        for bloco in (claro, escuro):
            cores = dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})", bloco))
            self.assertGreaterEqual(contraste(cores["texto"], cores["fundo"]), 4.5)
            self.assertGreaterEqual(contraste(cores["texto"], cores["superficie"]), 4.5)
            self.assertGreaterEqual(contraste(cores["texto-2"], cores["superficie"]), 4.5)
            self.assertGreaterEqual(contraste(cores["credito"], cores["fundo"]), 3)
            self.assertGreaterEqual(contraste(cores["debito"], cores["fundo"]), 3)
        resto = re.sub(r":root \{.*?\}\s*:root\[data-tema=\"escuro\"\] \{.*?\}", "", css, count=1, flags=re.S)
        self.assertFalse(re.search(r"#[0-9a-fA-F]{6}", resto))
        app = Path(APP).read_text(encoding="utf-8")
        self.assertFalse(re.search(r"#[0-9a-fA-F]{6}", app))


if __name__ == "__main__":
    unittest.main()
