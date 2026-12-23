#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""La lista y los perfiles que van en el proyecto, contra el estado real de una Mi Box S (pruebas/mibox_real.json,
sus 90 paquetes como estaban antes de limpiarla) en el adb de mentira. No tocan ningun aparato.

  python3 pruebas/prueba_real.py
"""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, RAIZ)
sys.path.insert(0, AQUI)
import adb_falso  # noqa: E402
import limpia_tv  # noqa: E402

ADB = '192.0.2.10:5555'               # direccion de documentacion: solo es un texto para el adb de mentira
TIVIMATE, VLC, NETFLIX = 'ar.tvplayer.tv', 'org.videolan.vlc', 'com.netflix.ninja'
# lo que el perfil mibox quita de una Mi Box S recien puesta, en el orden en que se toca lo que tiene orden fijo
PRIMEROS = ['com.xiaomi.mitv.updateservice', 'com.mitv.download.service']
ULTIMOS = ['com.google.android.tvrecommendations', 'com.google.android.partnersetup']
APROBADO = set(PRIMEROS + ULTIMOS + [
    'com.mitv.tvhome.mitvplus', 'android.autoinstalls.config.xiaomi.mibox3', 'android.autoinstalls.config.xioami.mibox3',
    'com.mitv.tvhome.michannel', 'com.miui.tv.analytics', 'com.xm.webcontent', 'tv.alphonso.alphonso_eula',
    'com.google.android.feedback', 'com.google.android.tv.bugreportsender', 'com.google.android.syncadapters.calendar',
    'com.google.android.syncadapters.contacts', NETFLIX, 'com.google.android.tv', 'com.google.android.youtube.tvmusic',
    'com.google.android.apps.mediashell', 'com.mitv.milinkservice', 'com.mitv.videoplayer', 'com.google.android.katniss',
    'com.google.android.speech.pumpkin', 'com.google.android.backdrop', 'com.android.camera2', 'com.android.printspooler',
    'com.google.android.marvin.talkback'])
YA = {'com.amazon.amazonvideo.livingroom', 'com.google.android.youtube.tv', 'com.google.android.play.games',
      'com.google.android.videos', 'com.mitv.tvhome.atv'}
INTOCABLES = [TIVIMATE, VLC, 'android', 'com.android.systemui', 'com.android.tv.settings', 'com.android.bluetooth',
              'com.google.android.gms', 'com.google.android.gsf', 'com.google.android.webview', 'com.google.android.tvlauncher',
              'com.google.android.inputmethod.latin', 'com.google.android.tungsten.setupwraith', 'mitv.service',
              'com.droidlogic', 'com.android.providers.tv', 'com.android.providers.media', 'com.android.vending',
              'com.xiaomi.android.tvsetup.partnercustomizer', 'com.android.dreams.basic']
ESCRITURAS = ('pm uninstall', 'pm disable', 'pm enable', 'settings put', 'settings delete', 'install-existing',
              ' install ', 'install-multiple', 'reboot', 'pm clear')


class Real(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='limpia_real_')
        self.estado = os.path.join(self.tmp, 'aparato.json')
        self.log = os.path.join(self.tmp, 'adb.log')
        shutil.copy(os.path.join(AQUI, 'mibox_real.json'), self.estado)

        def adb(*args, tiempo=90, serie=True, junto=True):
            orden = (['-s', limpia_tv.SERIE] if serie and limpia_tv.SERIE else []) + list(args)
            rc, out, err = adb_falso.corre(orden, self.estado, self.log)
            return rc, (out + (err if junto else '')).replace('\r', '')

        self.parches = [mock.patch.object(limpia_tv, 'adb', adb),
                        mock.patch.object(limpia_tv, 'COPIAS', os.path.join(self.tmp, 'copias')),
                        mock.patch.object(limpia_tv, 'LISTA', os.path.join(RAIZ, 'listas', 'paquetes.json')),
                        mock.patch.object(limpia_tv, 'PERFILES', os.path.join(RAIZ, 'perfiles')),
                        mock.patch.object(limpia_tv, 'SERIE', None),
                        mock.patch.object(limpia_tv.time, 'sleep', lambda s: None),
                        mock.patch.object(sys, 'stdin', io.StringIO(''))]
        for p in self.parches:
            p.start()

    def tearDown(self):
        for p in self.parches:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def lee(self):
        with open(self.estado, encoding='utf-8') as f:
            return json.load(f)

    def pon(self, e):
        with open(self.estado, 'w', encoding='utf-8') as f:
            json.dump(e, f)

    def corre(self, *args):
        sal, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(sal), contextlib.redirect_stderr(err):
            rc = limpia_tv.main(list(args))
        return rc, sal.getvalue() + err.getvalue()

    def ordenes(self):
        if not os.path.isfile(self.log):
            return []
        with open(self.log, encoding='utf-8') as f:
            return [l.strip() for l in f]

    def escrituras(self):
        return [o for o in self.ordenes() if any(x in o for x in ESCRITURAS)]

    def plan(self, perfil, *mas):
        rc, out = self.corre('plan', '--perfil', perfil, '--json', *mas)
        self.assertEqual(rc, 0, out)
        return json.loads(out)

    def foto(self):
        e = self.lee()
        return dict((p, (d['presente'], d['activo'])) for p, d in e['paquetes'].items()), e['ajustes']

    def hecho(self):
        d = limpia_tv.COPIAS
        with open(os.path.join(d, sorted(os.listdir(d))[0], 'hecho.json'), encoding='utf-8') as f:
            return json.load(f)

    # ------------------------------------------------------------ la lista y los perfiles que van en el proyecto
    def test_r01_la_lista_vale_para_los_dos_perfiles_y_no_quita_lo_que_no_debe(self):
        with open(os.path.join(RAIZ, 'listas', 'paquetes.json'), encoding='utf-8') as f:
            fichas = json.load(f)['paquetes']
        claves = {'que', 'grupo', 'mibox', 'tv', 'riesgo', 'riesgo_tv', 'orden', 'aunque_instalada', 'nota', 'nota_mibox',
                  'nota_tv', 'si_quita', 'si_quita_mibox', 'si_quita_tv', 'si_queda', 'si_queda_mibox', 'si_queda_tv'}
        for pkg, f in fichas.items():
            self.assertTrue(limpia_tv.NOMBRE_OK.fullmatch(pkg), pkg)
            self.assertFalse(set(f) - claves, pkg)
            self.assertTrue(f.get('que'), pkg)
            for col in ('mibox', 'tv'):
                self.assertIn(f.get(col), ('quitar', 'dejar', 'proteger'), pkg)
            self.assertIn(f.get('riesgo'), ('bajo', 'medio', 'alto'), pkg)
            if limpia_tv.protegido(pkg):                      # la lista no contradice al suelo fijo del programa
                self.assertNotEqual(f['mibox'], 'quitar', pkg)
                self.assertNotEqual(f['tv'], 'quitar', pkg)
        for col in ('mibox', 'tv'):
            lista = limpia_tv.carga_lista(col)
            self.assertEqual(len(lista), len(fichas))
            for pkg in (TIVIMATE, VLC):
                self.assertEqual(lista[pkg]['accion'], 'proteger', pkg)
        self.assertEqual(limpia_tv.carga_lista('tv')[NETFLIX]['accion'], 'proteger')
        mibox, tv = limpia_tv.carga_perfil('mibox'), limpia_tv.carga_perfil('tv')
        self.assertEqual((mibox['apps_instaladas'], sorted(mibox['se_quedan'])), ('quitar', [TIVIMATE, VLC]))
        self.assertTrue(mibox['solo_en'])                     # el que desinstala lo instalado a mano, atado a su aparato
        self.assertEqual((tv['apps_instaladas'], tv['se_quedan']), ('dejar', [NETFLIX]))
        self.assertTrue(mibox['a_mano'] and tv['a_mano'])

    def test_r09_el_perfil_de_la_tele_en_otros_xiaomi(self):
        """En los modelos de los que hay listado publico: todo conocido, y nada de lo que hace falta entre lo que se quita."""
        with open(os.path.join(AQUI, 'otros_xiaomi.json'), encoding='utf-8') as f:
            modelos = json.load(f)['modelos']
        self.assertGreaterEqual(len(modelos), 7)
        perfil, lista = limpia_tv.carga_perfil('tv'), limpia_tv.carga_lista('tv')
        for modelo, pkgs in modelos.items():
            lz = [p for p in ('com.google.android.apps.tv.launcherx', 'com.google.android.tvlauncher') if p in pkgs]
            self.assertTrue(lz, modelo)
            d = {'ruta': '/system/x', 'instalador': '', 'sistema': True, 'presente': True, 'activo': True, 'actualizado': False}
            estado = {'paquetes': dict((p, dict(d)) for p in pkgs), 'lanzador': lz[0] + '/.Main', 'iconos': [],
                      'teclado': 'com.google.android.inputmethod.latin', 'webview': 'com.google.android.webview', 'entradas_tv': []}
            plan = limpia_tv.monta_plan(estado, perfil, lista)
            quita = [e['pkg'] for e in limpia_tv.por_quitar(plan)]
            self.assertEqual([e['pkg'] for e in plan if e.get('desconocido')], [], modelo)
            self.assertGreater(len(quita), 14, modelo)
            self.assertFalse([p for p in quita if limpia_tv.protegido(p) or 'netflix' in p or p in lz], modelo)
            for p in ('com.google.android.apps.mediashell', 'com.google.android.katniss', 'com.google.android.tv', 'com.android.vending'):
                self.assertNotIn(p, quita, modelo)
            self.assertNotIn('com.xiaomi.mitv.updateservice', quita, modelo)       # con riesgo alto: solo si se pide

    # ------------------------------------------------------------ el plan de la Mi Box: el aprobado
    def test_r02_el_plan_de_la_mi_box_es_el_aprobado(self):
        d = self.plan('mibox')
        plan = dict((e['pkg'], e) for e in d['plan'])
        self.assertEqual(len(plan), 90)
        quita = limpia_tv.por_quitar(d['plan'])
        self.assertEqual(set(e['pkg'] for e in quita), APROBADO)
        self.assertEqual(len(quita), 27)
        self.assertEqual([e['pkg'] for e in quita if limpia_tv.se_desinstala(e)], [])       # nada se desinstala
        self.assertEqual(set(p for p, e in plan.items() if e.get('ya')), YA)
        self.assertEqual([e['pkg'] for e in quita[:2]], PRIMEROS)
        self.assertEqual([e['pkg'] for e in quita[-2:]], ULTIMOS)
        for pkg in INTOCABLES:
            self.assertNotEqual(plan[pkg]['accion'], 'quitar', pkg)
        self.assertEqual([(a['ns'], a['clave'], a['valor']) for a in d['ajustes']],
                         [('secure', 'screensaver_components', 'com.android.dreams.basic/.Colors')])
        self.assertEqual(d['pegas'], [])
        self.assertFalse([p for p, e in plan.items() if e.get('desconocido')])      # la lista conoce sus 90 paquetes

    def test_r03_el_plan_escrito_no_recorta_nada_y_dice_lo_que_toca(self):
        d = self.plan('mibox')
        rc, out = self.corre('plan', '--perfil', 'mibox')
        self.assertEqual(rc, 0, out)
        junto = re.sub(r'\s+', ' ', out)
        for e in d['plan']:
            self.assertIn(re.sub(r'\s+', ' ', limpia_tv.texto_de(e)), junto, e['pkg'])
        self.assertIn('SE QUITA (27)', out)
        self.assertNotIn('se desinstalan del todo', out)
        self.assertIn('Se desactivan; se pueden volver a activar, tambien desde Ajustes > Apps (27)', out)
        self.assertIn('YA ESTABAN DESACTIVADOS: no hay que tocarlos (5)', out)
        self.assertNotIn('NO ESTAN EN LAS LISTAS', out)
        self.assertIn('A MANO EN LA TELE', out)
        tienda = junto.split(' com.android.vending ', 1)[1][:300]
        self.assertIn('TiviMate y VLC', tienda)
        self.assertNotIn('Netflix', tienda)                   # en la Mi Box Netflix se quita: la tienda no se queda por ella
        netflix = junto.split(' ' + NETFLIX + ' ', 1)[1][:200]
        self.assertIn('110 MB', netflix)

    # ------------------------------------------------------------ aplicar, comprobar, reiniciar y deshacer
    def test_r04_aplica_comprueba_reinicia_y_deshace(self):
        antes = self.foto()
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si', '--aparato', ADB)
        self.assertEqual(rc, 0, out)
        self.assertIn('Hecho: 27 paquetes quitados, 0 sin quitar; 1 ajustes puestos, 0 sin poner.', out)
        e = self.lee()
        for pkg in APROBADO | YA:
            self.assertTrue(e['paquetes'][pkg]['presente'] and not e['paquetes'][pkg]['activo'], pkg)
        for pkg, d in e['paquetes'].items():
            if pkg not in APROBADO | YA:
                self.assertEqual((d['presente'], d['activo']), antes[0][pkg], pkg)      # lo demas, como estaba
        self.assertEqual(e['ajustes']['secure']['screensaver_components'], 'com.android.dreams.basic/.Colors')
        escritas = self.escrituras()
        self.assertEqual(len(escritas), 28)                   # 27 paquetes y un ajuste: ni una orden de mas
        self.assertTrue(all('pm disable-user --user 0 ' in o or 'settings put secure screensaver_components' in o
                            for o in escritas), escritas)
        self.assertTrue(all(o.startswith('-s %s ' % ADB) for o in self.ordenes() if not o.startswith('devices')))
        tocados = [o.split()[-1] for o in escritas if 'pm disable-user' in o]
        self.assertEqual(set(tocados), APROBADO)
        self.assertEqual(tocados[:2], PRIMEROS)
        self.assertEqual(tocados[-2:], ULTIMOS)
        self.assertLess(escritas.index(next(o for o in escritas if 'screensaver_components' in o)),
                        escritas.index(next(o for o in escritas if o.endswith('com.google.android.backdrop'))))
        h = self.hecho()
        self.assertEqual(set(h['ya']), YA)
        self.assertEqual(h['desconocidos'], [])
        self.assertNotIn('parado', h)

        rc, out = self.corre('comprueba', '--perfil', 'mibox', '--aparato', ADB)
        self.assertEqual(rc, 0, out)
        self.assertNotIn('MAL', out)
        self.assertIn('lo quitado sigue quitado (27)', out)
        self.assertIn('lo que ya estaba desactivado sigue asi (5)', out)
        self.assertIn('bien  lo quitado no tiene procesos en marcha', out)
        for pkg in (TIVIMATE, VLC):
            self.assertIn('bien  app: ' + pkg, out)
        limpio = self.foto()
        rc, out = self.corre('comprueba', '--perfil', 'mibox', '--reinicia', '--aparato', ADB)
        self.assertEqual(rc, 0, out)
        self.assertNotIn('MAL', out)
        self.assertEqual(self.foto(), limpio)
        self.assertEqual(len([o for o in self.ordenes() if o.split()[-1] == 'reboot']), 1)

        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si', '--aparato', ADB)[0], 0)     # repetir no hace nada
        self.assertEqual(len(os.listdir(limpia_tv.COPIAS)), 1)
        rc, out = self.corre('deshace', '--aparato', ADB)
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.foto(), antes)
        self.assertFalse([o for o in self.ordenes() if 'install' in o and 'shell' not in o])        # nada que reinstalar

    def test_r05_si_algo_de_lo_quitado_o_de_lo_ya_desactivado_vuelve_se_ve(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si', '--aparato', ADB)[0], 0)
        e = self.lee()
        e['paquetes']['com.mitv.tvhome.atv']['activo'] = True              # PatchWall, repuesto por alguien
        e['paquetes']['com.mitv.tvhome.mitvplus']['activo'] = True         # Xiaomi TV+, reactivada por la tienda
        self.pon(e)
        rc, out = self.corre('comprueba', '--perfil', 'mibox', '--aparato', ADB)
        self.assertEqual(rc, 1, out)
        self.assertIn('HAN VUELTO com.mitv.tvhome.mitvplus', out)
        self.assertIn('lo que ya estaba desactivado sigue asi (5): HAN VUELTO com.mitv.tvhome.atv', out)
        rc, out = self.corre('plan', '--perfil', 'mibox', '--aparato', ADB)
        self.assertIn('SE QUITA (2)', out)                    # y repetir la limpieza los vuelve a quitar

    def test_r06_un_proceso_de_lo_quitado_con_otro_nombre_se_ve_por_su_uid(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si', '--aparato', ADB)[0], 0)
        e = self.lee()
        e['procesos_de_mas'] = [[10022, 'tv.alphonso.alphonsoBackgroundService']]      # su uid de verdad en la Mi Box
        self.pon(e)
        rc, out = self.corre('comprueba', '--perfil', 'mibox', '--aparato', ADB)
        self.assertEqual(rc, 1, out)
        self.assertIn('SIGUEN tv.alphonso.alphonsoBackgroundService', out)
        e['procesos_de_mas'] = [[1000, 'xiaomi.tvservice'], [1000, 'com.xiaomi.android.tvsetup.partnercustomizer']]
        self.pon(e)                                           # los del uid del sistema que se quedan no se le achacan
        rc, out = self.corre('comprueba', '--perfil', 'mibox', '--aparato', ADB)
        self.assertEqual(rc, 0, out)

    def test_r07_las_caidas_propias_de_lo_que_se_quita_no_paran_la_limpieza_de_la_mi_box(self):
        e = self.lee()                                        # en la Mi Box las descargas de Xiaomi se caen solas
        e['al_quitar'] = {'com.xiaomi.mitv.updateservice': {'logcat': ''.join(
            '01-01 19:00:0%d.000  5885  5902 E AndroidRuntime: Process: com.mitv.download.service, PID: 5885\n' % n
            for n in range(4))}}
        self.pon(e)
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si', '--aparato', ADB)
        self.assertEqual(rc, 0, out)
        # pero si lo que se cae es un proceso fijo de Xiaomi que se queda, para a la primera y repone lo ultimo
        shutil.copy(os.path.join(AQUI, 'mibox_real.json'), self.estado)
        e = self.lee()
        e['al_quitar'] = {'com.miui.tv.analytics': {'logcat': '01-01 19:00:09.000  3766  3766 E AndroidRuntime: Process: '
                                                              'xiaomi.tvservice, PID: 3766\n'}}
        self.pon(e)
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si', '--aparato', ADB)
        self.assertEqual(rc, 1, out)
        self.assertIn('se ha caido xiaomi.tvservice', out)
        self.assertTrue(self.lee()['paquetes']['com.miui.tv.analytics']['activo'])

    # ------------------------------------------------------------ el otro perfil, sobre el mismo aparato
    def test_r08_el_perfil_de_la_tele_no_toca_netflix_ni_lo_instalado_a_mano_ni_desinstala_nada(self):
        d = self.plan('tv')
        plan = dict((e['pkg'], e) for e in d['plan'])
        for pkg in (NETFLIX, TIVIMATE, VLC):
            self.assertNotEqual(plan[pkg]['accion'], 'quitar', pkg)
        quita = limpia_tv.por_quitar(d['plan'])
        self.assertEqual([e['pkg'] for e in quita if limpia_tv.se_desinstala(e)], [])
        for pkg in ('com.google.android.katniss', 'com.google.android.apps.mediashell', 'com.google.android.tv',
                    'com.google.android.backdrop', 'com.xiaomi.mitv.updateservice'):
            self.assertNotEqual(plan[pkg]['accion'], 'quitar', pkg)        # voz, Chromecast, entradas y, sin --con-riesgo, el actualizador
        self.assertTrue(plan['com.xiaomi.mitv.updateservice'].get('dudoso'))
        rc, out = self.corre('plan', '--perfil', 'tv')
        junto = re.sub(r'\s+', ' ', out)
        self.assertNotIn('boton Netflix del mando deja', junto)            # no dice de lo que se queda lo que pasaria al quitarlo
        self.assertNotIn('ya no se puede hablar al mando', junto)
        self.assertIn('MiTV-MSSP3', junto)                                 # el riesgo del actualizador en una tele, dicho


    # ------------------------------------------------------------ lo que se publica
    def test_r10_lo_publicado_no_lleva_datos_de_ningun_aparato_ni_de_nadie(self):
        """Numeros de serie, direcciones de casa, MAC, correos y rutas propias van en copias/, que no se sube."""
        propio = re.compile(r'\b(?:192\.168|10\.\d+|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+\b|\b(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b|'
                            r'\b\d{12,}\b|[\w.+-]+@[\w-]+\.\w+|/(?:Users|home)/\w+')
        ficheros = ['limpia_tv.py', 'LIMPIEZA.md', 'README.md', '.gitignore', 'listas/paquetes.json', 'listas/LICENCIAS.txt', 'pruebas/adb_falso.py', 'pruebas/mibox_real.json',
                    'pruebas/otros_xiaomi.json', 'pruebas/prueba_limpia.py', 'pruebas/prueba_extra.py', 'pruebas/prueba_nuevas.py',
                    'pruebas/prueba_real.py'] + ['perfiles/' + n for n in os.listdir(os.path.join(RAIZ, 'perfiles')) if n.endswith('.json')]
        for nombre in ficheros:
            with open(os.path.join(RAIZ, nombre), encoding='utf-8') as f:
                self.assertEqual(set(propio.findall(f.read())) - {'10000000000001'}, set(), nombre)       # el inventado de las pruebas
        for n in ('mibox', 'mibox2'):
            self.assertEqual(limpia_tv.carga_perfil(n)['solo_en'], ['oneday'])


if __name__ == '__main__':
    unittest.main()
