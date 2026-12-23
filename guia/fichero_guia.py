#!/usr/bin/env python3
"""Un solo fichero de guia (XMLTV) para TiviMate, con los nombres exactos de los canales de la lista.

Baja las guias publicas de listas/fuentes.json y saca una sola: cada canal lleva como nombres los que tiene en la lista (con su
HD, 4K, SD, B...), y TiviMate los casa solos, sin asignar canal a canal. Solo usa la biblioteca de Python: vale en cualquier sitio.

  python3 fichero_guia.py --sale guia.xml.gz --copia copia    hace el fichero (y guarda lo bajado, por si otro dia algo no contesta)
  python3 fichero_guia.py --sale guia.xml.gz --informe        y dice, canal a canal, de donde sale su guia y que pone ahora

  listas/fuentes.json   de donde se saca, por orden de preferencia
  listas/canales.json   {grupo: [nombres exactos en la lista]}
  listas/parejas.json   {nombre: [[fuente, guia], ...] o null}: lo que no sale por el nombre, y lo que no tiene guia
"""
import argparse
import bisect
import collections
import difflib
import gzip
import html
import http.client
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
import zlib

import nombres_tv as nombres

RAIZ = os.path.dirname(os.path.abspath(__file__))
LISTAS = os.path.join(RAIZ, 'listas')
ANTES, DESPUES = 6 * 60, 5 * 1440                                              # minutos de guia que se guardan, alrededor de ahora
CALIDADES = ('', 'SD', 'HD', 'FHD', 'FULL HD', 'UHD', '4K', 'HEVC')            # para que un canal nuevo de la lista tambien case
COPIAS = ('', ' B')
RECIENTE = 15 * 60                                                             # segundos en que una guia recien bajada no se vuelve a pedir
CAMPOS = (('title', 'titulo'), ('sub-title', 'sub'), ('desc', 'desc'), ('category', 'tipo'))
NADA = re.compile(r'(?i)^\W*(programa(ci[oó]n)?( est[aá])? (a|por|sin) determinar|sin (informaci[oó]n|programaci[oó]n|datos)|(informaci[oó]n|programaci[oó]n) no disponible'
                  r'|no (data|information|hay (informaci[oó]n|programas?|datos)).*|to be (announced|determined)|tba|canal no disponible|channel no longer available)\W*$|href\s*=')


# ---- horas: siempre en minutos UTC ----------------------------------------------------------------------------------------------

def instante(s):
    """«20261222213000 +0100» en minutos UTC, o None si no es una hora."""
    m = re.match(r'(\d{4})(\d\d)(\d\d)(\d\d)(\d\d)(?:\d\d)?\s*(?:([+-])(\d\d):?(\d\d))?', s or '')
    if not m:
        return None
    a, me, d, h, mi = (int(v) for v in m.groups()[:5])
    z = (int(m.group(7)) * 60 + int(m.group(8))) * (1 if m.group(6) == '+' else -1) if m.group(6) else 0
    if me < 3:
        a, me = a - 1, me + 12
    dias = 365 * a + a // 4 - a // 100 + a // 400 + (153 * (me - 3) + 2) // 5 + d - 719469
    return dias * 1440 + h * 60 + mi - z


def texto_hora(m):
    return time.strftime('%Y%m%d%H%M00 +0000', time.gmtime(m * 60))


# ---- leer una guia ----------------------------------------------------------------------------------------------------------------

def limpio(s):
    s = html.unescape(re.sub(r'^\s*<!\[CDATA\[(.*)\]\]>\s*$', r'\1', s or '', flags=re.S))
    return re.sub(r'\s+', ' ', re.sub(r'[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]', '', s)).strip()


