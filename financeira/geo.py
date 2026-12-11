"""Coordenadas informadas pelo banco. O texto original nunca é substituído."""

import re

CAIXA_BRASIL = (-33.8, 5.3, -74.0, -28.8)  # lat min, lat max, lon min, lon max
_RE_PONTO = re.compile(r"^\.(\d{12})$")


def _float(texto):
    t = str(texto or "").strip().replace(" ", "")
    if not t:
        return None
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def dentro_do_brasil(lat, lon):
    la0, la1, lo0, lo1 = CAIXA_BRASIL
    return lat is not None and lon is not None and la0 <= lat <= la1 and lo0 <= lon <= lo1


def bradesco_sadifpix(lat_txt, lon_txt, conta_brasileira=True):
    """Normaliza o par do SADIFPIX. Devolve lat, lon (ou None) e a lista de marcas."""
    marcas = []
    lat_txt, lon_txt = str(lat_txt or "").strip(), str(lon_txt or "").strip()
    if not lat_txt and not lon_txt:
        return None, None, ["sem_gps"]
    if re.fullmatch(r"\.0+", lat_txt) or re.fullmatch(r"\.0+", lon_txt) or lat_txt in ("0", "0.0") and lon_txt in ("0", "0.0", ".000000000000"):
        return None, None, ["sem_gps"]
    if _RE_PONTO.match(lat_txt) and _RE_PONTO.match(lon_txt) and set(lat_txt[1:]) <= set("0") and set(lon_txt[1:]) <= set("0"):
        return None, None, ["sem_gps"]

    def um(texto):
        m = _RE_PONTO.match(texto)
        if m:
            marcas.append("formato_reconstruido")
            return float(m.group(1)) / 10 ** 10
        return _float(texto)

    lat, lon = um(lat_txt), um(lon_txt)
    if lat is None or lon is None or (lat == 0 and lon == 0):
        return None, None, ["sem_gps"]
    if conta_brasileira and lat > 0 and lon > 0:
        lat, lon = -lat, -lon
        if "sinal_inferido" not in marcas:
            marcas.append("sinal_inferido")
    if 0 <= lat <= 5.3:
        marcas.append("latitude_ambigua")
    if not dentro_do_brasil(lat, lon):
        marcas.append("fora_do_brasil")
    unicas = []
    for m in marcas:
        if m not in unicas:
            unicas.append(m)
    return lat, lon, unicas


def haversine_km(lat1, lon1, lat2, lon2):
    import math
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1, math.sqrt(a)))
