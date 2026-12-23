"""El fichero unico de guia: leer guias, ponerlas en hora, encadenarlas y sacar cada canal con los nombres de la lista. Sin red."""
import gzip
import io
import json
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
import fichero_guia as g  # noqa: E402

AH = g.instante('202612222200')                                                # 22/12/2026 22:00 UTC


def progs(n, desde=AH - 120, cada=60, titulo='P'):
    return [(desde + cada * k, desde + cada * (k + 1), {'titulo': '%s%d' % (titulo, k)}) for k in range(n)]


def irregular(n, desde=AH - 600, semilla=7):
    """Programas de duracion desigual, para que un horario no se parezca a otro corrido."""
    sal, t, s = [], desde, semilla
    for k in range(n):
        s = (s * 37 + 11) % 101
        d = 20 + s
        sal.append((t, t + d, {'titulo': 'I%d' % k}))
        t += d
    return sal


def fuente(nombre, canales, **f):
    return g.Fuente(dict(nombre=nombre, **f), {i: n for i, (n, _) in canales.items()}, {i: v for i, (_, v) in canales.items() if v})


class Horas(unittest.TestCase):
    def test_zonas_y_cambio_de_dia(self):
        self.assertEqual(g.instante('19700101000000 +0000'), 0)
        self.assertEqual(g.instante('20261223003000 +0100'), g.instante('202612222330'))
        self.assertEqual(g.instante('20280301000000 -0530') - g.instante('20280229000000 +0000'), 1440 + 330)
        self.assertEqual(g.texto_hora(g.instante('20261231235900 +0100')), '20261231225900 +0000')
        self.assertIsNone(g.instante('manana'))
        self.assertIsNone(g.instante(None))

    def test_invierno(self):
        for h, si in (('202612220000', True), ('202703280059', True), ('202703280100', False), ('202707010000', False), ('202710310059', False), ('202710310100', True)):
            self.assertEqual(g.invierno(g.instante(h)), si, h)


class Leer(unittest.TestCase):
    def lee(self, cuerpo):
        return g.lee(('<?xml version="1.0"?><tv>%s</tv>' % cuerpo).encode())

    def test_canales_y_programas(self):
        c, p = self.lee('<channel id="A&amp;E"><display-name lang="es"> A&amp;E </display-name><display-name>otro</display-name></channel><channel id="B"></channel>'
                        '<programme start="20261222220000 +0000" stop="20261222230000 +0000" channel="A&amp;E"><title><![CDATA[Uno & dos]]></title><desc>x\n  y</desc><icon src="https://a/b.png"/></programme>'
                        '<programme channel="A&amp;E" stop="20261223000000 +0000" start="20261222230000 +0000"><title lang="es">T&#233;s</title><sub-title>S</sub-title></programme>'
                        '<programme start="nada" channel="B"><title>Z</title></programme><programme start="20261222230000 +0000" channel="B"><desc>sin titulo</desc></programme>')
        self.assertEqual(c, {'A&E': 'A&E', 'B': 'B'})
        self.assertEqual(p, {'A&E': [(AH, AH + 60, {'titulo': 'Uno & dos', 'desc': 'x y', 'icono': 'https://a/b.png'}), (AH + 60, AH + 120, {'titulo': 'Tés', 'sub': 'S'})]})

    def test_solo_los_canales_que_hacen_falta(self):
        x = ''.join('<channel id="%d"><display-name>C%d</display-name></channel><programme start="20261222220000" channel="%d"><title>T</title></programme>' % (k, k, k) for k in range(4)).encode()
        self.assertEqual(sorted(g.lee(x, solo={'C1', 'C3'})[1]), ['1', '3'])
        self.assertEqual(len(g.lee(x, solo={'C1'})[0]), 4)

    def test_comprimida(self):
        self.assertEqual(g.lee(gzip.compress(b'<tv><channel id="1"><display-name>U</display-name></channel></tv>'))[0], {'1': 'U'})

    def test_lo_que_no_es_un_programa_no_cuenta(self):
        for t, si in (('Programa a determinar', False), ('Sin información', False), ('a href=https://x', False), ('No Data', False), ('To Be Announced', False),
                      ('Sin límites', True), ('Programa de fiestas', True), ('No hay quien viva', True), ('Cine', True)):
            self.assertEqual(bool(self.lee('<programme start="20261222220000" channel="1"><title>%s</title></programme>' % t)[1]), si, t)

    def test_sin_final_pisados_y_repetidos(self):
        v = g.ordena([(100, None, {'titulo': 'b'}), (0, None, {'titulo': 'a'}), (150, 300, {'titulo': 'c'}), (150, 200, {'titulo': 'c2'}), (280, 400, {'titulo': 'd'})])
        self.assertEqual([(a, b, d['titulo']) for a, b, d in v], [(0, 100, 'a'), (100, 150, 'b'), (150, 280, 'c'), (280, 400, 'd')])