def lee(b, desde=None, hasta=None, solo=None):
    """({id: nombre}, {id: [(inicio, fin, {titulo, sub, desc, tipo, icono})]}) de una guia XMLTV, comprimida o no. solo: nombres que hacen falta."""
    t = (gzip.decompress(b) if b[:2] == b'\x1f\x8b' else b).decode('utf-8', 'replace')
    canales, progs = {}, collections.defaultdict(list)
    for m in re.finditer(r'<channel\s+id="([^"]*)"\s*>(.*?)</channel>', t, re.S):
        v = re.findall(r'<display-name[^>]*>([^<]*)<', m.group(2))
        canales[html.unescape(m.group(1))] = limpio(v[0]) if v and limpio(v[0]) else html.unescape(m.group(1))
    for m in re.finditer(r'<programme\b([^>]*)>(.*?)</programme>', t, re.S):
        a = dict(re.findall(r'([\w-]+)\s*=\s*"([^"]*)"', m.group(1)))
        if solo is not None and canales.get(html.unescape(a.get('channel', ''))) not in solo:
            continue
        i, f = instante(a.get('start')), instante(a.get('stop'))
        if i is None or (hasta is not None and i > hasta) or (desde is not None and (f or i) < desde):
            continue
        d = {}
        for e, k in CAMPOS:
            v = re.search(r'<%s\b[^>]*>(.*?)</%s>' % (e, e), m.group(2), re.S)
            if v and limpio(v.group(1)):
                d[k] = limpio(v.group(1))
        v = re.search(r'<icon\s+src="(https?://[^"\s]+)"', m.group(2))
        if v:
            d['icono'] = html.unescape(v.group(1))
        if d.get('titulo') and not NADA.search(d['titulo']):
            progs[html.unescape(a.get('channel', ''))].append((i, f, d))
    return canales, {c: ordena(v) for c, v in progs.items()}


def ordena(v):
    """Por hora, sin repetidos ni pisados: el que no dice cuando acaba, acaba cuando empieza el siguiente."""
    sal = []
    v = sorted(v, key=lambda x: x[0])
    for k, (i, f, d) in enumerate(v):
        s = v[k + 1][0] if k + 1 < len(v) else None
        f = f if f and f > i else s if s and s > i else i + 60
        if sal and i < sal[-1][1]:
            if i <= sal[-1][0]:
                continue
            sal[-1] = (sal[-1][0], i, sal[-1][2])
        sal.append((i, f, d))
    return sal


# ---- comparar dos guias del mismo canal ---------------------------------------------------------------------------------------------

def iguales(a, b, d=0, desde=None, hasta=None, minimo=5):
    """Parte de los inicios de a (corridos d minutos) que tambien son inicio en b, en el tramo que tienen los dos; None si hay pocos."""
    if not a or not b:
        return None
    x0, x1 = max(b[0][0], desde if desde is not None else b[0][0]), min(b[-1][0], hasta if hasta is not None else b[-1][0])
    y = {i + e for i, _, _ in b for e in range(-5, 6)}
    x = [i + d for i, _, _ in a if x0 <= i + d <= x1]
    return sum(i in y for i in x) / len(x) if len(x) >= minimo else None


def titulo_corto(s, _memo={}):
    """Lo que identifica el programa: «NCIS: Los Angeles T1 E2 · El caso» y «NCIS: Los Ángeles» son el mismo."""
    if s not in _memo:
        x = ''.join(c for c in unicodedata.normalize('NFD', s.lower()) if unicodedata.category(c) != 'Mn')
        x = re.split(r'\s+(?:t|temporada\s*)\d+\b|\s[·•|]\s|\s*\(', re.sub(r'^\W*(?:directo|cine|estreno)\b\s*:?\s*(?=\S)', '', x))[0]
        _memo[s] = re.sub(r'[^a-z0-9]', '', x)
    return _memo[s]


def mismo_titulo(a, b):
    x, y = titulo_corto(a), titulo_corto(b)
    return x == y or min(len(x), len(y)) >= 5 and (x in y or y in x) or difflib.SequenceMatcher(None, x, y).ratio() >= 0.75


