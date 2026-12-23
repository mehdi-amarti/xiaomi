"""Empareja canales de una lista con los de la guia por el nombre, sin adivinar.

Quita del nombre solo lo que habla de la calidad (HD, FHD, FULL HD, UHD, 4K, SD, HEVC, 1080p...) y casa por igualdad exacta
con el nombre de la guia o con un alias conocido. Los numeros, «+1», BAR, INT, SAT, ON y las autonomicas no se quitan nunca:
son canales distintos. Lo que no casa se queda sin guia y se cuenta."""
import re
import unicodedata

VERSALITAS = {}
for cp in list(range(0x0250, 0x02B0)) + list(range(0x1D00, 0x1D2C)) + list(range(0xA730, 0xA7FF)):
    m = re.match(r'LATIN LETTER SMALL CAPITAL ([A-Z])$', unicodedata.name(chr(cp), ''))
    if m:
        VERSALITAS[chr(cp)] = m.group(1)

OTRO_PAIS = re.compile(r'^\s*[\[(|┃▎]*\s*(PT|FR|DE|UK|GB|IT|US|USA|MX|AR|CO|CL|PE|VE|LAT|LATAM|LATINO|NL|BE|PL|RO|TR|BR|CH|AT|CA'
                       r'|GR|SE|NO|DK|FI|RU|IN|AF|MA)\s*[\])|┃▎:\-·]')
ESPANA = re.compile(r'^\s*(?:[\[(|┃▎]\s*(?:ES|ESP|SPAIN|ESPAÑA)\s*[\])|┃▎]\s*[:\-|]?|(?:ES|ESP|SPAIN|ESPAÑA)\s*[:|┃▎\-·]+)\s*', re.I)
ESPANA_FIN = re.compile(r'\s*(?:[|┃▎]\s*(?:ES|ESP|SPAIN|ESPAÑA)|[\[(]\s*(?:ES|ESP|SPAIN|ESPAÑA)\s*[\])]|\.(?:ES|TV))\s*$', re.I)
CALIDAD = re.compile(r'(?<![A-Z0-9+])(?:FULL[ ._-]*HD|ULTRA[ ._-]*HD|FHD|UHD|QHD|HD|SD|LQ|HQ|4K|8K|HEVC|HE|AVC|[HX][ .]?26[45]|RAW|VIP'
                     r'|(?:25|50|60)\s?FPS|(?:480|540|576|720|1080|1440|2160|3840|4320)\s?[PI]?|BACKUP|BKUP|BK|ALT)(?![A-Z0-9])\+?')
HDR = re.compile(r'(?<![A-Z0-9+])HDR(?:10)?\+?(?![A-Z0-9])')
PEGADA = ('FULLHD', 'FHD', 'UHD', 'HEVC', 'HD', 'SD', '4K')                     # «LA 1HD»: la calidad pegada al nombre

# otro nombre del mismo canal -> como lo llama la guia dobleM
ALIAS_NOMBRES = {
    'TVE 1': 'La 1', 'TVE 2': 'La 2', 'TVE 24H': '24 Horas', '24H': '24 Horas', 'Canal 24 Horas': '24 Horas', 'TDP': 'Teledeporte',
    'Clan TVE': 'Clan', 'FDF': 'Factoría de Ficción', 'FDF Telecinco': 'Factoría de Ficción', 'Be Mad TV': 'Be Mad', '13 TV': 'TRECE',
    'Trece TV': 'TRECE', 'Gol': 'Replay', 'Gol TV': 'Replay', 'Gol Play': 'Replay', 'Squirrel': 'Squirrel TV', 'Discovery Max': 'DMAX',
    'FOX': 'STAR Channel', 'Star': 'STAR Channel', 'TNT': 'Warner TV', 'Warner': 'Warner TV', 'AXN White': 'AXN Movies', 'Syfy': 'SciFi',
    'Cosmopolitan': 'Cosmo', 'Cosmopolitan TV': 'Cosmo', 'Hollywood': 'Canal Hollywood', 'Sundance': 'Sundance TV', 'Canal Historia': 'Historia',
    'Discovery Channel': 'Discovery', 'NatGeo': 'National Geographic', 'Nat Geo': 'National Geographic', 'NatGeo Wild': 'Nat Geo Wild',
    'National Geographic Wild': 'Nat Geo Wild', 'Blaze': 'AMC Break', 'A&E': 'AMC Break', 'Crimen + Investigacion': 'AMC Crime',
    'Crimen & Investigacion': 'AMC Crime', 'Crimen e Investigacion': 'AMC Crime', 'Decasa': 'AMC Living', 'AMC Selekt': 'AMC Selekt TV',
    'Iberalia': 'Iberalia TV', 'Dreamworks Channel': 'Dreamworks', 'Nick Junior': 'Nick JR', 'MTV': 'MTV España', '#Vamos': 'M+ Vamos',
    'Vamos': 'M+ Vamos', 'Movistar Plus+': 'Movistar Plus', 'M+ Deportes 1': 'M+ Deportes', 'M+ Pop Up 2': 'M+ PopUp 2',
    'DAZN Formula 1': 'DAZN F1', 'SkyShowtime 1': 'SkyShowtime', 'BBC World': 'BBC World News Europe', 'BBC News': 'BBC World News Europe',
    'CNN Int': 'CNN International Europe', 'CNN Internacional': 'CNN International Europe', 'CNN International': 'CNN International Europe',
    'CNBC': 'CNBC Europe', 'Bloomberg': 'Bloomberg TV Europe', 'TV5Monde': 'TV5 Monde Europe', 'Al Jazeera': 'Al Jazeera English',
    'France 24': 'France 24 (en Francais)', 'France 24 FR': 'France 24 (en Francais)', 'DW': 'Deutsche W', 'Deutsche Welle': 'Deutsche W',
    'Aragon Television': 'Aragón TV', 'Aragon TV Int': 'Aragón TV Internacional', 'Castilla La Mancha TV': 'CMM TV', 'CMM': 'CMM TV',
    'Castilla-La Mancha Media': 'CMM TV', 'CyL 7': 'La 7 CyL', '7 Region de Murcia': 'La 7 Murcia', '7 TV Region Murcia': 'La 7 Murcia',
    'Andalucia Television': 'Andalucía TV', 'Television Canaria': 'TV Canaria', 'IB3': 'IB3 TV Illes Balears', 'Navarra Television': 'Navarra TV',
    'TPA': 'TPA7 Asturias', 'TPA7': 'TPA7 Asturias', 'G2': 'TVG2', 'TVG Sat': 'TVG Europa', 'TVG TV Galicia': 'TVG',
    'Extremadura SAT': 'Canal Extremadura SAT', 'Canal Extremadura TV': 'Canal Extremadura', 'Telemadrid Int': 'Telemadrid Internacional',
    '3/24': '3CatInfo', 'Super3': 'SX3', '33': 'El 33 Catalunya', 'Canal 33': 'El 33 Catalunya', 'El 33': 'El 33 Catalunya',
    'La 1 Catalunya': 'La 1 Cataluña', 'La 2 Catalunya': 'La 2 Cataluña', 'Onda Cadiz': 'Onda Cádiz TV', 'TV Chile Internacional': 'TV Chile',
}