class PonerEnHora(unittest.TestCase):
    def test_una_hora_antes(self):
        bien = {'C%d' % k: irregular(30, semilla=k) for k in range(8)}
        mal = {k: [(a - 60, b - 60, d) for a, b, d in v] for k, v in bien.items()}
        self.assertEqual(g.corridas(mal, [bien]), (60, {}))
        self.assertEqual(g.corridas(bien, [mal]), (-60, {}))
        self.assertEqual(g.corridas(bien, [bien]), (0, {}))

    def test_un_canal_que_va_por_su_cuenta(self):
        bien = {'C%d' % k: irregular(30, semilla=k) for k in range(8)}
        mal = {k: v if k == 'C3' else [(a - 60, b - 60, d) for a, b, d in v] for k, v in bien.items()}
        self.assertEqual(g.corridas(mal, [bien]), (60, {'C3': 0}))
        f = fuente('x', {k: ('Canal ' + k, v) for k, v in mal.items()})
        f.corre(60, {('CANALC3', False): 0})
        self.assertEqual({k: v[0][0] for k, v in f.progs.items()}, {k: v[0][0] for k, v in bien.items()})

    def test_sin_bastantes_canales_no_dice_nada(self):
        bien = {'C%d' % k: irregular(30, semilla=k) for k in range(4)}
        self.assertEqual(g.corridas(bien, [bien]), (None, {}))
        self.assertEqual(g.corridas(bien, [{k: irregular(30, semilla=k + 50) for k in range(9)}]), (None, {}))