def acuerdo(a, b, desde, hasta):
    """Parte del tiempo en que las dos ponen lo mismo, mirando cada diez minutos; None si apenas coinciden en el tiempo."""
    ia, ib, si, n = [x[0] for x in a], [x[0] for x in b], 0, 0
    for m in range(desde, hasta, 10):
        x, y = bisect.bisect_right(ia, m) - 1, bisect.bisect_right(ib, m) - 1
        if x >= 0 and y >= 0 and a[x][1] > m and b[y][1] > m:
            n += 1
            si += mismo_titulo(a[x][2]['titulo'], b[y][2]['titulo'])
    return si / n if n >= 18 else None


def corridas(mia, otras):
    """Una guia que sale entera una hora antes o despues: (lo que hay que sumarle, {canal: lo suyo, si es otra cosa}).
    mia: {clave: programas}; otras: lista de lo mismo. (None, {}) si no hay con quien comparar."""
    votos, propio = collections.Counter(), {}
    for k, v in mia.items():
        r = {}
        for d in (0, 60, -60):
            q = [x for x in (iguales(v, o[k], d, minimo=8) for o in otras if k in o) if x is not None]
            if q:
                r[d] = max(q)
        if r and max(r.values()) >= 0.7:
            d = max(r, key=lambda q: (r[q], q == 0))
            votos[d] += 1
            propio[k] = (d, r)
    if sum(votos.values()) < 5:
        return None, {}
    m = votos.most_common(1)[0][0]
    return m, {k: d for k, (d, r) in propio.items() if d != m and r[d] - r.get(m, 0) >= 0.3}


# ---- la guia de cada canal ----------------------------------------------------------------------------------------------------------

