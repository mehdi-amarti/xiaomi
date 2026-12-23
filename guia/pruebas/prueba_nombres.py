"""El emparejado de nombres (nombres_tv.py) contra los 625 canales que publicaba la guia dobleM el 22/12/2026."""
import json
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
from nombres_tv import busca, clave, indice, plano, ALIAS_NOMBRES  # noqa: E402

with open(os.path.join(AQUI, 'guia_dobleM.json'), encoding='utf-8') as f:
    GUIA = {i: [n] for i, n in json.load(f)}
IDX = indice(GUIA)
CALIDADES = ('HD', 'FHD', 'FULL HD', 'FullHD', 'UHD', 'ULTRA HD', '4K', '4k', '8K', 'SD', 'LQ', 'HEVC', 'H265', 'H.265', 'x264', 'RAW', 'VIP',
             '1080p', '720p', '1080', '50FPS', '60 fps', '[HD]', '(FHD)', '| 4K', '4K HEVC', 'FHD 50FPS', '⁴ᴷ', 'ᴴᴰ', 'ᶠᴴᴰ', 'ᴿᴬᵂ')


class Nombres(unittest.TestCase):
    def test_cada_canal_con_cada_calidad_vuelve_a_su_canal(self):
        mal = []
        for i, (n,) in GUIA.items():
            if clave(n)[1]:
                continue
            for q in CALIDADES:
                for v in (n + ' ' + q, 'ES| ' + n + ' ' + q, n.upper() + ' ' + q, n.lower() + ' ' + q):
                    if busca(v, IDX) != i:
                        mal.append((v, i, busca(v, IDX)))
        self.assertEqual(mal, [])

    def test_ningun_par_de_canales_de_la_guia_se_confunde(self):
        propios = {i: clave(n) for i, (n,) in GUIA.items() if not clave(n)[1]}
        self.assertEqual(len(set(propios.values())), len(propios))

    def test_los_de_su_lista(self):
        for n, q in {'LA 1 4K': 'La 1 HD', 'LA 1 SD': 'La 1 HD', 'La Septima 4K': 'La Séptima', 'BEMAD FHD': 'Be Mad', 'FDF FHD': 'Factoría de Ficción',
                     'Hollywood 4K': 'Canal Hollywood HD', 'TRECE TV SD': 'TRECE', 'Sundance 4K': 'Sundance TV', 'M+LaLigaTV SD': 'M+ LaLiga HD',
                     'M+LaLigaTV 4k': 'M+ LaLiga HD', 'M+LaLigaTV 2 4K': 'M+ LaLiga 2 HD', 'M+LaLigaTV 3 SD': 'M+ LaLiga 3 HD', 'M+LaLigaTV 4 4k': 'M+ LaLiga 4',
                     'M+LaLigaTV 7 HD': None, 'M+LaLigaTV 6 4k [MULTIPANTALLA]': None, 'LALIGA INSIDE': None, 'DAZN EVENTOS 4': None,
                     'EVENTOS 01 FHD (DAZN)': None, 'DAZN LA LIGA HD': 'DAZN LaLiga HD', 'DAZN MOTO GP HD': 'DAZN MotoGP', 'UFC HD': None}.items():
            self.assertEqual(busca(n, IDX), q, n)

    def test_lo_que_parece_lo_mismo_y_no_lo_es(self):
        """Numeros, +1, BAR, HDR, INT, SAT, ON y otro pais: nunca heredan la guia del canal que se les parece."""
        for n, malo in (('Antena 3 +1 HD', 'Antena 3 HD'), ('Eurosport 2 HD', 'Eurosport 1 HD'), ('DAZN 2 FHD', 'DAZN 1 HD'), ('DAZN F1 4K', 'DAZN 1 HD'),
                        ('DAZN LaLiga 2 HD', 'DAZN LaLiga HD'), ('M+ LaLiga HDR', 'M+ LaLiga HD'), ('DAZN 1 BAR HD', 'DAZN 1 HD'), ('LaLiga TV BAR 2', 'LaLiga TV BAR'),
                        ('Telemadrid INT HD', 'Telemadrid'), ('Canal Extremadura SAT HD', 'Canal Extremadura'), ('etb1ON HD', 'etb1'), ('M+ Vamos 2 HD', 'M+ Vamos HD'),
                        ('La Otra HD', 'Telemadrid'), ('La 8 Burgos HD', 'La 8 Leon'), ('FR: France 2 HD', 'France 2'), ('PT| Eurosport 1 HD', 'Eurosport 1 HD'),
                        ('GolfHD', 'Replay'), ('GOLFHD', 'Replay'), ('AMC Crime HD', 'AMC HD'), ('Mezzo Live HD', 'Mezzo'), ('Canal Sur Andalucia HD', 'Canal Sur HD'),
                        ('M+LaLigaTV 2 SD', 'M+ LaLiga HD'), ('La 2 HD', 'La 1 HD')):
            self.assertNotEqual(busca(n, IDX), malo, n)

    def test_pegado_y_adornos(self):
        for n, q in {'LA 1HD': 'La 1 HD', 'La 14K': 'La 1 HD', 'La 1FHD': 'La 1 HD', 'NeoxHD': 'Neox', 'La 1⁴ᴷ': 'La 1 HD', 'M. Accion HD': 'M+ Acción HD', 'Movistar Accion FHD': 'M+ Acción HD',
                     'LaLiga por M+ HD': 'M+ LaLiga HD', '[ES] Neox HD': 'Neox', '|ES| Nova FHD': 'Nova', 'ES - Clan 4K': 'Clan', 'Teledeporte | ES': 'Teledeporte'}.items():
            self.assertEqual(busca(n, IDX), q, n)
        self.assertEqual(plano('La 1⁴ᴷ'), 'La 1 4K')

    def test_todos_los_alias_llevan_a_un_canal_de_la_guia(self):
        self.assertEqual([a for a in ALIAS_NOMBRES if busca(a + ' HD', IDX) is None], [])

    def test_vacios(self):
        for n in ('LaLiga TV Hypermotion..', 'M+ Liga de Campeones…', '', ' ', 'HD', '4K', '####', '|', 'ES|'):
            self.assertIsNone(busca(n, IDX), repr(n))


if __name__ == '__main__':
    unittest.main()