class Elegir(unittest.TestCase):
    def setUp(self):
        self.f = {'uno': fuente('uno', {'l1': ('La 1', progs(6)), 'sep': ('La Séptima', progs(6)), 'ml2': ('M+ LaLiga 2', progs(6)), 'ml': ('M+ LaLiga', progs(6)), 'x': ('Vacia', [])}),
                  'dos': fuente('dos', {'La 1.es': ('La 1.es', progs(40)), 'v': ('Vacia.es', progs(5))}, quita='.es'),
                  'col': fuente('col', {'d': ('Discovery', progs(9))}, solo_parejas=True)}

    def test_por_el_nombre_y_de_repuesto_las_demas(self):
        self.assertEqual(g.candidatas('LA 1 4K', {}, self.f), [('uno', 'l1'), ('dos', 'La 1.es')])
        self.assertEqual(g.candidatas('[ZAP] LA 1', {}, self.f), [('uno', 'l1'), ('dos', 'La 1.es')])
        self.assertEqual(g.candidatas('La Septima HD', {}, self.f), [('uno', 'sep')])

    def test_las_parejas_mandan_y_lo_de_otro_pais_solo_por_pareja(self):
        self.assertEqual(g.candidatas('Discovery HD', {}, self.f), [])
        self.assertEqual(g.candidatas('Discovery HD', {'Discovery HD': [['col', 'Discovery']]}, self.f), [('col', 'd')])
        self.assertEqual(g.candidatas('Primera', {'Primera': [['uno', 'La 1']]}, self.f), [('uno', 'l1'), ('dos', 'La 1.es')])
        self.assertEqual(g.candidatas('La 1', {'La 1': None}, self.f), [])

    def test_marcas_de_paquete_y_de_copia(self):
        for n, q in (('[ZAP] LA 1', 'LA 1'), ('M+LaLigaTV HD B', 'M+LaLigaTV HD'), ('M+LaLigaTV 4k [D]', 'M+LaLigaTV 4k'), ('TELENOVELAS B', 'TELENOVELAS B'),
                     ('M+LaLigaTV 6 HD [MULTIPANTALLA]', 'M+LaLigaTV 6 HD [MULTIPANTALLA]'), ('DAZN F1 [720- HEVC] B', 'DAZN F1 [720- HEVC]'), ('Canal C', 'Canal C')):
            self.assertEqual(g.sin_marca(n), q)

    def test_pareja_que_ya_no_esta(self):
        self.assertEqual(g.candidatas('Rara', {'Rara': [['uno', 'No existe'], ['caida', 'X']]}, self.f), [])

    def test_encadena_cuando_se_acaba(self):
        v, u = g.encadena([('uno', 'l1'), ('dos', 'La 1.es')], self.f, AH)
        self.assertEqual((len(v), u), (40, [('uno', 'l1'), ('dos', 'La 1.es')]))
        self.assertTrue(all(v[k][1] <= v[k + 1][0] for k in range(len(v) - 1)))

    def test_no_encadena_si_dicen_cosas_distintas(self):
        otro = [(a, b, {'titulo': 'Z' + str(a)}) for a, b, _ in irregular(60, semilla=71)]
        f = {'a': fuente('a', {'1': ('X', irregular(20, semilla=3))}), 'b': fuente('b', {'1': ('X', otro)})}
        self.assertEqual(g.encadena([('a', '1'), ('b', '1')], f, AH)[1], [('a', '1')])

    def test_rellena_huecos_sin_pisar(self):
        sal = [(0, 60, {'titulo': 'a'}), (120, 180, {'titulo': 'c'})]
        v = [(0, 55, {'titulo': 'a'}), (55, 122, {'titulo': 'b'}), (122, 180, {'titulo': 'c'}), (180, 240, {'titulo': 'd'}), (30, 200, {'titulo': 'largo'})]
        self.assertEqual([(a, b, d['titulo']) for a, b, d in g.huecos(sal, v)], [(60, 120, 'b'), (180, 240, 'd')])

    def test_la_que_no_se_renueva_cede_solo_si_dice_otra_cosa(self):
        largo = {str(k): ('Canal %d' % k, progs(24 * 6)) for k in range(9)}
        buena = [(a, b, {'titulo': 'Nuevo%d' % a}) for a, b, _ in progs(60)]
        for vieja, gana in ((progs(30), 'dm'), ([(a, b, {'titulo': 'Antiguo%d' % (a * 7)}) for a, b, _ in progs(30)], 'tv')):
            f = {'dm': fuente('dm', dict(largo, n=('Neox', vieja))), 'tv': fuente('tv', {'n': ('Neox', progs(60) if gana == 'dm' else buena)})}
            self.assertIn('n', f['dm'].viejas)
            self.assertEqual(g.encadena([('dm', 'n'), ('tv', 'n')], f, AH)[1][0][0], gana)

    def test_la_que_solo_repite_el_nombre_va_la_ultima(self):
        f = {'a': fuente('a', {'1': ('M+ LaLiga HDR', [(AH - 60, AH + 900, {'titulo': 'M+ LALIGA HDR'})])}), 'b': fuente('b', {'1': ('M+ LaLiga HDR', progs(9))})}
        self.assertEqual(g.encadena([('a', '1'), ('b', '1')], f, AH)[1], [('b', '1')])
        self.assertEqual(g.encadena([('a', '1')], f, AH)[1], [('a', '1')])

    def test_un_canal_de_una_sola_serie_no_es_relleno(self):
        for sub, si in ((lambda k: 'Episodio %d' % k, False), (lambda k: '', True), (lambda k: 'Lo mismo', True)):
            self.assertEqual(g.relleno('Merlí', [(a, b, {'titulo': 'Merlí', 'sub': sub(k)}) for k, (a, b, _) in enumerate(progs(30))]), si)
        self.assertTrue(g.relleno('Cocina', [(a, b, {'titulo': 'La pera'}) for a, b, _ in progs(30)]))
        self.assertFalse(g.relleno('Cocina', [(a, b, {'titulo': 'La pera'}) for a, b, _ in progs(4)]))

    def test_lo_de_otra_plataforma_solo_si_lo_confirman_dos(self):
        """Pluto solo dice «Top Gear»: lo que ponga Samsung con ese nombre puede ser otra señal, salvo que otra guia independiente diga lo mismo."""
        nada = [(a, b, {'titulo': 'Top Gear'}) for a, b, _ in progs(40)]
        f = {'plu': fuente('plu', {'1': ('Top Gear', nada)}, primero_en='PLUTO'), 'sam': fuente('sam', {'1': ('Top Gear', irregular(40))})}
        self.assertEqual(g.monta({'PLUTO TV': ['Top Gear']}, {}, f, AH)[1], {'Top Gear': ('plu', 'Top Gear')})
        self.assertEqual(g.monta({'OCIO': ['Top Gear']}, {}, f, AH)[1], {'Top Gear': ('sam', 'Top Gear')})
        self.assertEqual(g.monta({'PLUTO TV': ['Top Gear']}, {'Top Gear': [['sam', 'Top Gear']]}, f, AH)[1], {'Top Gear': ('sam', 'Top Gear')})
        for origen, gana in (('sam', 'plu'), ('ple', 'sam')):
            f['ple'] = fuente('ple', {'1': ('Top Gear', irregular(40))}, origen=origen)
            self.assertEqual(g.monta({'PLUTO TV': ['Top Gear']}, {}, f, AH)[1], {'Top Gear': (gana, 'Top Gear')}, origen)

    def test_un_nombre_que_acaba_en_puntos(self):
        f = {'plu': fuente('plu', {'1': ('Érase una vez...', progs(9))})}
        self.assertEqual(g.candidatas('Érase una vez...', {}, f), [('plu', '1')])
        self.assertEqual(g.candidatas('Érase una..', {}, f), [])

    def test_en_su_grupo_va_por_delante(self):
        f = {'uno': fuente('uno', {'1': ('Runtime Acción', progs(5))}), 'tiv': fuente('tiv', {'2': ('Runtime Acción', progs(5))}, primero_en='TIVIFY')}
        self.assertEqual(g.candidatas('Runtime Acci', {}, f, 'TIVIFY'), [('tiv', '2'), ('uno', '1')])
        self.assertEqual(g.candidatas('Runtime Acción HD', {}, f, 'CANALES'), [('uno', '1'), ('tiv', '2')])

    def test_si_la_primera_no_trae_nada_vale_la_segunda(self):
        self.assertEqual(g.encadena([('uno', 'x'), ('dos', 'v')], self.f, AH)[1], [('dos', 'v')])
        self.assertEqual(g.encadena([('uno', 'l1')], self.f, AH + 99999), ([], []))