def relleno(nombre, v):
    """Una guia que solo repite el nombre del canal, o un unico titulo a todas horas, no dice nada. Si cada vez pone otro episodio, si."""
    junto = lambda s: re.sub(r'[^a-z0-9]', '', nombres.plano(s).lower())
    if len({(junto(d.get('sub', '')), junto(d.get('desc', ''))) for _, _, d in v}) > max(1, len(v) // 10):
        return False
    t = {junto(d['titulo']) for _, _, d in v}
    return len(t - {junto(nombre)}) == 0 or len(t) == 1 and v[-1][1] - v[0][0] >= 720


def sin_tildes_rotas(s):
    """Como quedan algunos nombres en la lista: sin la letra con tilde ni la siguiente («Runtime Acción» es «Runtime Acci»)."""
    return re.sub(r'\s+', ' ', re.sub(r'[^\W\d_a-zA-Z].?', '', s)).strip()


class Fuente:
    def __init__(self, f, canales, progs):
        self.nombre, self.solo_parejas, self.progs = f['nombre'], bool(f.get('solo_parejas')), progs
        self.primero_en = f.get('primero_en')                                  # en los grupos con ese texto, esta va por delante
        self.origen = f.get('origen', f['nombre'])                             # dos guias del mismo origen cuentan como un solo testigo
        q = f.get('quita', '')
        self.canales = {i: n[:-len(q)] if q and n.endswith(q) else n for i, n in canales.items()}
        self.por_nombre = {}
        for i, n in canales.items():                                           # con el mismo nombre dos veces, el que trae programas
            for k in (n, self.canales[i]):
                if k not in self.por_nombre or (progs.get(i) and not progs.get(self.por_nombre[k])):
                    self.por_nombre[k] = i
        vivos = {i: [n] for i, n in self.canales.items() if progs.get(i)}
        self.indice = nombres.indice(vivos)
        self.vacias = {i for i, v in progs.items() if v and relleno(self.canales.get(i, i), v)}
        fines = sorted(v[-1][1] for i, v in progs.items() if v and i not in self.vacias)
        self.viejas = {i for i, v in progs.items() if v and v[-1][1] < fines[len(fines) // 2] - 2 * 1440} if fines else set()
        rotos = collections.defaultdict(set)
        for i, n in self.canales.items():
            r = sin_tildes_rotas(n)
            if progs.get(i) and r != n and len(r) >= 4:
                rotos[r.lower()].add(i)
        self.rotos = {k: v.pop() for k, v in rotos.items() if len(v) == 1}
        self.por_clave = {k: progs[i] for k, i in self.indice.items()}

    def corre(self, m, propio=None):
        """Pone la guia en hora: m minutos a todos sus canales, salvo los que tienen lo suyo."""
        suyo = {self.indice[k]: d for k, d in (propio or {}).items()}
        self.progs = {i: [(a + suyo.get(i, m), b + suyo.get(i, m), d) for a, b, d in v] for i, v in self.progs.items()}
        self.por_clave = {k: self.progs[i] for k, i in self.indice.items()}

    def busca(self, nombre):
        i = self.por_nombre.get(nombre)
        return i if self.progs.get(i) else nombres.busca(nombre, self.indice) or self.rotos.get(nombre.lower().strip())


def sin_marca(nombre):
    """Sin la marca del paquete («[ZAP] LA 1» es LA 1) ni la de copia detras de la calidad («LA 1 HD B», «LA 1 4K [D]»)."""
    s = re.sub(r'^\s*\[[A-Z]{2,5}\]\s*', '', nombre)
    return re.sub(r'((?:^|[\s\[-])(?:F?HD|UHD|SD|4K|HEVC)\]?)\s+(?:[BCD]|\[[A-D]\])\s*$', r'\1', s, flags=re.I)


def candidatas(nombre, parejas, fuentes, grupo=''):
    """[(fuente, id)] por orden: las de la pareja y, detras, las que se llaman igual en las demas (para cuando la primera se acabe)."""
    sal = []
    if nombre in parejas:
        if not parejas[nombre]:
            return []
        for f, g in parejas[nombre]:
            i = fuentes[f].por_nombre.get(g) if f in fuentes else None
            if i is not None:
                sal.append((f, i))
        otros = [fuentes[f].canales[i] for f, i in sal] or [g for _, g in parejas[nombre]]
    else:
        otros = [sin_marca(nombre)]
    for f in sorted(fuentes.values(), key=lambda f: not (f.primero_en and f.primero_en in grupo)):
        if not f.solo_parejas:
            for n in otros:
                i = f.busca(n)
                if i is not None and (f.nombre, i) not in sal:
                    sal.append((f.nombre, i))
    return sal


def preferidas(cand, fuentes, ahora):
    """Las candidatas que traen algo por venir, por orden. Al final, las que solo repiten el nombre del canal; y antes de ellas, las que su
    fuente ha dejado de renovar (se acaban dias antes que el resto) si otra al dia pone otra cosa."""
    viva = lambda c: any(b > ahora for _, b, _ in fuentes[c[0]].progs.get(c[1]) or [])
    v = [c for c in cand if viva(c)]
    vacia = {c for c in v if c[1] in fuentes[c[0]].vacias}
    al_dia = [c for c in v if c not in vacia and c[1] not in fuentes[c[0]].viejas]
    pasada = set()
    for c in v:
        if c not in vacia and c not in al_dia:
            r = [x for x in (acuerdo(fuentes[c[0]].progs[c[1]], fuentes[o[0]].progs[o[1]], ahora, ahora + 1440) for o in al_dia) if x is not None]
            if r and r[0] < 0.8:
                pasada.add(c)
    return sorted(v, key=lambda c: 2 if c in vacia else 1 if c in pasada else 0), vacia


def huecos(sal, v):
    """Los programas de v que caben en los huecos de sal (con cinco minutos de margen), recortados para no pisar nada."""
    mas, ini = [], [x[0] for x in sal]
    for i, f, d in v:
        k = bisect.bisect_right(ini, i) - 1
        antes, luego = sal[k][1] if k >= 0 else i, sal[k + 1][0] if k + 1 < len(sal) else f
        a, b = max(i, antes), min(f, luego)
        if b - a >= 5 and (a - i) + (f - b) <= max(10, (f - i) // 3):
            mas.append((a, b, d))
    return mas


def con_testigo(c, cand, fuentes, ahora):
    """Otra guia, de otro origen, tiene el mismo horario o los mismos titulos."""
    p = fuentes[c[0]].progs[c[1]]
    for o in cand:
        q = fuentes[o[0]].progs[o[1]]
        if fuentes[o[0]].origen != fuentes[c[0]].origen and max(acuerdo(p, q, ahora, ahora + 1440) or 0, iguales(p, q, 0, ahora) or 0) >= 0.7:
            return True
    return False


def encadena(cand, fuentes, ahora, plataforma=None):
    """(programas, [candidatas usadas]): la primera preferida y, donde no llega, las siguientes si en lo que coinciden dicen lo mismo.
    plataforma: fuente propia del grupo. Si lo suyo solo repite el nombre, lo que digan de otra plataforma vale si lo confirman dos."""
    sal, usa = [], []
    v, vacia = preferidas(cand, fuentes, ahora)
    if any(c in vacia and c[0] == plataforma for c in v):
        buenas = [c for c in v if c not in vacia]
        v = [c for c in v if c in vacia or con_testigo(c, buenas, fuentes, ahora)]
    for c in v:
        p = fuentes[c[0]].progs[c[1]]
        if not sal:
            sal, usa = list(p), [c]
            continue
        if c in vacia or usa[0] in vacia:
            continue
        r, q = acuerdo(p, sal, ahora - 1440, ahora + DESPUES), iguales(p, sal, 0, ahora - 1440)
        if r is not None and r < 0.7 and (q is None or q < 0.6):
            continue
        mas = huecos(sal, p)
        if mas:
            sal, usa = sorted(sal + mas, key=lambda x: x[0]), usa + [c]
    return sal, usa


def base(nombre):
    """El nombre sin la calidad ni la marca de copia del final."""
    s = re.sub(r'\s*(?:\[[^\]]*\]|(?<=\s)B)\s*$', '', nombre).strip()
    return re.sub(r'\s*(?<![A-Za-z0-9+])(?:FULL\s*HD|ULTRA\s*HD|FHD|UHD|HDR|HD|SD|4K|HEVC)\s*$', '', s, flags=re.I).strip()


def variantes(nombre):
    """Los nombres que podria llevar el mismo canal con otra calidad: «La Septima 4K» tambien en SD, HD, FHD, FULL HD, UHD, HEVC y sus copias B."""
    s = base(nombre)
    return [(s + ' ' + c).strip() + b for c in CALIDADES for b in COPIAS] if len(s) > 1 else []


def identificador(nombre):
    """El del canal en el fichero sale de su nombre en la lista, no de la guia de donde viene: no cambia si un dia viene de otra."""
    s = unicodedata.normalize('NFKD', nombres.plano(sin_marca(base(nombre) or nombre)).lower()).encode('ascii', 'ignore').decode()
    return 'guia.' + (re.sub(r'[^a-z0-9+]+', '-', s).strip('-') or 'canal')


def monta(canales, parejas, fuentes, ahora):
    """[(id, nombres, programas, fuentes)] y {nombre: (fuente, guia) o None}. Un canal de salida por cada guia distinta."""
    todos = {}
    for g, v in canales.items():
        for n in v:
            todos.setdefault(n, g)
    salidas, donde = collections.OrderedDict(), {}
    for n, g in todos.items():
        suya = None if n in parejas else next((f.nombre for f in fuentes.values() if f.primero_en and f.primero_en in g), None)
        progs, usa = encadena(candidatas(n, parejas, fuentes, g), fuentes, ahora, suya)
        if not progs:
            donde[n] = None
            continue
        p = usa[0]
        donde[n] = (p[0], fuentes[p[0]].canales[p[1]])
        s = salidas.setdefault(p, [[], progs, [f for f, _ in usa]])
        s[0].append(n)
    ocupados = {n.lower() for n in todos}
    for (f, i), s in salidas.items():
        for n in list(s[0]):
            for v in variantes(n):
                if v.lower() not in ocupados:
                    ocupados.add(v.lower())
                    s[0].append(v)
    return [(identificador(s[0][0]), s[0], s[1], s[2]) for s in salidas.values()], donde


def escribe(salidas, desde, hasta):
    e = lambda s: html.escape(s, quote=True)
    o, ids, n = ['<?xml version="1.0" encoding="UTF-8"?>', '<tv generator-info-name="guia">'], collections.Counter(), 0
    cuerpo = []
    for i, noms, progs, _ in salidas:
        ids[i] += 1
        i = i if ids[i] == 1 else '%s.%d' % (i, ids[i])
        o.append('<channel id="%s">%s</channel>' % (e(i), ''.join('<display-name>%s</display-name>' % e(x) for x in noms)))
        for a, b, d in progs:
            if b > desde and a < hasta:
                n += 1
                cuerpo.append('<programme start="%s" stop="%s" channel="%s">%s%s</programme>' % (
                    texto_hora(a), texto_hora(b), e(i), ''.join('<%s>%s</%s>' % (t, e(d[k]), t) for t, k in CAMPOS if d.get(k)),
                    '<icon src="%s"/>' % e(d['icono']) if d.get('icono') else ''))
    return '\n'.join(o + cuerpo + ['</tv>', '']), n


# ---- ordenes --------------------------------------------------------------------------------------------------------------------

def baja(url, copia=None, reciente=RECIENTE):
    """La guia de una direccion. Con «copia», si hoy no contesta vale la ultima que se bajo, y la de hace menos de «reciente» segundos no se vuelve a pedir."""
    r = os.path.join(copia, re.sub(r'\W+', '_', url)[-80:]) if copia else None
    if r and os.path.exists(r) and 0 <= time.time() - os.path.getmtime(r) < reciente:
        with open(r, 'rb') as f:
            return f.read(), ''
    for espera in (0, 5):                                                      # dos intentos cortos: una web colgada no puede parar a las demas
        time.sleep(espera)
        try:
            q = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept-Encoding': 'gzip'})
            with urllib.request.urlopen(q, timeout=20) as x:
                b = x.read()
            t = gzip.decompress(b) if b[:2] == b'\x1f\x8b' else b
            if b'<programme' not in t:
                raise ValueError('no trae programas')
            if r:
                os.makedirs(copia, exist_ok=True)
                with open(r, 'wb') as f:
                    f.write(b)
            return b, ''
        except (OSError, ValueError, EOFError, zlib.error, http.client.HTTPException) as e:
            fallo = str(e)
    if r and os.path.exists(r):
        with open(r, 'rb') as f:
            return f.read(), 'no contesta (%s): la copia de antes' % fallo
    return None, 'no contesta (%s)' % fallo


def carga(nombre, si_no=None):
    try:
        with open(os.path.join(LISTAS, nombre), encoding='utf-8') as f:
            return json.load(f)
    except OSError:
        return si_no


def lee_fuentes(lista, ahora, copia=None, dice=print, parejas=None):
    """{nombre: Fuente}. Con las parejas, de las guias de otro pais solo se leen los canales que hacen falta (son muy grandes)."""
    fuentes, pedidos = collections.OrderedDict(), collections.defaultdict(set)
    for v in (parejas or {}).values():
        for f, g in v or []:
            pedidos[f].add(g)
    for f in lista:
        b, nota = baja(f['url'], copia, f.get('cada', 0) * 3600 or RECIENTE)
        if b is None:
            dice('%-12s %s' % (f['nombre'], nota))
            continue
        fuentes[f['nombre']] = Fuente(f, *lee(b, ahora - 2 * 1440, ahora + DESPUES + 1440, pedidos[f['nombre']] if parejas and f.get('solo_parejas') else None))
        x = fuentes[f['nombre']]
        dice('%-12s %4d canales, %4d con programas %s' % (x.nombre, len(x.canales), sum(any(b > ahora for _, b, _ in v) for v in x.progs.values()), nota))
    for f in lista:                                                            # la que va corrida se pone en hora con las demas
        x = fuentes.get(f['nombre'])
        if x and f.get('ajusta'):
            d, propio = corridas(x.por_clave, [o.por_clave for o in fuentes.values() if o is not x and not o.solo_parejas])
            if d is None:                                                      # nadie con quien comparar: lo que le pasa en invierno
                d = f['ajusta'] if invierno(ahora) else 0
            if d or propio:
                x.corre(d, propio)
            dice('%-12s puesta en hora: %+d min%s' % (x.nombre, d, ' (%d canales, distinto)' % len(propio) if propio else ''))
    return fuentes


def invierno(m):
    """Hora de invierno en España: del ultimo domingo de octubre al ultimo de marzo, a la 01:00 UTC."""
    t = time.gmtime(m * 60)
    ult = lambda mes: max(d for d in range(25, 32) if time.gmtime((instante('%04d%02d%02d0000' % (t.tm_year, mes, d))) * 60).tm_wday == 6)
    return not instante('%04d03%02d0100' % (t.tm_year, ult(3))) <= m < instante('%04d10%02d0100' % (t.tm_year, ult(10)))


def main():
    q = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    q.add_argument('--sale', required=True, help='fichero que se hace (.xml o .xml.gz)')
    q.add_argument('--copia', help='carpeta donde guardar lo bajado, por si otro dia una guia no contesta')
    q.add_argument('--informe', action='store_true', help='decir canal a canal de donde sale su guia')
    a = q.parse_args()
    ahora = int(time.time() // 60)
    canales, parejas = carga('canales.json'), {k: v for k, v in carga('parejas.json', {}).items() if not k.startswith('_')}
    fuentes = lee_fuentes(carga('fuentes.json')['fuentes'], ahora, a.copia, parejas=parejas)
    salidas, donde = monta(canales, parejas, fuentes, ahora)
    con = sum(v is not None for v in donde.values())
    if a.informe:
        prog = {n: s for s in salidas for n in s[1]}
        for g, v in canales.items():
            print('\n%s' % g)
            for n in v:
                if donde[n]:
                    p = prog[n][2]
                    print('  %-36s %-26s %-22s hasta %s  %s' % (n[:36], donde[n][1][:26], '+'.join(prog[n][3])[:22], time.strftime('%d/%m %H:%M', time.localtime(p[-1][1] * 60)),
                                                               next((d['titulo'] for i, f, d in p if i <= ahora < f), '(nada ahora)')[:44]))
                else:
                    print('  %-36s sin guia' % n[:36])
        print()
    if con < 0.5 * len(donde):                                                 # con media lista sin guia, mejor la de ayer que la de hoy
        print('Solo %d de %d canales con guia: no se toca el fichero.' % (con, len(donde)))
        return 1
    t, n = escribe(salidas, ahora - ANTES, ahora + DESPUES)
    b = t.encode('utf-8')
    if a.sale.endswith('.gz'):
        b = gzip.compress(b, 9, mtime=0)
    with open(a.sale + '.tmp', 'wb') as f:
        f.write(b)
    os.replace(a.sale + '.tmp', a.sale)
    print('%d de %d canales con guia, %d guias distintas, %d programas, %.1f MB' % (con, len(donde), len(salidas), n, len(b) / 1e6))
    return 0


if __name__ == '__main__':
    sys.exit(main())
