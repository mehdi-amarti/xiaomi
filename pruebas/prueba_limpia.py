#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pruebas de limpia_tv.py contra un adb de mentira: no tocan ningun aparato ni las copias de verdad.

  python3 pruebas/prueba_limpia.py
"""
import contextlib
import io
import json
import os
import shutil
import signal
import sys
import tempfile
import unittest
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)
import adb_falso  # noqa: E402
import limpia_tv  # noqa: E402

ADB_DE_VERDAD = limpia_tv.adb
LANZADOR = 'com.google.android.tvlauncher'
ANALITICA = 'com.miui.tv.analytics'


def pk(ruta, sistema=True, **mas):
    d = {'ruta': ruta, 'sistema': sistema, 'presente': True, 'activo': True, 'instalador': ''}
    d.update(mas)
    return d


def aparato():
    return {
        'props': {'ro.product.brand': 'Xiaomi', 'ro.product.model': 'MIBOX4', 'ro.product.device': 'oneday',
                  'ro.build.version.release': '9', 'ro.build.version.sdk': '28', 'ro.serialno': 'FALSO123',
                  'ro.build.display.id': 'PI', 'sys.boot_completed': '1'},
        'webview': 'com.google.android.webview',
        'pid': '1234',
        'ajustes': {'global': {'window_animation_scale': '1.0', 'bluetooth_on': '1', 'device_name': 'Mi Box de prueba'},
                    'secure': {'default_input_method': 'com.google.android.inputmethod.latin/.Ime',
                               'screensaver_components': 'com.google.android.backdrop/.Backdrop'}},
        'paquetes': {
            'android': pk('/system/framework/framework-res.apk'),
            'com.android.systemui': pk('/system/priv-app/SystemUI/SystemUI.apk'),
            'com.android.tv.settings': pk('/system/priv-app/TvSettings/TvSettings.apk'),
            'com.android.location.fused': pk('/system/priv-app/FusedLocation/FusedLocation.apk'),
            LANZADOR: pk('/data/app/com.google.android.tvlauncher-1/base.apk', home=5),
            'com.google.android.inputmethod.latin': pk('/system/app/LatinIMEGoogleTvPrebuilt/LatinIME.apk', ime=True),
            'com.google.android.webview': pk('/system/app/WebViewGoogle/WebViewGoogle.apk'),
            'com.google.android.gms': pk('/data/app/com.google.android.gms-1/base.apk'),
            'com.android.vending': pk('/system/priv-app/Phonesky/Phonesky.apk'),
            'com.google.android.youtube.tv': pk('/data/app/com.google.android.youtube.tv-1/base.apk', icono=True),
            'com.netflix.ninja': pk('/system/app/Netflix/Netflix.apk', icono=True),
            'com.google.android.tvrecommendations': pk('/system/priv-app/TvRecs/TvRecs.apk'),
            ANALITICA: pk('/system/app/Analytics/Analytics.apk'),
            'com.google.android.backdrop': pk('/system/app/Backdrop/Backdrop.apk'),
            'com.amazon.amazonvideo.livingroom': pk('/system/app/Prime/Prime.apk', activo=False),
            'com.xiaomi.mitv.updateservice': pk('/system/app/Update/Update.apk'),
            'com.vendor.arriesgado': pk('/system/app/Arriesgado/Arriesgado.apk'),
            'com.vendor.cuidado': pk('/system/app/Cuidado/Cuidado.apk'),
            'com.vendor.desconocido': pk('/system/app/Desconocido/Desconocido.apk', icono=True),
            'com.vendor.terco': pk('/system/app/Terco/Terco.apk'),
            'com.vendor.yaquitado': pk('/system/app/Ya/Ya.apk', presente=False),
            'com.mitv.tvhome.mitvplus': pk('/data/app/com.mitv.tvhome.mitvplus-1/base.apk', sistema=False, instalador='com.android.vending'),
            'ar.tvplayer.tv': pk('/data/app/ar.tvplayer.tv-1/base.apk', sistema=False, icono=True, instalador='com.android.vending'),
            'org.videolan.vlc': pk('/data/app/org.videolan.vlc-1/base.apk', sistema=False, icono=True, instalador='com.android.vending'),
            'org.xbmc.kodi': pk('/data/app/org.xbmc.kodi-1/base.apk', sistema=False, icono=True, instalador='com.android.vending'),
        },
    }


LISTA = {'paquetes': {
    'com.google.android.youtube.tv': {'que': 'YouTube', 'grupo': 'apps', 'mibox': 'quitar', 'tv': 'quitar', 'riesgo': 'bajo'},
    'com.netflix.ninja': {'que': 'Netflix', 'grupo': 'apps', 'mibox': 'quitar', 'tv': 'dejar', 'riesgo': 'bajo'},
    'com.google.android.tvrecommendations': {'que': 'Recomendaciones', 'grupo': 'publicidad', 'mibox': 'quitar', 'tv': 'quitar', 'riesgo': 'bajo'},
    ANALITICA: {'que': 'Telemetria de Xiaomi', 'grupo': 'publicidad', 'mibox': 'quitar', 'tv': 'quitar', 'riesgo': 'bajo'},
    'com.google.android.backdrop': {'que': 'Salvapantallas de Google', 'grupo': 'google', 'mibox': 'quitar', 'tv': 'dejar', 'riesgo': 'medio'},
    'com.amazon.amazonvideo.livingroom': {'que': 'Prime Video', 'grupo': 'apps', 'mibox': 'quitar', 'tv': 'quitar', 'riesgo': 'bajo'},
    'com.xiaomi.mitv.updateservice': {'que': 'Actualizador de Xiaomi', 'grupo': 'xiaomi', 'mibox': 'quitar', 'tv': 'quitar', 'riesgo': 'medio', 'orden': 1},
    'com.vendor.arriesgado': {'que': 'Algo delicado', 'grupo': 'xiaomi', 'mibox': 'quitar', 'tv': 'quitar', 'riesgo': 'alto'},
    'com.vendor.cuidado': {'que': 'Intocable segun las listas', 'grupo': 'xiaomi', 'mibox': 'proteger', 'tv': 'proteger', 'riesgo': 'alto'},
    'com.vendor.terco': {'que': 'El ultimo de la fila', 'grupo': 'xiaomi', 'mibox': 'quitar', 'tv': 'quitar', 'riesgo': 'bajo'},
    'com.vendor.yaquitado': {'que': 'Ya no esta', 'grupo': 'xiaomi', 'mibox': 'quitar', 'tv': 'quitar', 'riesgo': 'bajo'},
    LANZADOR: {'que': 'Lanzador', 'grupo': 'nucleo', 'mibox': 'quitar', 'tv': 'quitar', 'riesgo': 'alto'},
    'com.android.location.fused': {'que': 'Ubicacion', 'grupo': 'nucleo', 'mibox': 'quitar', 'tv': 'quitar', 'riesgo': 'bajo'},
    'com.google.android.gms': {'que': 'Servicios de Google', 'grupo': 'nucleo', 'mibox': 'quitar', 'tv': 'quitar', 'riesgo': 'bajo'},
    'com.mitv.tvhome.mitvplus': {'que': 'Xiaomi TV+', 'grupo': 'xiaomi', 'mibox': 'quitar', 'tv': 'quitar', 'riesgo': 'bajo', 'aunque_instalada': True},
    'mal nombre; rm -rf /': {'que': 'no vale', 'mibox': 'quitar', 'tv': 'quitar'},
}}

MIBOX = {'nombre': 'mibox', 'que': 'Solo TiviMate y VLC', 'columna': 'mibox', 'solo_en': ['MIBOX4'],
         'apps_instaladas': 'quitar', 'se_quedan': ['ar.tvplayer.tv', 'org.videolan.vlc'],
         'se_quitan': ['com.android.systemui', 'com.vendor.cuidado'],
         'ajustes': [{'ns': 'global', 'clave': 'window_animation_scale', 'valor': '0.5', 'que': 'animaciones'},
                     {'ns': 'global', 'clave': 'solo_android_11', 'valor': '1', 'sdk_min': 30},
                     {'ns': 'secure', 'clave': 'nuevo_ajuste', 'valor': 0},
                     {'ns': 'secure', 'clave': 'screensaver_components', 'valor': 'com.android.dreams.basic/.Colors',
                      'si_se_quita': ['com.google.android.backdrop']}]}
TV = {'nombre': 'tv', 'que': 'Netflix y lo instalado a mano', 'columna': 'tv', 'apps_instaladas': 'dejar',
      'solo_en': ['FALSO123'], 'se_quedan': ['com.netflix.ninja'], 'se_quitan': [],
      'ajustes': [{'ns': 'secure', 'clave': 'screensaver_components', 'valor': 'com.android.dreams.basic/.Colors',
                   'si_se_quita': ['com.google.android.backdrop']}]}
CAIDA = '01-01 10:00:0%d.000  900  900 E AndroidRuntime: Process: %s, PID: 900\n'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='limpia_')
        self.estado = os.path.join(self.tmp, 'aparato.json')
        self.log = os.path.join(self.tmp, 'adb.log')
        self.pon(aparato())
        self.escribe('lista.json', LISTA)
        self.escribe('mibox.json', MIBOX)
        self.escribe('tv.json', TV)

        def adb(*args, tiempo=90, serie=True, junto=True):
            orden = (['-s', limpia_tv.SERIE] if serie and limpia_tv.SERIE else []) + list(args)
            rc, out, err = adb_falso.corre(orden, self.estado, self.log)
            return rc, (out + (err if junto else '')).replace('\r', '')

        self.parches = [mock.patch.object(limpia_tv, 'adb', adb),
                        mock.patch.object(limpia_tv, 'COPIAS', os.path.join(self.tmp, 'copias')),
                        mock.patch.object(limpia_tv, 'LISTA', os.path.join(self.tmp, 'lista.json')),
                        mock.patch.object(limpia_tv, 'PERFILES', self.tmp),
                        mock.patch.object(limpia_tv, 'SERIE', None),
                        mock.patch.object(limpia_tv.time, 'sleep', lambda s: None),
                        mock.patch.object(sys, 'stdin', io.StringIO(''))]
        for p in self.parches:
            p.start()

    def tearDown(self):
        for p in self.parches:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def adb_ejecutable(self):
        """El adb de mentira como programa: una copia ejecutable, porque al bajar el ZIP de GitHub se pierde ese permiso."""
        ruta = os.path.join(self.tmp, 'adb')
        shutil.copy(os.path.join(AQUI, 'adb_falso.py'), ruta)
        os.chmod(ruta, 0o755)
        return ruta

    def escribe(self, nombre, datos):
        with open(os.path.join(self.tmp, nombre), 'w', encoding='utf-8') as f:
            json.dump(datos, f)

    def pon(self, e):
        with open(self.estado, 'w', encoding='utf-8') as f:
            json.dump(e, f)

    def lee(self):
        with open(self.estado, encoding='utf-8') as f:
            return json.load(f)

    def cambia(self, **claves):
        e = self.lee()
        e.update(claves)
        self.pon(e)

    def paquete(self, pkg, **claves):
        e = self.lee()
        e['paquetes'][pkg].update(claves)
        self.pon(e)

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

    def plan(self, perfil, *mas):
        rc, out = self.corre('plan', '--perfil', perfil, '--json', *mas)
        self.assertEqual(rc, 0, out)
        return dict((e['pkg'], e) for e in json.loads(out)['plan'])

    def copias(self):
        d = limpia_tv.COPIAS
        return sorted(os.path.join(d, n) for n in os.listdir(d)) if os.path.isdir(d) else []

    def hecho(self, n=0):
        with open(os.path.join(self.copias()[n], 'hecho.json'), encoding='utf-8') as f:
            return json.load(f)

    def resultados(self, n=0):
        return dict((p['pkg'], p['resultado']) for p in self.hecho(n)['paquetes'])

    def foto(self):
        """Lo que importa del aparato para saber si ha vuelto a estar como estaba."""
        e = self.lee()
        return dict((p, (d['presente'], d['activo'])) for p, d in e['paquetes'].items()), e['ajustes']


class Plan(Base):
    def test_mibox_deja_solo_lo_suyo(self):
        p = self.plan('mibox')
        self.assertEqual(p['ar.tvplayer.tv']['accion'], 'dejar')
        self.assertEqual(p['org.videolan.vlc']['accion'], 'dejar')
        for pkg in ('org.xbmc.kodi', 'com.mitv.tvhome.mitvplus', 'com.netflix.ninja', 'com.google.android.youtube.tv',
                    ANALITICA, 'com.amazon.amazonvideo.livingroom'):
            self.assertEqual(p[pkg]['accion'], 'quitar', pkg)

    def test_lo_desconocido_se_deja(self):
        p = self.plan('mibox')
        self.assertEqual(p['com.vendor.desconocido']['accion'], 'dejar')
        self.assertTrue(p['com.vendor.desconocido']['desconocido'])
        self.assertTrue(p['com.vendor.desconocido']['icono'])

    def test_lo_protegido_no_se_quita_ni_por_la_lista_ni_por_el_perfil(self):
        p = self.plan('mibox', '--con-riesgo')
        self.assertEqual(p[LANZADOR]['accion'], 'proteger')                          # en uso; la lista lo quitaba
        self.assertEqual(p['com.android.location.fused']['accion'], 'proteger')      # la lista lo quitaba
        self.assertEqual(p['com.google.android.gms']['accion'], 'proteger')          # la lista lo quitaba
        self.assertEqual(p['com.android.systemui']['accion'], 'proteger')            # el perfil lo quitaba
        self.assertEqual(p['com.vendor.cuidado']['accion'], 'proteger')              # la lista lo protege; el perfil lo quitaba
        self.assertEqual(p['com.google.android.inputmethod.latin']['accion'], 'proteger')
        self.assertEqual(p['com.google.android.webview']['accion'], 'proteger')

    def test_las_entradas_de_la_tele_no_se_quitan(self):
        self.cambia(entradas=['com.vendor.arriesgado/.Hdmi1InputService/HW5'])
        self.assertEqual(self.plan('mibox', '--con-riesgo')['com.vendor.arriesgado']['accion'], 'proteger')

    def test_riesgo_alto_solo_si_se_pide(self):
        self.assertEqual(self.plan('mibox')['com.vendor.arriesgado']['accion'], 'dejar')
        self.assertTrue(self.plan('mibox')['com.vendor.arriesgado']['dudoso'])
        self.assertEqual(self.plan('mibox', '--con-riesgo')['com.vendor.arriesgado']['accion'], 'quitar')
        for palabra in ('Alto', 'ALTO ', 'Unsafe', 'critico', 3):                     # todo lo que no se entiende es alto
            lista = json.loads(json.dumps(LISTA))
            lista['paquetes'][ANALITICA]['riesgo'] = palabra
            self.escribe('lista.json', lista)
            self.assertEqual(self.plan('mibox')[ANALITICA]['accion'], 'dejar', palabra)

    def test_lo_ya_quitado_no_sale(self):
        self.assertNotIn('com.vendor.yaquitado', self.plan('mibox'))

    def test_tv_deja_netflix_y_lo_instalado(self):
        p = self.plan('tv')
        for pkg in ('com.netflix.ninja', 'org.xbmc.kodi', 'ar.tvplayer.tv', 'com.google.android.backdrop'):
            self.assertEqual(p[pkg]['accion'], 'dejar', pkg)
        self.assertEqual(p['com.google.android.youtube.tv']['accion'], 'quitar')
        self.assertEqual(p[ANALITICA]['accion'], 'quitar')
        self.assertEqual(p['com.mitv.tvhome.mitvplus']['accion'], 'quitar')          # de fabrica aunque llegara por la tienda

    def test_plan_no_escribe_en_el_aparato(self):
        antes = self.lee()
        self.assertEqual(self.corre('plan', '--perfil', 'mibox')[0], 0)
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--simula')
        self.assertEqual(rc, 0, out)
        self.assertIn('screensaver_components', out)                                  # los ajustes se ensenan
        self.assertEqual(antes, self.lee())
        malas = [o for o in self.ordenes() if any(x in o for x in ('uninstall', 'disable', 'settings put', 'settings delete', 'install', 'reboot', 'pm enable'))]
        self.assertEqual(malas, [])
        self.assertEqual(self.copias(), [])

    def test_perfil_mal_escrito_no_vale(self):
        malos = [dict(MIBOX, se_quedan='org.videolan.vlc'),                           # un texto no es una lista
                 dict(MIBOX, se_quitan=['com.miui.*']),                               # sin comodines
                 dict(MIBOX, solo_en=[]),                                             # quita lo instalado: tiene que decir donde
                 dict(MIBOX, ordenes=[{'hacer': 'reboot'}]),
                 dict(MIBOX, ajustes=[{'ns': 'global', 'clave': 'a; reboot', 'valor': '1'}]),
                 dict(MIBOX, ajustes=[{'ns': 'global', 'clave': 'x', 'valor': '1\nreboot'}]),
                 dict(MIBOX, ajustes=[{'ns': 'global', 'clave': 'x', 'valor': None}]),
                 dict(MIBOX, ajustes=[{'ns': 'global', 'clave': 'adb_enabled', 'valor': '0'}]),
                 dict(MIBOX, nombre='mi box/salon')]
        antes = self.lee()
        for malo in malos:
            self.escribe('mibox.json', malo)
            rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
            self.assertEqual(rc, 1, malo)
            self.assertEqual(antes, self.lee())
        self.assertEqual(self.copias(), [])

    def test_el_perfil_de_la_mibox_no_corre_en_otro_aparato(self):
        e = self.lee()
        e['props'].update({'ro.product.model': 'MiTV-AXSO0', 'ro.product.device': 'ibiza'})
        self.pon(e)
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('solo para', out)
        self.assertIn('org.xbmc.kodi', self.lee()['paquetes'])

    def test_una_lista_rara_no_se_usa_a_medias(self):
        for mala in (LISTA['paquetes'],                                               # sin el sobre «paquetes»
                     {'paquetes': {ANALITICA: {'mibox': 'si', 'tv': 'quitar'}}},      # accion que no existe
                     {'paquetes': {ANALITICA: {'otra': 'quitar'}}},                   # sin la columna del perfil
                     {'paquetes': {ANALITICA: 'quitar'}},
                     []):
            self.escribe('lista.json', mala)
            rc, out = self.corre('plan', '--perfil', 'mibox')
            self.assertEqual(rc, 1, mala)
            self.assertIn('ERROR', out)

    def test_una_lista_de_paquetes_cortada_no_se_usa(self):
        for como in ('pierde', 'mudo', 'error'):
            self.cambia(fallos=[{'si': 'pm list packages --user 0 -s -u', 'como': como}])
            rc, out = self.corre('plan', '--perfil', 'mibox')
            self.assertEqual(rc, 1, como)
            self.assertIn('no ha llegado entera', out)

    def test_sin_poder_leer_el_teclado_no_decide(self):
        self.cambia(fallos=[{'si': 'default_input_method', 'como': 'mudo'}])
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('teclado', out)
        self.assertTrue(self.lee()['paquetes']['com.netflix.ninja']['activo'])

    def test_si_falta_una_app_de_las_que_se_quedan_no_quita_lo_instalado(self):
        self.escribe('mibox.json', dict(MIBOX, se_quedan=['ar.tvplayer.tv', 'org.videolan.VLC']))
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('No aplico', out)
        self.assertIn('org.videolan.vlc', self.lee()['paquetes'])
        self.assertEqual(self.corre('plan', '--perfil', 'mibox')[0], 1)

    def test_sin_lanzador_de_verdad_no_aplica_ni_da_por_buena_la_comprobacion(self):
        self.paquete(LANZADOR, activo=False)                                         # queda la pantalla vacia de los ajustes
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('lanzador', out)
        self.assertTrue(self.lee()['paquetes'][ANALITICA]['activo'])
        rc, out = self.corre('comprueba')
        self.assertEqual(rc, 1)
        self.assertIn('MAL   lanzador', out)

    def test_el_selector_de_android_no_es_un_lanzador(self):
        e = self.lee()
        e['paquetes']['com.otro.lanzador'] = pk('/data/app/otro/base.apk', sistema=False, home=5)
        e['selector'] = True
        self.pon(e)
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('lanzador', out)

    def test_si_las_listas_del_aparato_no_cuadran_no_sigue(self):
        # una app de fabrica actualizada vive en /data: si faltara en la lista de sistema pareceria instalada a mano
        self.cambia(oculta={'-s': ['com.google.android.youtube.tv']})
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('no cuadran', out)
        self.assertTrue(self.lee()['paquetes']['com.google.android.youtube.tv']['activo'])
        self.assertIn('org.xbmc.kodi', self.lee()['paquetes'])

    def test_leer_del_aparato_distingue_fallo_de_vacio(self):
        self.assertEqual(limpia_tv.lee('echo hola'), (0, 'hola'))
        self.assertEqual(limpia_tv.lee('pm path no.existe')[0], 1)             # el codigo de la orden, no el del eco
        self.assertEqual(limpia_tv.estado_de(ANALITICA), 'presente')
        self.assertEqual(limpia_tv.estado_de('com.amazon.amazonvideo.livingroom'), 'desactivado')
        self.assertEqual(limpia_tv.estado_de('com.vendor.yaquitado'), 'ausente')
        self.assertEqual(limpia_tv.estado_de('no.existe'), 'fuera')
        self.assertEqual(limpia_tv.estado_de('com.miui.tv'), 'fuera')          # un trozo de nombre no vale
        for como in ('caido', 'mudo', 'error', 'pierde'):
            self.cambia(fallos=[{'si': 'pm list packages', 'como': como}])
            self.assertIsNone(limpia_tv.estado_de(ANALITICA), como)
            self.cambia(fallos=[{'si': 'resolve-activity', 'como': como}])
            self.assertIsNone(limpia_tv.lanzador(), como)
            self.cambia(fallos=[{'si': 'webviewupdate', 'como': como}])
            self.assertIsNone(limpia_tv.webview(), como)

    def test_con_si_hay_que_decir_en_que_aparato(self):
        self.escribe('tv.json', dict(TV, solo_en=[]))
        antes = self.lee()
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('--aparato', out)
        self.assertEqual(antes, self.lee())
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si', '--aparato', 'FALSO123')[0], 0)

    def test_el_aparato_se_puede_decir_despues_de_la_orden(self):
        self.assertEqual(self.corre('plan', '--perfil', 'tv', '--aparato', 'FALSO123')[0], 0)
        self.assertEqual(self.corre('--aparato', 'FALSO123', 'plan', '--perfil', 'tv')[0], 0)
        self.assertEqual(self.corre('plan', '--perfil', 'tv', '--aparato', 'OTRO')[0], 1)


class Aplica(Base):
    def test_aplica_y_deshace(self):
        antes = self.foto()
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 0, out)
        e = self.lee()['paquetes']
        self.assertNotIn('org.xbmc.kodi', e)                                  # lo instalado a mano, desinstalado del todo
        d = e['com.mitv.tvhome.mitvplus']                                     # de fabrica por la tienda: desactivada
        self.assertTrue(d['presente'] and not d['activo'])
        self.assertEqual(self.resultados()['com.mitv.tvhome.mitvplus'], 'desactivada')
        self.assertFalse([o for o in self.ordenes() if 'pm uninstall com.mitv.tvhome.mitvplus' in o])
        self.assertIn('ar.tvplayer.tv', e)
        self.assertIn('org.videolan.vlc', e)
        for pkg in ('com.netflix.ninja', 'com.google.android.youtube.tv', 'com.google.android.tvrecommendations', ANALITICA,
                    'com.google.android.backdrop', 'com.amazon.amazonvideo.livingroom', 'com.xiaomi.mitv.updateservice',
                    'com.vendor.terco'):
            self.assertTrue(e[pkg]['presente'], pkg)                          # lo de sistema se desactiva, no se borra
            self.assertFalse(e[pkg]['activo'], pkg)
        self.assertTrue(e['com.google.android.youtube.tv']['ruta'].startswith('/data/'))    # no se le quitan las actualizaciones
        self.assertNotIn('com.amazon.amazonvideo.livingroom', self.resultados())   # ya estaba desactivada: ni se toca
        self.assertFalse([o for o in self.ordenes() if 'pm uninstall --user' in o or 'pm clear' in o])
        for pkg in (LANZADOR, 'com.android.systemui', 'com.android.location.fused', 'com.google.android.gms', 'com.vendor.desconocido',
                    'com.vendor.arriesgado', 'com.vendor.cuidado'):
            self.assertTrue(e[pkg]['presente'] and e[pkg]['activo'], pkg)
        aj = self.lee()['ajustes']
        self.assertEqual(aj['global']['window_animation_scale'], '0.5')
        self.assertNotIn('solo_android_11', aj['global'])
        self.assertEqual(aj['secure']['nuevo_ajuste'], '0')
        self.assertEqual(aj['secure']['screensaver_components'], 'com.android.dreams.basic/.Colors')
        copia = self.copias()[0]
        self.assertTrue(os.path.isfile(os.path.join(copia, 'apks', 'org.xbmc.kodi', 'base.apk')))
        self.assertEqual(self.resultados()['com.vendor.terco'], 'desactivada')
        self.assertEqual(self.resultados()['org.xbmc.kodi'], 'quitada')
        self.assertEqual(self.hecho()['paquetes'][0]['pkg'], 'com.xiaomi.mitv.updateservice')   # el actualizador, lo primero
        orden = self.ordenes()
        self.assertLess(next(n for n, o in enumerate(orden) if 'settings put secure screensaver_components' in o),
                        next(n for n, o in enumerate(orden) if 'pm disable-user --user 0 com.google.android.backdrop' in o))

        rc, out = self.corre('deshace')
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.foto(), antes)                                  # todo como estaba, Prime sigue desactivada
        self.assertFalse(self.lee()['paquetes']['com.amazon.amazonvideo.livingroom']['activo'])
        self.assertTrue(os.path.isfile(os.path.join(copia, 'deshecho.json')))
        rc, out = self.corre('deshace')                                       # ya no queda nada por deshacer
        self.assertEqual(rc, 1)
        self.assertIn('No hay ninguna limpieza', out)

    def test_una_respuesta_perdida_no_engana_y_se_puede_deshacer(self):
        antes = self.foto()
        self.cambia(fallos=[{'si': 'pm disable-user --user 0 ' + ANALITICA, 'como': 'pierde'}])
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(self.resultados()[ANALITICA], 'desactivada')         # se mira el aparato, no la respuesta
        self.assertFalse(self.lee()['paquetes'][ANALITICA]['activo'])
        self.assertEqual(self.corre('deshace')[0], 0)
        self.assertEqual(self.foto(), antes)

    def test_si_el_aparato_deja_de_contestar_para_y_deshace_lo_repone_todo(self):
        antes = self.foto()
        self.cambia(al_quitar={ANALITICA: {'fallos': [{'si': 'echo vivo', 'como': 'mudo', 'veces': -1}]}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('ha dejado de contestar', out)
        self.assertIn('parado', self.hecho())
        self.assertFalse(self.lee()['paquetes'][ANALITICA]['activo'])
        self.cambia(fallos=[])
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.foto(), antes)

    def test_un_paso_a_medias_tambien_se_deshace(self):
        # el programa muere justo tras mandar la orden: en hecho.json el paso se queda en «empezada»
        antes = self.foto()
        de_verdad = limpia_tv.estado_de

        def se_muere(pkg):
            if pkg == ANALITICA:
                raise KeyboardInterrupt()
            return de_verdad(pkg)

        with mock.patch.object(limpia_tv, 'estado_de', se_muere):
            with self.assertRaises(KeyboardInterrupt):
                self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(self.resultados()[ANALITICA], 'empezada')
        self.assertFalse(self.lee()['paquetes'][ANALITICA]['activo'])
        self.assertEqual(self.corre('deshace')[0], 0)
        self.assertEqual(self.foto(), antes)

    def test_si_al_quitar_algo_cambia_el_lanzador_lo_repone_y_para(self):
        self.cambia(al_quitar={ANALITICA: {'apaga': LANZADOR}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1, out)
        self.assertIn('lo he repuesto', out)
        e = self.lee()['paquetes']
        self.assertTrue(e[ANALITICA]['presente'] and e[ANALITICA]['activo'])
        self.assertTrue(self.resultados()[ANALITICA].startswith('repuesta'))
        self.assertTrue(e['com.vendor.terco']['activo'])                      # y no sigue con los demas

    def test_si_no_puede_reponerlo_no_dice_que_lo_ha_repuesto(self):
        self.cambia(al_quitar={ANALITICA: {'apaga': LANZADOR}})
        self.paquete(ANALITICA, no_se_activa=True)
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('NO HE PODIDO REPONERLO', out)
        self.assertEqual(self.resultados()[ANALITICA], 'desactivada')         # sigue apuntado como quitado: deshace lo reintenta
        self.paquete(ANALITICA, no_se_activa=False)
        self.paquete(LANZADOR, activo=True)
        self.assertEqual(self.corre('deshace')[0], 0)
        self.assertTrue(self.lee()['paquetes'][ANALITICA]['activo'])

    def test_si_android_se_reinicia_por_dentro_repone_y_para(self):
        self.cambia(al_quitar={ANALITICA: {'pid': '9999'}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('se ha reiniciado por dentro', out)
        self.assertTrue(self.lee()['paquetes'][ANALITICA]['activo'])

    def test_si_se_cae_algo_vital_repone_y_para_y_si_es_otra_cosa_sigue(self):
        self.cambia(al_quitar={ANALITICA: {'logcat': CAIDA % (1, 'com.una.cualquiera')}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.corre('deshace')[0], 0)
        self.cambia(al_quitar={ANALITICA: {'logcat': CAIDA % (2, LANZADOR)}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('se ha caido ' + LANZADOR, out)
        self.assertTrue(self.lee()['paquetes'][ANALITICA]['activo'])
        self.cambia(al_quitar={ANALITICA: {'logcat': '01-01 10:00:03.000  1  1 E AndroidRuntime: *** FATAL EXCEPTION IN SYSTEM PROCESS: main\n'}})
        self.assertEqual(self.corre('deshace')[0], 0)
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('se ha caido system_server', out)

    def test_una_lectura_fallida_del_lanzador_no_es_un_cambio_de_lanzador(self):
        self.cambia(al_quitar={ANALITICA: {'fallos': [{'si': 'resolve-activity', 'como': 'mudo', 'veces': 2}]}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 0, out)                                          # a la tercera contesta: sigue
        self.assertEqual(self.corre('deshace')[0], 0)
        self.cambia(al_quitar={ANALITICA: {'fallos': [{'si': 'resolve-activity', 'como': 'mudo', 'veces': -1}]}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('no consigo leer el lanzador', out)
        self.assertIn('lo he repuesto', out)                                  # por si acaso, lo ultimo vuelve a su sitio
        self.assertTrue(self.lee()['paquetes'][ANALITICA]['activo'])

    def test_si_android_tarda_en_dejarse_leer_espera_y_si_no_vuelve_para(self):
        antes = self.foto()
        self.cambia(al_quitar={ANALITICA: {'fallos': [{'si': 'pm list packages --user 0 -u ' + ANALITICA, 'como': 'caido', 'veces': 2}]}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.resultados()[ANALITICA], 'desactivada')
        self.assertEqual(self.corre('deshace')[0], 0)
        self.cambia(fallos=[], al_quitar={ANALITICA: {'fallos': [{'si': 'pm ', 'como': 'caido', 'veces': -1},
                                                                 {'si': 'cmd ', 'como': 'caido', 'veces': -1}]}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('no deja leer', out)
        self.assertTrue(self.lee()['paquetes']['com.vendor.terco']['activo'])  # no sigue a ciegas con los demas
        self.cambia(fallos=[], al_quitar={})
        self.assertEqual(self.corre('deshace')[0], 0)
        self.assertEqual(self.foto(), antes)

    def test_una_senal_a_medias_acaba_el_paso_lo_apunta_y_para(self):
        antes = self.foto()
        de_antes = signal.getsignal(signal.SIGTERM)
        de_verdad = limpia_tv.quita_sistema

        def quita(paso):
            de_verdad(paso)
            if paso['pkg'] == ANALITICA:
                os.kill(os.getpid(), signal.SIGTERM)

        with mock.patch.object(limpia_tv, 'quita_sistema', quita):
            rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1, out)
        self.assertIn('Interrumpido tras ' + ANALITICA, out)
        self.assertEqual(self.resultados()[ANALITICA], 'desactivada')
        self.assertTrue(self.lee()['paquetes']['com.vendor.terco']['activo'])
        self.assertEqual(signal.getsignal(signal.SIGTERM), de_antes)
        self.assertEqual(self.corre('deshace')[0], 0)
        self.assertEqual(self.foto(), antes)

    def test_antes_de_desinstalar_vuelve_a_preguntar_si_es_instalada_a_mano(self):
        self.cambia(fallos=[{'si': 'pm list packages --user 0 -3 org.xbmc.kodi', 'como': 'mudo'}])
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 3, out)
        self.assertIn('org.xbmc.kodi', self.lee()['paquetes'])
        self.assertTrue(self.resultados()['org.xbmc.kodi'].startswith('no tocada'))

    def test_un_ajuste_que_no_se_pudo_leer_no_se_toca_y_deshacer_no_lo_echa_en_falta(self):
        antes = self.foto()
        self.cambia(fallos=[{'si': 'settings get secure screensaver_components', 'como': 'mudo', 'veces': 2}])     # al planear y al aplicar
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 3, out)
        self.assertEqual(self.lee()['ajustes']['secure']['screensaver_components'], 'com.google.android.backdrop/.Backdrop')
        self.assertTrue(self.lee()['paquetes']['com.google.android.backdrop']['activo'])
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.foto(), antes)

    def test_mismo_numero_de_serie_y_otro_modelo_no_es_el_mismo_aparato(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        e = self.lee()
        e['props']['ro.product.model'] = 'OTRA TELE'
        self.pon(e)
        self.assertEqual(self.corre('deshace')[0], 1)
        rc, out = self.corre('deshace', self.copias()[0])
        self.assertEqual(rc, 1)
        self.assertIn('otro aparato', out)
        self.assertFalse(self.lee()['paquetes'][ANALITICA]['activo'])

    def test_lo_que_se_va_haciendo_queda_apuntado_en_la_copia(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        with open(os.path.join(self.copias()[0], 'registro.txt'), encoding='utf-8') as f:
            texto = f.read()
        self.assertIn('[1/', texto)
        self.assertIn('Hecho:', texto)
        self.assertIsNone(limpia_tv.REGISTRO)

    def test_un_paquete_que_no_se_deja_desactivar_se_dice_y_se_sigue(self):
        self.paquete(ANALITICA, no_se_desactiva=True)
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 3, out)
        self.assertTrue(self.resultados()[ANALITICA].startswith('fallo'))
        self.assertTrue(self.lee()['paquetes'][ANALITICA]['activo'])
        self.assertFalse(self.lee()['paquetes']['com.vendor.terco']['activo'])

    def test_deshace_tambien_repone_lo_que_otro_quito_para_el_usuario(self):
        antes = self.foto()
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.paquete(ANALITICA, presente=False, activo=True)                  # como tras un «pm uninstall --user 0» a mano
        self.assertEqual(self.corre('deshace')[0], 0)
        self.assertEqual(self.foto(), antes)

    def test_si_las_listas_de_activos_no_cuadran_no_sigue(self):
        self.cambia(oculta={'-e': [ANALITICA]})                               # ni activo ni desactivado
        rc, out = self.corre('plan', '--perfil', 'tv')
        self.assertEqual(rc, 1)
        self.assertIn('no cuadran', out)

    def test_dos_limpiezas_y_un_solo_deshace_vuelve_al_principio(self):
        antes = self.foto()
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si')[0], 0)
        self.assertEqual(len(self.copias()), 2)
        self.assertNotIn('org.xbmc.kodi', self.lee()['paquetes'])
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.foto(), antes)
        self.assertEqual(self.corre('deshace')[0], 1)

    def test_si_deshacer_no_puede_con_todo_lo_dice_y_se_puede_repetir(self):
        antes = self.foto()
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.paquete(ANALITICA, no_se_activa=True)
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 1)
        self.assertIn('Sin acabar', out)
        self.assertIn(ANALITICA, out)
        self.paquete(ANALITICA, no_se_activa=False)
        self.assertEqual(self.corre('deshace')[0], 0)
        self.assertEqual(self.foto(), antes)

    def test_la_copia_de_otro_aparato_no_se_deshace_aqui(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        copia = self.copias()[0]
        e = self.lee()
        e['props']['ro.serialno'] = 'OTRO999'
        self.pon(e)
        rc, out = self.corre('deshace', copia)
        self.assertEqual(rc, 1)
        self.assertIn('otro aparato', out)
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 1)
        self.assertIn('No hay ninguna limpieza de este aparato', out)
        self.assertFalse(self.lee()['paquetes'][ANALITICA]['activo'])

    def test_sin_saber_que_aparato_es_no_deshace(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.cambia(fallos=[{'si': 'getprop', 'como': 'mudo', 'veces': -1}])
        self.assertEqual(self.corre('deshace')[0], 1)
        self.assertFalse(self.lee()['paquetes'][ANALITICA]['activo'])

    def test_si_el_ajuste_de_antes_falla_su_paquete_no_se_quita(self):
        self.cambia(ajustes_que_fallan=['screensaver_components'])
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 3, out)                                           # aplicado, con cosas sin hacer
        self.assertTrue(self.lee()['paquetes']['com.google.android.backdrop']['activo'])
        self.assertTrue(self.resultados()['com.google.android.backdrop'].startswith('no tocada'))
        self.assertFalse(self.lee()['paquetes']['com.netflix.ninja']['activo'])       # lo demas, si

    def test_un_ajuste_atado_a_un_paquete_no_se_pone_si_el_paquete_se_queda(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)       # en «tv» el salvapantallas se queda
        self.assertEqual(self.lee()['ajustes']['secure']['screensaver_components'], 'com.google.android.backdrop/.Backdrop')
        self.pon(aparato())
        e = self.lee()
        del e['ajustes']['secure']['screensaver_components']                         # ni aunque no haya ninguno escrito
        self.pon(e)
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.assertNotIn('screensaver_components', self.lee()['ajustes']['secure'])

    def test_al_deshacer_un_ajuste_con_espacios_vuelve_tal_cual(self):
        self.escribe('tv.json', dict(TV, ajustes=[{'ns': 'global', 'clave': 'device_name', 'valor': 'Tele'}]))
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.assertEqual(self.lee()['ajustes']['global']['device_name'], 'Tele')
        self.assertEqual(self.corre('deshace')[0], 0)
        self.assertEqual(self.lee()['ajustes']['global']['device_name'], 'Mi Box de prueba')

    def test_nombres_raros_no_llegan_al_aparato(self):
        e = self.lee()
        e['paquetes']['mal;reboot'] = pk('/data/app/mal/base.apk', sistema=False)
        self.pon(e)
        self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertFalse([o for o in self.ordenes() if 'rm -rf' in o or 'reboot' in o])

    def test_sin_si_y_sin_terminal_no_aplica(self):
        antes = self.lee()
        rc, out = self.corre('aplica', '--perfil', 'mibox')
        self.assertEqual(rc, 1)
        self.assertEqual(antes, self.lee())

    def test_pregunta_y_solo_aplica_con_una_s(self):
        class Terminal(io.StringIO):
            def isatty(self):
                return True
        for respuesta, quitado in (('n\n', False), ('\n', False), ('s\n', True)):
            self.pon(aparato())
            with mock.patch.object(sys, 'stdin', Terminal(respuesta)):
                self.corre('aplica', '--perfil', 'tv')
            self.assertEqual(not self.lee()['paquetes'][ANALITICA]['activo'], quitado, respuesta)

    def test_tv_no_toca_lo_instalado(self):
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 0, out)
        e = self.lee()['paquetes']
        for pkg in ('org.xbmc.kodi', 'ar.tvplayer.tv', 'org.videolan.vlc', 'com.netflix.ninja'):
            self.assertTrue(e[pkg]['presente'] and e[pkg]['activo'], pkg)
        self.assertFalse(e['com.google.android.youtube.tv']['activo'])

    def test_una_app_sin_apk_guardado_no_se_desinstala(self):
        self.cambia(pull_falla=True)
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 3)
        self.assertIn('org.xbmc.kodi', self.lee()['paquetes'])
        self.assertTrue(self.resultados()['org.xbmc.kodi'].startswith('no tocada'))

    def test_sin_nada_que_hacer_no_deja_copia(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 0, out)
        self.assertIn('Nada que quitar', out)
        self.assertEqual(len(self.copias()), 1)


class Comprueba(Base):
    def test_estado_y_comprueba(self):
        rc, out = self.corre('estado')
        self.assertEqual(rc, 0, out)
        self.assertIn('MIBOX4', out)
        self.assertIn('org.xbmc.kodi', out)
        rc, out = self.corre('comprueba', '--perfil', 'mibox')
        self.assertEqual(rc, 0, out)

    def test_comprueba_avisa_si_falta_una_app_del_perfil(self):
        e = self.lee()
        del e['paquetes']['org.videolan.vlc']
        self.pon(e)
        rc, out = self.corre('comprueba', '--perfil', 'mibox')
        self.assertEqual(rc, 1)
        self.assertIn('org.videolan.vlc', out)
        for claves in ({'presente': False}, {'activo': False}):                 # tambien si es de sistema, como Netflix
            self.pon(aparato())
            self.paquete('com.netflix.ninja', **claves)
            rc, out = self.corre('comprueba', '--perfil', 'tv')
            self.assertEqual(rc, 1, claves)
            self.assertIn('MAL   app: com.netflix.ninja', out)

    def test_comprueba_ve_el_modo_de_rescate_de_android(self):
        for clave, valor in (('sys.rescue_level', '2'), ('sys.attempting_factory_reset', 'true'),
                             ('sys.max_rescue_level_attempted', '1')):
            e = aparato()
            e['props'][clave] = valor
            self.pon(e)
            rc, out = self.corre('comprueba')
            self.assertEqual(rc, 1, clave)
            self.assertIn('MAL   sin modo de rescate', out)

    def test_comprueba_avisa_si_una_app_del_perfil_no_se_puede_abrir(self):
        self.paquete('org.videolan.vlc', icono=False)
        rc, out = self.corre('comprueba', '--perfil', 'mibox')
        self.assertEqual(rc, 1)
        self.assertIn('org.videolan.vlc no tiene icono', out)

    def test_no_reinicia_si_el_lanzador_de_la_copia_ya_no_esta(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.paquete(LANZADOR, presente=False)
        rc, out = self.corre('comprueba', '--reinicia')
        self.assertEqual(rc, 1)
        self.assertIn('No reinicio', out)
        self.assertIn(LANZADOR, out)
        self.assertNotIn('reboot', ' '.join(self.ordenes()))

    def test_comprueba_ve_un_proceso_vivo_de_algo_quitado(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.assertEqual(self.corre('comprueba', '--perfil', 'tv')[0], 0)
        self.cambia(procesos_de_mas=[ANALITICA + ':remoto'])
        rc, out = self.corre('comprueba', '--perfil', 'tv')
        self.assertEqual(rc, 1)
        self.assertIn('SIGUEN ' + ANALITICA, out)

    def test_reinicia_y_todo_sigue_en_su_sitio(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        rc, out = self.corre('comprueba', '--perfil', 'tv', '--reinicia')
        self.assertEqual(rc, 0, out)
        self.assertIn('reboot', ' '.join(self.ordenes()))
        self.assertIn('lo quitado sigue quitado', out)

    def test_tras_reiniciar_ve_lo_que_ha_vuelto_solo(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.cambia(vuelven=[ANALITICA])
        rc, out = self.corre('comprueba', '--perfil', 'tv', '--reinicia')
        self.assertEqual(rc, 1)
        self.assertIn('HAN VUELTO ' + ANALITICA, out)

    def test_tras_reiniciar_las_caidas_de_lo_vital_cuentan(self):
        self.cambia(logcat_tras_reinicio=(CAIDA % (1, LANZADOR)) + (CAIDA % (2, LANZADOR)))
        rc, out = self.corre('comprueba', '--reinicia')
        self.assertEqual(rc, 1)
        self.assertIn('MAL   caidas', out)
        self.cambia(logcat=(CAIDA % (1, LANZADOR)) + (CAIDA % (2, LANZADOR)))    # sin reiniciar pueden ser de antes: solo un dato
        self.assertEqual(self.corre('comprueba')[0], 0)

    def test_no_reinicia_si_falta_algo_imprescindible(self):
        self.paquete('com.android.location.fused', presente=False)
        rc, out = self.corre('comprueba', '--reinicia')
        self.assertEqual(rc, 1)
        self.assertIn('No reinicio', out)
        self.assertNotIn('reboot', ' '.join(self.ordenes()))
        rc, out = self.corre('comprueba')
        self.assertEqual(rc, 1)
        self.assertIn('FALTAN com.android.location.fused', out)

    def test_si_no_se_reinicia_lo_dice(self):
        self.cambia(no_reinicia=True)
        rc, out = self.corre('comprueba', '--reinicia')
        self.assertEqual(rc, 1)
        self.assertIn('no se ha reiniciado', out)
        self.cambia(no_reinicia=False, tarda=0)                                 # tan rapido que no se le ve caer
        rc, out = self.corre('comprueba', '--reinicia')
        self.assertEqual(rc, 0, out)

    def test_tras_reiniciar_suelta_la_conexion_que_se_queda_colgada(self):
        self.cambia(aparatos=['192.0.2.60:5555 device product:oneday model:MIBOX4 device:oneday'], se_cuelga=True)
        rc, out = self.corre('comprueba', '--reinicia')
        self.assertEqual(rc, 0, out)
        self.assertIn('disconnect 192.0.2.60:5555', '\n'.join(self.ordenes()))

    def test_sin_permiso_lo_dice(self):
        self.cambia(aparatos=['192.0.2.129:5555 unauthorized transport_id:1'])
        rc, out = self.corre('estado')
        self.assertEqual(rc, 1)
        self.assertIn('Permitir', out)

    def test_con_dos_aparatos_hay_que_elegir(self):
        self.cambia(aparatos=['FALSO123 device product:oneday', '192.0.2.60:5555 device product:otro'])
        rc, out = self.corre('plan', '--perfil', 'tv')
        self.assertEqual(rc, 1)
        self.assertIn('--aparato', out)
        self.assertEqual(self.corre('plan', '--perfil', 'tv', '--aparato', 'FALSO123')[0], 0)

    def test_por_el_programa_adb_de_verdad(self):
        # una vez con el camino real (un programa aparte), no con el atajo de las pruebas
        entorno = {'ADB_FALSO_ESTADO': self.estado, 'ADB_FALSO_LOG': self.log}
        with mock.patch.object(limpia_tv, 'adb', ADB_DE_VERDAD), \
                mock.patch.object(limpia_tv, 'ADB', self.adb_ejecutable()), \
                mock.patch.dict(os.environ, entorno):
            rc, out = self.corre('plan', '--perfil', 'tv')
        self.assertEqual(rc, 0, out)
        self.assertIn('SE QUITA', out)

    def test_si_quien_lee_se_va_no_se_cae(self):
        class Roto(io.StringIO):
            def write(self, s):
                raise BrokenPipeError()
        with mock.patch.object(sys, 'stdout', Roto()):
            limpia_tv.di('hola')
            limpia_tv.di('y sigue')


if __name__ == '__main__':
    unittest.main(verbosity=1)