class Montar(unittest.TestCase):
    def setUp(self):
        self.f = {'uno': fuente('uno', {'ml2': ('M+ LaLiga 2', progs(6, titulo='D')), 'ml': ('M+ LaLiga', progs(6, titulo='U')), 'sep': ('La Séptima', progs(6))})}
        self.canales = {'A': ['M+LaLigaTV SD', 'M+LaLigaTV 4k', 'M+LaLigaTV 2 HD', 'M+LaLigaTV 2 HD B'], 'B': ['La Septima 4K', 'Nadie HD', 'M+LaLigaTV SD']}

    def test_una_guia_con_todos_sus_nombres(self):
        s, d = g.monta(self.canales, {}, self.f, AH)
        self.assertEqual(len(s), 3)
        self.assertEqual(s[0][1][:2], ['M+LaLigaTV SD', 'M+LaLigaTV 4k'])
        self.assertEqual(d['M+LaLigaTV 2 HD B'], ('uno', 'M+ LaLiga 2'))
        self.assertIsNone(d['Nadie HD'])
        noms = [n.lower() for x in s for n in x[1]]
        self.assertEqual(len(noms), len(set(noms)), 'un nombre, en una sola guia')
        self.assertIn('m+laligatv fhd', noms)
        self.assertIn('la septima full hd', noms)

    def test_las_variantes_no_se_comen_otro_canal(self):
        self.assertIn('LA 1 4K', g.variantes('LA 1 HD'))
        self.assertNotIn('LA 1 4K B HD', g.variantes('LA 1 HD'))
        self.assertIn('M+LaLigaTV 4', g.variantes('M+LaLigaTV 4 4k'))
        self.assertNotIn('M+LaLigaTV', g.variantes('M+LaLigaTV 4 4k'))
        self.assertIn('DAZN F1 HD', g.variantes('DAZN F1 [720- HEVC]'))
        s, d = g.monta({'A': ['M+LaLigaTV 4k', 'M+LaLigaTV 2 4k']}, {}, self.f, AH)
        self.assertEqual([x[1][0] for x in s], ['M+LaLigaTV 4k', 'M+LaLigaTV 2 4k'])

    def test_el_identificador_no_depende_de_la_fuente(self):
        self.assertEqual([g.identificador(n) for n in ('LA 1 4K', '[ZAP] LA 1', 'M+LaLigaTV 2 HD B', 'BEIN SPORTS ñ FHD', 'HD')],
                         ['guia.la-1', 'guia.la-1', 'guia.m+laligatv-2', 'guia.bein-sports-n', 'guia.hd'])
        otra = {'dos': fuente('dos', {'z9': ('La Séptima', progs(6))})}
        self.assertEqual(g.monta({'B': ['La Septima 4K']}, {}, otra, AH)[0][0][0], g.monta({'B': ['La Septima 4K']}, {}, self.f, AH)[0][0][0])

    def test_xml_bien_formado_y_en_su_ventana(self):
        v = [(AH - 9999, AH - 9000, {'titulo': 'viejo'}), (AH, AH + 60, {'titulo': 'A & B <"c">', 'desc': "d'e", 'tipo': 't', 'icono': 'https://x/?a=1&b=2'}), (AH + 99999, AH + 99999 + 9, {'titulo': 'lejos'})]
        t, n = g.escribe([('i&d', ['Año "1" & más'], v, ['uno']), ('i&d', ['Otro'], v, ['uno'])], AH - 60, AH + 600)
        r = ET.fromstring(t.encode())
        self.assertEqual((n, len(r.findall('programme')), r.find('channel/display-name').text), (2, 2, 'Año "1" & más'))
        self.assertEqual(r.find('programme/title').text, 'A & B <"c">')
        self.assertEqual(len({c.get('id') for c in r.findall('channel')}), 2)
        self.assertEqual({p.get('channel') for p in r.findall('programme')}, {c.get('id') for c in r.findall('channel')})