def plano(s):
    """Superindices y versalitas a letra normal, separados de lo que tengan pegado («La 1⁴ᴷ» es «La 1 4K», no «La 14K»)."""
    sal, antes = [], False
    for c in s:
        if unicodedata.category(c) == 'Cf':
            continue
        n = unicodedata.name(c, '')
        a = any(x in n for x in ('SUPERSCRIPT', 'SUBSCRIPT', 'MODIFIER LETTER', 'SMALL CAPITAL', 'LETTER SMALL RUM'))
        if a != antes and sal and sal[-1] != ' ':
            sal.append(' ')
        sal.append(VERSALITAS.get(c, c))
        antes = a
    return unicodedata.normalize('NFKC', ''.join(sal))


def _limpia(nombre):
    """(clave sin alias, es de otro pais, es HDR)."""
    s = plano(nombre).upper().strip()
    if OTRO_PAIS.match(s):
        return '', True, False
    s = ESPANA_FIN.sub('', ESPANA.sub('', s, count=1), count=1)
    hdr = bool(HDR.search(s))
    s = CALIDAD.sub(' ', s)
    s = ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn')
    s = re.sub(r'^\s*(.+?)\s+POR\s+(?:M\s*\+|MOVISTAR\s*(?:PLUS)?\s*\+?)\s*$', r'M+ \1', s)
    s = re.sub(r'^\s*(?:MOVISTAR\s*(?:PLUS)?\s*\+\s+(?=\S)|MOVISTAR\s+(?!PLUS)(?=\S)|M\.\s*|M\s*\+\s*)', 'M+ ', s)
    s = re.sub(r'^(M\+\s*LA\s*LIGA)\s*TV\b', r'\1', s)
    s = re.sub(r'^LA\s*LIGA\s*(?:TV)?\s*([2-9])\s*HYPERMOTION\b', r'LALIGA TV HYPERMOTION \1', s)
    s = re.sub(r'^(M\+\s*)L\.?\s*CAMPEONES\b', r'\1LIGA DE CAMPEONES', s)
    return re.sub(r'[^A-Z0-9+&#]', '', s), False, hdr


ALIAS = {_limpia(a)[0]: _limpia(b)[0] for a, b in ALIAS_NOMBRES.items()}


def clave(nombre):
    k, ext, hdr = _limpia(nombre)
    return ALIAS.get(k, k), ext, hdr


def indice(canales):
    """{(clave, hdr): id} de la guia ({id: [nombres]}); una clave con dos canales distintos no vale para ninguno."""
    idx, dobles = {}, set()
    for i, nombres in canales.items():
        k, ext, hdr = clave(nombres[0] if nombres else i)
        if ext or not k:
            continue
        if (k, hdr) in idx and idx[(k, hdr)] != i:
            dobles.add((k, hdr))
        idx[(k, hdr)] = i
    for d in dobles:
        del idx[d]
    return idx


def busca(nombre, idx):
    """El id de la guia que le toca a ese nombre, o None. Exacto: con la calidad fuera o pegada al final."""
    if re.search(r'(\.\.|…)\s*$', nombre):                                      # cortado en la pantalla: no se sabe cual es
        return None
    k, ext, hdr = clave(nombre)
    if ext or not k:
        return None
    if (k, hdr) in idx:
        return idx[(k, hdr)]
    for q in PEGADA:
        if k.endswith(q) and len(k) > len(q):
            if q in ('FHD', 'UHD') and not re.search(r'(?:[0-9+]|[a-z])%s\s*$' % q, plano(nombre).strip()):
                continue                                                       # «GolfHD» es Golf en HD, no Gol en FHD
            r = idx.get((ALIAS.get(k[:-len(q)], k[:-len(q)]), hdr))
            if r is not None:
                return r
    return None