class Entero(unittest.TestCase):
    def corre(self, con):
        """main() con dos canales en la lista y una guia que trae «con» de ellos."""
        x = '<tv>%s</tv>' % ''.join('<channel id="{0}"><display-name>Canal {0}</display-name></channel><programme start="{1}" stop="{2}" channel="{0}"><title>T</title></programme>'.format(
            k, g.texto_hora(int(g.time.time() // 60) - 30), g.texto_hora(int(g.time.time() // 60) + 30)) for k in range(1, con + 1))
        lis = {'canales.json': {'G': ['Canal 1 HD', 'Canal 2 HD', 'Canal 3 HD']}, 'parejas.json': {'_nota': 'x'}, 'fuentes.json': {'fuentes': [{'nombre': 'f', 'url': 'http://x'}]}}
        with tempfile.TemporaryDirectory() as d:
            s = os.path.join(d, 'guia.xml.gz')
            with open(s, 'wb') as f:
                f.write(b'antes')
            with mock.patch.object(g, 'baja', return_value=(x.encode(), '')), mock.patch.object(g, 'carga', side_effect=lambda n, si_no=None: lis[n]), \
                    mock.patch.object(sys, 'argv', ['x', '--sale', s, '--informe']), redirect_stdout(io.StringIO()) as o:
                r = g.main()
            with open(s, 'rb') as f:
                return r, f.read(), o.getvalue()

    def test_hace_el_fichero(self):
        r, b, o = self.corre(2)
        self.assertEqual(r, 0, o)
        self.assertEqual(len(ET.fromstring(gzip.decompress(b)).findall('channel')), 2)
        self.assertIn('2 de 3 canales con guia', o)

    def test_con_media_lista_sin_guia_no_pisa_la_de_ayer(self):
        r, b, o = self.corre(1)
        self.assertEqual((r, b), (1, b'antes'), o)

    def test_si_una_guia_no_contesta_vale_su_copia(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(g.time, 'sleep'), mock.patch.object(g.urllib.request, 'urlopen', side_effect=OSError('caida')):
            self.assertIsNone(g.baja('http://x/y.xml', d)[0])
            r = os.path.join(d, 'http_x_y_xml')
            with open(r, 'wb') as f:
                f.write(b'<programme')
            self.assertEqual(g.baja('http://x/y.xml', d), (b'<programme', ''), 'recien bajada: ni se pide')
            os.utime(r, (1, 1))
            self.assertEqual((g.baja('http://x/y.xml', d)[0], 'copia' in g.baja('http://x/y.xml', d)[1]), (b'<programme', True))

    def test_una_descarga_cortada_a_medias_es_que_no_contesta(self):
        class Corta:
            __enter__, __exit__ = lambda s: s, lambda s, *a: False

            def read(self):
                raise g.http.client.IncompleteRead(b'<programme', 4986)

        with tempfile.TemporaryDirectory() as d, mock.patch.object(g.time, 'sleep'), mock.patch.object(g.urllib.request, 'urlopen', return_value=Corta()) as pide:
            self.assertEqual((g.baja('http://x/y.xml', d)[0], pide.call_count), (None, 2))
            self.assertEqual(os.listdir(d), [], 'lo cortado no se guarda')

    def test_la_que_pide_una_descarga_al_dia_no_se_baja_en_cada_pasada(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(g.time, 'sleep'), mock.patch.object(g, 'lee', return_value=({}, {})), \
                mock.patch.object(g.urllib.request, 'urlopen', side_effect=OSError('caida')) as pide:
            r = os.path.join(d, 'http_x_y_xml')
            with open(r, 'wb') as f:
                f.write(b'<programme')
            for horas, cada, pedidas in ((4, 22, 0), (21, 22, 0), (23, 22, 2), (4, None, 2), (0.1, None, 0)):
                pide.reset_mock()
                os.utime(r, (g.time.time() - horas * 3600,) * 2)
                f = {'nombre': 'f', 'url': 'http://x/y.xml'}
                g.lee_fuentes([dict(f, cada=cada) if cada else f], 0, d, dice=lambda *a: None)
                self.assertEqual(pide.call_count, pedidas, (horas, cada))


class Listas(unittest.TestCase):
    def test_las_del_proyecto_cuadran(self):
        fs = g.carga('fuentes.json')['fuentes']
        self.assertEqual(len({f['nombre'] for f in fs}), len(fs))
        self.assertTrue(all(f['url'].startswith('https://') for f in fs))
        canales = g.carga('canales.json')
        if canales:
            self.assertEqual(sorted(canales), ['CANALES', 'PLUTO', 'TIVIFY'], 'los grupos de la lista no se publican')
            todos = {n for v in canales.values() for n in v}
            for k, v in g.carga('parejas.json').items():
                if not k.startswith('_'):
                    self.assertIn(k, todos, 'pareja de un canal que no esta en la lista')
                    self.assertTrue(v is None or all(f in {x['nombre'] for x in fs} for f, _ in v), k)
            for t in (json.dumps(canales), json.dumps(fs)):
                self.assertNotRegex(t.lower(), r'username|password|get\.php|xmltv\.php|player_api')


if __name__ == '__main__':
    unittest.main()
