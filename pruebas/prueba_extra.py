#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pruebas que faltan (revision): cada una mata uno o mas mutantes que la bateria original deja vivos.
Usan el adb falso ampliado de esta copia. No tocan ningun aparato.

  python3 pruebas/prueba_extra.py
"""
import io
import json
import os
import sys
import unittest
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)
import limpia_tv  # noqa: E402
from prueba_limpia import Base, pk, aparato, LISTA, MIBOX, TV, CAIDA, LANZADOR, ANALITICA  # noqa: E402

ACTUALIZADOR = 'com.xiaomi.mitv.updateservice'
ESCRITURAS = ('pm uninstall', 'pm disable', 'pm enable', 'settings put', 'settings delete', 'install-existing',
              ' install ', 'install-multiple', 'reboot', 'pm clear')


class Extra(Base):
    def escrituras(self):
        return [o for o in self.ordenes() if any(x in o for x in ESCRITURAS)]

    def lista(self, **fichas):
        lista = json.loads(json.dumps(LISTA))
        for pkg, f in fichas.items():
            lista['paquetes'].setdefault(pkg, {}).update(f)
        self.escribe('lista.json', lista)

    # ------------------------------------------------------------ plan
    def test_x01_tv_no_desinstala_lo_instalado_a_mano_aunque_la_lista_lo_quite_de_fabrica(self):     # B07
        e = self.lee()
        e['paquetes']['com.amazon.amazonvideo.livingroom'] = pk('/data/app/prime-1/base.apk', sistema=False, icono=True,
                                                               instalador='com.android.vending')
        self.pon(e)
        self.assertEqual(self.plan('tv')['com.amazon.amazonvideo.livingroom']['accion'], 'dejar')
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 0, out)
        d = self.lee()['paquetes']['com.amazon.amazonvideo.livingroom']
        self.assertTrue(d['presente'] and d['activo'])

    def test_x02_el_riesgo_puede_ser_distinto_en_cada_perfil(self):                                  # E03
        self.lista(**{ANALITICA: {'riesgo': 'bajo', 'riesgo_tv': 'alto'}})
        self.assertEqual(self.plan('mibox')[ANALITICA]['accion'], 'quitar')
        p = self.plan('tv')[ANALITICA]
        self.assertEqual(p['accion'], 'dejar')
        self.assertTrue(p['dudoso'])
        self.assertEqual(self.plan('tv', '--con-riesgo')[ANALITICA]['accion'], 'quitar')

    def test_x03_el_webview_en_uso_no_se_quita_aunque_no_sea_el_de_google(self):                     # C02
        self.cambia(webview='com.google.android.tvrecommendations')      # un paquete que la lista quita
        p = self.plan('mibox', '--con-riesgo')['com.google.android.tvrecommendations']
        self.assertEqual(p['accion'], 'proteger')
        self.assertIn('WebView', p['motivo'])

    def test_x04_sin_poder_leer_las_entradas_de_la_tele_o_el_webview_no_decide(self):                # C05 C06 C07
        for trozo, nombre in (('dumpsys tv_input', 'entradas_tv'), ('dumpsys webviewupdate', 'webview')):
            self.pon(aparato())
            self.cambia(fallos=[{'si': trozo, 'como': 'mudo', 'veces': -1}])
            rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
            self.assertEqual(rc, 1, trozo)
            self.assertIn('No he podido leer', out)
            self.assertIn(nombre, out)
            self.assertEqual(self.escrituras(), [])

    def test_x05_sin_numero_de_serie_no_aplica(self):                                                # C08
        e = self.lee()
        del e['props']['ro.serialno']
        self.pon(e)
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si', '--aparato', 'FALSO123')
        self.assertEqual(rc, 1)
        self.assertIn('numero de serie', out)
        self.assertEqual(self.escrituras(), [])
        self.assertEqual(self.copias(), [])

    def test_x06_con_otro_usuario_en_pantalla_ni_aplica_ni_deshace(self):                            # C09 K15
        self.cambia(usuario=10)
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('usuario', out)
        self.assertEqual(self.escrituras(), [])
        self.cambia(usuario=0)
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.cambia(usuario=10)
        hechas = len(self.escrituras())
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 1)
        self.assertIn('usuario', out)
        self.assertEqual(len(self.escrituras()), hechas)
        self.assertFalse(self.lee()['paquetes'][ANALITICA]['activo'])

    def test_x07_sin_teclado_legible_o_sin_teclado_puesto_lo_dice_cada_cosa_por_su_nombre(self):     # C11 C12 P02
        self.cambia(fallos=[{'si': 'default_input_method', 'como': 'mudo', 'veces': -1}])
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('No he podido leer', out)
        self.pon(aparato())
        e = self.lee()
        del e['ajustes']['secure']['default_input_method']
        self.pon(e)
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('no hay un teclado por defecto', out)
        self.assertEqual(self.escrituras(), [])

    def test_x08_el_suelo_fijo_protege_aunque_lista_y_perfil_digan_quitar(self):                     # A02..A11
        suelo = ['android', 'com.android.shell', 'com.android.tv.settings', 'com.android.settings', 'com.android.bluetooth',
                 'com.android.inputdevices', 'com.android.providers.settings', 'com.android.providers.media',
                 'com.android.providers.tv', 'com.android.providers.downloads', 'com.google.android.tungsten.setupwraith',
                 'com.droidlogic', 'com.droidlogic.ble', 'com.droidlogic.tvinput', 'com.mediatek.tvinput', 'mitv.service',
                 'com.google.android.networkstack', 'com.android.networkstack.tethering', 'com.android.wifi.resources',
                 'com.google.android.webview', 'com.android.webview', 'com.android.keychain', 'com.android.certinstaller',
                 'com.android.externalstorage', 'com.google.android.packageinstaller', 'com.google.android.ext.services',
                 'com.google.android.gsf', 'com.android.documentsui', 'com.android.captiveportallogin']
        e = self.lee()
        for p in suelo:
            e['paquetes'].setdefault(p, pk('/system/app/%s/%s.apk' % (p, p)))
        e['webview'] = 'com.otro.webview'                    # para que no los salve el «en uso»
        e['paquetes']['com.otro.webview'] = pk('/system/app/W/W.apk')
        self.pon(e)
        self.lista(**dict((p, {'que': p, 'mibox': 'quitar', 'tv': 'quitar', 'riesgo': 'bajo'}) for p in suelo))
        self.escribe('mibox.json', dict(MIBOX, se_quitan=suelo))
        plan = self.plan('mibox', '--con-riesgo')
        self.assertEqual([p for p in suelo if plan[p]['accion'] != 'proteger'], [])

    def test_x09_una_ficha_sin_la_columna_del_perfil_se_deja(self):                                  # B09
        self.lista(**{'com.vendor.terco': {'mibox': 'quitar'}})
        lista = json.loads(json.dumps(LISTA))
        del lista['paquetes']['com.vendor.terco']['tv']
        self.escribe('lista.json', lista)
        self.assertEqual(self.plan('tv')['com.vendor.terco']['accion'], 'dejar')
        self.assertEqual(self.plan('mibox')['com.vendor.terco']['accion'], 'quitar')

    def test_x10_el_perfil_que_quita_lo_instalado_sin_solo_en_no_vale_ni_diciendo_el_aparato(self):  # L03
        self.escribe('mibox.json', dict(MIBOX, solo_en=[]))
        for orden in (('plan', '--perfil', 'mibox'), ('aplica', '--perfil', 'mibox', '--si', '--aparato', 'FALSO123')):
            rc, out = self.corre(*orden)
            self.assertEqual(rc, 1, orden)
            self.assertIn('solo_en', out)
        self.assertEqual(self.escrituras(), [])

    def test_x11_sin_lanzador_claro_no_toca_nada_de_nada(self):                                      # P01
        self.paquete(LANZADOR, activo=False)
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('No aplico', out)
        self.assertEqual(self.escrituras(), [])
        self.assertEqual(self.copias(), [])

    def test_x12_los_ajustes_prohibidos_lo_estan_todos(self):                                        # N03 N10
        for clave in ('adb_enabled', 'adb_wifi_enabled', 'development_settings_enabled', 'bluetooth_on', 'wifi_on',
                      'airplane_mode_on', 'device_provisioned', 'user_setup_complete', 'tv_user_setup_complete',
                      'default_input_method', 'enabled_input_methods'):
            self.escribe('tv.json', dict(TV, ajustes=[{'ns': 'global', 'clave': clave, 'valor': '0'}]))
            rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
            self.assertEqual(rc, 1, clave)
        self.assertEqual(self.escrituras(), [])

    # ------------------------------------------------------------ ultima barrera y APK
    def test_x13_si_el_aparato_dice_que_no_es_instalada_a_mano_no_la_desinstala(self):               # G02 G03
        # entre el plan y el paso, el aparato pasa a darla por app de sistema actualizada (sale en -s, no en -3)
        self.cambia(al_quitar={ACTUALIZADOR: {'cambia': {'org.xbmc.kodi': {'sistema': True}}}})
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 3, out)
        self.assertIn('org.xbmc.kodi', self.lee()['paquetes'])
        self.assertTrue(self.resultados()['org.xbmc.kodi'].startswith('no tocada'))
        self.assertFalse([o for o in self.ordenes() if 'pm uninstall org.xbmc.kodi' in o])

    def test_x14_una_app_en_trozos_no_se_desinstala_si_un_trozo_no_se_guarda(self):                  # G06 G08 G07
        trozos = ['/data/app/org.xbmc.kodi-1/base.apk', '/data/app/org.xbmc.kodi-1/split_config.es.apk']
        for claves in ({'pull_falla_en': ['split_config']}, {'pull_falla_en': ['split_config'], 'pull_deja_trozo': True},
                       {'pull_vacio': True}):
            self.pon(aparato())
            self.paquete('org.xbmc.kodi', apks=trozos)
            self.cambia(**claves)
            rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
            self.assertEqual(rc, 3, claves)
            self.assertIn('org.xbmc.kodi', self.lee()['paquetes'], claves)
            self.assertTrue(self.resultados(-1)['org.xbmc.kodi'].startswith('no tocada'), claves)

    def test_x15_una_app_en_trozos_vuelve_con_todos_sus_trozos(self):                                # K13
        antes = self.foto()
        trozos = ['/data/app/org.xbmc.kodi-1/base.apk', '/data/app/org.xbmc.kodi-1/split_config.es.apk',
                  '/data/app/org.xbmc.kodi-1/split_config.xhdpi.apk']
        self.paquete('org.xbmc.kodi', apks=trozos)
        self.cambia(trozos_de={'org.xbmc.kodi': trozos})
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si')[0], 0)
        self.assertNotIn('org.xbmc.kodi', self.lee()['paquetes'])
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.foto(), antes)
        orden = [o for o in self.ordenes() if 'org.xbmc.kodi' in o and 'install' in o and 'shell' not in o][-1]
        self.assertIn('install-multiple -r', orden)
        for t in trozos:
            self.assertIn('/apks/org.xbmc.kodi/' + os.path.basename(t), orden)

    def test_x16_una_desinstalacion_que_falla_se_dice(self):                                         # G10
        self.cambia(uninstall_falla=['org.xbmc.kodi'])
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 3, out)
        self.assertTrue(self.resultados()['org.xbmc.kodi'].startswith('fallo'), self.resultados()['org.xbmc.kodi'])
        self.assertIn('org.xbmc.kodi', self.lee()['paquetes'])

    def test_x17_si_adb_install_dice_que_si_pero_no_instala_deshace_no_se_lo_cree(self):             # I04
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si')[0], 0)
        self.cambia(install_no_instala=True)
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 1)
        self.assertIn('org.xbmc.kodi', out)

    # ------------------------------------------------------------ aplicar
    def test_x18_lo_que_vuelve_solo_durante_la_limpieza_se_dice_y_no_sale_con_cero(self):            # I05 I06
        self.cambia(al_quitar={ANALITICA: {'enciende': [ACTUALIZADOR]}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 3, out)
        self.assertIn('HAN VUELTO solos: ' + ACTUALIZADOR, out)
        self.assertEqual(self.hecho()['vueltos'], [ACTUALIZADOR])

    def test_x19_si_deja_de_contestar_no_sigue_con_los_demas(self):                                  # J09
        self.cambia(al_quitar={ANALITICA: {'fallos': [{'si': 'echo vivo', 'como': 'mudo', 'veces': -1}]}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('tras tocar ' + ANALITICA, out)
        self.assertTrue(self.lee()['paquetes']['com.vendor.terco']['activo'])
        self.assertNotIn('com.vendor.terco', self.resultados())

    def test_x20_un_ajuste_suelto_que_falla_no_sale_con_cero(self):                                  # M03
        self.cambia(ajustes_que_fallan=['window_animation_scale'])
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 3, out)
        self.assertIn('1 sin poner', out)

    def test_x21_si_cambia_a_otro_lanzador_de_verdad_tambien_para(self):                             # J03
        e = self.lee()
        e['paquetes']['com.otro.lanzador'] = pk('/system/app/Otro/Otro.apk', home=1)
        e['al_quitar'] = {ANALITICA: {'cambia': {'com.otro.lanzador': {'home': 9}}}}
        self.pon(e)
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1, out)
        self.assertIn('el lanzador pasa de', out)
        self.assertTrue(self.lee()['paquetes'][ANALITICA]['activo'])

    def test_x22_si_no_se_puede_leer_system_server_no_empieza_y_a_medias_para(self):                 # J04 J20
        self.cambia(fallos=[{'si': 'pidof', 'como': 'mudo', 'veces': -1}])
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('no empiezo', out)
        self.assertEqual(self.escrituras(), [])
        self.assertEqual(self.copias(), [])
        self.pon(aparato())
        self.cambia(al_quitar={ANALITICA: {'fallos': [{'si': 'pidof', 'como': 'mudo', 'veces': -1}]}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('no consigo leer el proceso del sistema', out)
        self.assertTrue(self.lee()['paquetes'][ANALITICA]['activo'])
        self.assertTrue(self.lee()['paquetes']['com.vendor.terco']['activo'])

    def test_x23_si_se_cae_una_app_del_perfil_o_el_teclado_para(self):                               # J21 J22
        for vital in ('com.netflix.ninja', 'com.google.android.inputmethod.latin', 'com.android.systemui',
                      'com.android.tv.settings'):
            self.pon(aparato())
            self.cambia(al_quitar={ANALITICA: {'logcat': CAIDA % (1, vital)}})
            rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
            self.assertEqual(rc, 1, vital)
            self.assertIn('se ha caido ' + vital, out)
            self.assertTrue(self.lee()['paquetes'][ANALITICA]['activo'])
        self.pon(aparato())                                  # caida nativa, como sale en el registro de Android
        self.cambia(al_quitar={ANALITICA: {'logcat': '01-01 10:00:05.000  700  700 F DEBUG   : pid: 700, tid: 700, name: '
                                                     'surfaceflinger  >>> /system/bin/surfaceflinger <<<\n'}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('se ha caido surfaceflinger', out)

    def test_x24_si_algo_va_mal_tras_desinstalar_una_app_la_vuelve_a_poner(self):                    # J13
        self.cambia(al_quitar={'org.xbmc.kodi': {'pid': '9999'}})
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('lo he repuesto', out)
        self.assertIn('org.xbmc.kodi', self.lee()['paquetes'])

    def test_x25_lo_que_se_tuerce_al_final_tambien_para(self):                                       # J16 J17 J18
        de_verdad = limpia_tv.time.sleep
        estado = self.estado

        def duerme(s):
            if s == limpia_tv.PAUSA_DISCO:                   # durante la espera final se cae el lanzador
                with open(estado, encoding='utf-8') as f:
                    e = json.load(f)
                e['logcat'] = e.get('logcat', '') + CAIDA % (7, LANZADOR)
                with open(estado, 'w', encoding='utf-8') as f:
                    json.dump(e, f)
        with mock.patch.object(limpia_tv.time, 'sleep', duerme):
            rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1, out)
        self.assertIn('Al acabar, se ha caido ' + LANZADOR, out)
        self.assertIn('parado', self.hecho())

    def test_x26_la_escritura_retrasada_de_android_se_espera(self):                                  # J16 J19 K18 O17
        # el aparato escribe en disco el estado de los paquetes 10 s despues; un reinicio antes lo pierde
        estado = self.estado

        def duerme(s):
            with open(estado, encoding='utf-8') as f:
                e = json.load(f)
            e['reloj'] = e.get('reloj', 0) + s
            with open(estado, 'w', encoding='utf-8') as f:
                json.dump(e, f)

        def tiron():                                         # el dueno apaga y enciende justo al acabar la orden
            import adb_falso
            adb_falso.corre(['reboot'], estado)
            self.cambia(reiniciando=0)
        with mock.patch.object(limpia_tv.time, 'sleep', duerme):
            antes = self.foto()
            self.cambia(escritura_retrasada=True)
            self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
            limpio = self.foto()
            tiron()
            self.assertEqual(self.foto(), limpio)             # aplica ha esperado: no se pierde nada
            self.assertEqual(self.corre('deshace')[0], 0)
            tiron()
            self.assertEqual(self.foto(), antes)              # deshace tambien
            # interrumpido a medias (sale sin esperar) y luego «comprueba --reinicia»: espera antes de reiniciar
            de_verdad = limpia_tv.quita_sistema

            def quita(paso):
                de_verdad(paso)
                if paso['pkg'] == ACTUALIZADOR:
                    limpia_tv.PARAR.append(15)
            with mock.patch.object(limpia_tv, 'quita_sistema', quita):
                self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 1)
            self.assertFalse(self.lee()['paquetes'][ACTUALIZADOR]['activo'])
            tiron()                                           # al parar tambien espera: ya estaba en disco
            self.assertFalse(self.lee()['paquetes'][ACTUALIZADOR]['activo'])
            rc, out = self.corre('comprueba', '--perfil', 'tv', '--reinicia')
            self.assertEqual(rc, 0, out)
            self.assertFalse(self.lee()['paquetes'][ACTUALIZADOR]['activo'])

    # ------------------------------------------------------------ deshacer
    def test_x27_deshace_dice_si_el_lanzador_no_es_el_de_antes(self):                                # K08
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.paquete(LANZADOR, activo=False)                 # algo ajeno a la limpieza
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 1)
        self.assertIn('el lanzador es', out)
        self.assertFalse(os.path.isfile(os.path.join(self.copias()[0], 'deshecho.json')))

    def test_x28_una_lectura_a_medias_del_estado_de_un_paquete_no_vale(self):                        # D01
        self.cambia(falla_orden=[{'si': 'pm list packages --user 0 -u ' + ANALITICA, 'veces': 1}])
        self.assertIsNone(limpia_tv.estado_de(ANALITICA))
        self.cambia(falla_orden=[{'si': 'pm list packages --user 0 ' + ANALITICA, 'veces': 1}])
        self.assertIsNone(limpia_tv.estado_de(ANALITICA))
        self.assertEqual(limpia_tv.estado_de(ANALITICA), 'presente')

    # ------------------------------------------------------------ comprobar
    def test_x29_comprueba_dice_mal_cada_cosa_por_separado(self):                                    # O04 O05 O06 O12
        # arranque sin acabar
        e = aparato()
        e['props']['sys.boot_completed'] = '0'
        self.pon(e)
        rc, out = self.corre('comprueba')
        self.assertEqual(rc, 1)
        self.assertIn('MAL   arranque completo', out)
        # el teclado puesto no existe entre los teclados
        e = aparato()
        e['ajustes']['secure']['default_input_method'] = 'com.otro.teclado/.Ime'
        self.pon(e)
        rc, out = self.corre('comprueba')
        self.assertEqual(rc, 1)
        self.assertIn('MAL   teclado', out)
        # los ajustes desactivados (sin copia con que comparar)
        self.pon(aparato())
        self.paquete('com.android.tv.settings', activo=False)
        rc, out = self.corre('comprueba')
        self.assertEqual(rc, 1)
        self.assertIn('MAL   ajustes', out)
        # otro lanzador que el de la copia
        self.pon(aparato())
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        e = self.lee()
        e['paquetes']['com.otro.lanzador'] = pk('/system/app/Otro/Otro.apk', home=9)
        self.pon(e)
        rc, out = self.corre('comprueba')
        self.assertEqual(rc, 1)
        self.assertIn('MAL   lanzador', out)

    def test_x30_comprueba_ve_lo_que_ha_vuelto_aunque_no_tenga_proceso(self):                        # O07
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.paquete(ANALITICA, activo=True)
        self.cambia(sin_proceso=[ANALITICA])
        rc, out = self.corre('comprueba', '--perfil', 'tv')
        self.assertEqual(rc, 1)
        self.assertIn('MAL   lo quitado sigue quitado', out)
        self.assertIn('bien  lo quitado no tiene procesos', out)

    def test_x31_comprueba_ve_que_android_se_reinicia_por_dentro(self):                              # O09
        self.cambia(pid_cambia=True)
        rc, out = self.corre('comprueba')
        self.assertEqual(rc, 1)
        self.assertIn('MAL   el sistema no se reinicia solo', out)

    def test_x32_no_reinicia_con_un_imprescindible_desactivado_despues_de_la_copia(self):            # O03
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.paquete('com.android.systemui', activo=False)
        rc, out = self.corre('comprueba', '--reinicia')
        self.assertEqual(rc, 1)
        self.assertIn('No reinicio', out)
        self.assertNotIn('reboot', ' '.join(self.ordenes()))

    def test_x33_si_tras_reiniciar_adb_no_vuelve_o_pide_permiso_lo_dice(self):                       # O16 O18
        for como, texto in (('offline', 'adb no contesta'), ('unauthorized', 'pide permiso')):
            self.pon(aparato())
            self.cambia(al_reiniciar=como)
            rc, out = self.corre('comprueba', '--reinicia')
            self.assertEqual(rc, 1, como)
            self.assertIn(texto, out)
            self.assertNotIn('bien  arranque completo', out)

    def test_x34_el_proceso_de_un_paquete_quitado_se_ve_aunque_se_llame_de_otra_forma(self):         # fidelidad: ps real
        # en la Mi Box el proceso de tv.alphonso.alphonso_eula se llama tv.alphonso.alphonsoBackgroundService:
        # se le reconoce por el uid, que es solo de ese paquete
        import adb_falso
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.cambia(procesos_de_mas=[[adb_falso.uid_de(self.lee(), ANALITICA), 'com.miui.tv.analyticsBackgroundService']])
        rc, out = self.corre('comprueba', '--perfil', 'tv')
        self.assertEqual(rc, 1, out)
        self.assertIn('SIGUEN com.miui.tv.analyticsBackgroundService', out)
        # un proceso cualquiera con otro uid, o uno del uid del sistema (compartido), no se le achaca
        self.cambia(procesos_de_mas=['com.otra.cosa', [1000, 'com.del.sistema']])
        self.paquete(ANALITICA, uid=1000)
        self.paquete('android', uid=1000)
        rc, out = self.corre('comprueba', '--perfil', 'tv')
        self.assertEqual(rc, 0, out)

    def test_x35_todas_las_ordenes_van_al_aparato_elegido(self):                                     # L06
        from prueba_limpia import ADB_DE_VERDAD
        entorno = {'ADB_FALSO_ESTADO': self.estado, 'ADB_FALSO_LOG': self.log}
        with mock.patch.object(limpia_tv, 'adb', ADB_DE_VERDAD), \
                mock.patch.object(limpia_tv, 'ADB', self.adb_ejecutable()), \
                mock.patch.dict(os.environ, entorno):
            rc, out = self.corre('plan', '--perfil', 'tv')
        self.assertEqual(rc, 0, out)
        sin_serie = [o for o in self.ordenes() if not o.startswith('-s FALSO123 ') and not o.startswith('devices')]
        self.assertEqual(sin_serie, [])

    def test_x36_por_red_la_serie_de_adb_no_es_el_numero_de_serie(self):                             # R34 R35 R36
        # como la Mi Box de verdad: adb la conoce por IP:puerto y su numero de serie es otro
        antes = self.foto()
        e = self.lee()
        e['aparatos'] = ['192.0.2.10:5555 device product:oneday model:MIBOX4 device:oneday transport_id:1']
        e['props']['ro.serialno'] = '10000000000001'
        self.pon(e)
        self.escribe('mibox.json', dict(MIBOX, solo_en=['10000000000001']))
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 0, out)
        self.assertTrue(os.path.basename(self.copias()[0]).startswith('10000000000001_'))
        self.assertEqual(self.hecho()['serie'], '10000000000001')
        self.assertEqual(self.corre('comprueba', '--perfil', 'mibox')[0], 0)
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.foto(), antes)
        self.assertEqual(self.corre('plan', '--perfil', 'mibox', '--aparato', '192.0.2.10')[0], 0)   # R25

    def test_x37_por_red_tras_reiniciar_vuelve_a_conectar(self):                                     # R26
        e = self.lee()
        e['aparatos'] = ['192.0.2.10:5555 device product:oneday model:MIBOX4 device:oneday transport_id:1']
        e['por_red'] = True
        self.pon(e)
        rc, out = self.corre('comprueba', '--reinicia')
        self.assertEqual(rc, 0, out)
        self.assertIn('connect 192.0.2.10:5555', ' '.join(self.ordenes()))
        self.assertIn('bien  arranque completo', out)

    def test_x38_si_android_se_reinicia_por_dentro_insiste_hasta_reponer(self):                      # R32
        # el servicio de paquetes no contesta durante un rato (Android reiniciandose): hay que insistir
        self.cambia(al_quitar={ANALITICA: {'pid': '9999', 'fallos': [{'si': 'pm ', 'como': 'caido', 'veces': 12}]}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('lo he repuesto', out)
        self.assertTrue(self.lee()['paquetes'][ANALITICA]['activo'])

    def test_x39_si_no_se_deja_leer_manda_reponer_igual(self):                                       # J24
        # las listas no vuelven a contestar, pero las ordenes si llegan: lo ultimo tocado se manda reponer a ciegas
        self.cambia(al_quitar={ANALITICA: {'pid': '9999',
                                           'fallos': [{'si': 'pm list packages', 'como': 'caido', 'veces': -1}]}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('NO HE PODIDO REPONERLO', out)          # no lo puede comprobar, y lo dice
        self.assertTrue(self.lee()['paquetes'][ANALITICA]['activo'])   # pero la orden se mando

    def test_x40_el_ajuste_queda_apuntado_antes_de_tocarlo(self):                                    # H02
        def muere(ns, clave, valor):
            raise KeyboardInterrupt()
        with mock.patch.object(limpia_tv, 'pon_ajuste', muere):
            with self.assertRaises(KeyboardInterrupt):
                self.corre('aplica', '--perfil', 'mibox', '--si')
        limpia_tv.REGISTRO = None
        reg = self.hecho()['ajustes']
        self.assertEqual(len(reg), 1)
        self.assertTrue(reg[0]['tocado'])
        self.assertEqual(reg[0]['antes'], '1.0')

    def test_x41_solo_en_es_el_modelo_o_la_serie_enteros(self):                                      # L04
        for trozo in ('MIBOX', 'FALSO', 'one'):
            self.escribe('mibox.json', dict(MIBOX, solo_en=[trozo]))
            rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
            self.assertEqual(rc, 1, trozo)
            self.assertIn('es solo para', out)
        self.assertEqual(self.escrituras(), [])

    def test_x42_tras_reiniciar_espera_a_que_acabe_de_arrancar(self):                                # O18
        self.cambia(arranque_lento=6)
        rc, out = self.corre('comprueba', '--reinicia')
        self.assertEqual(rc, 0, out)
        self.assertIn('bien  arranque completo', out)

    def test_x43_el_riesgo_alto_tambien_frena_lo_instalado_que_la_lista_quita(self):                 # E05
        e = self.lee()
        e['paquetes']['com.vendor.detienda'] = pk('/data/app/detienda-1/base.apk', sistema=False)
        self.pon(e)
        self.lista(**{'com.vendor.detienda': {'que': 'De fabrica por la tienda', 'mibox': 'quitar', 'tv': 'quitar',
                                               'riesgo': 'alto', 'aunque_instalada': True}})
        p = self.plan('tv')['com.vendor.detienda']
        self.assertEqual(p['accion'], 'dejar')
        self.assertTrue(p['dudoso'])
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 0, out)
        self.assertIn('com.vendor.detienda', self.lee()['paquetes'])
        self.assertEqual(self.plan('tv', '--con-riesgo')['com.vendor.detienda']['accion'], 'quitar')

    def test_x44_sin_poder_leer_el_usuario_en_pantalla_no_decide(self):                              # R54
        self.cambia(fallos=[{'si': 'am get-current-user', 'como': 'mudo', 'veces': -1}])
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('usuario', out)
        self.assertEqual(self.escrituras(), [])
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 1)

    def test_x45_el_plan_dice_lo_que_se_desinstala_lo_que_ya_estaba_y_lo_dudoso(self):               # T01 T06 T11
        rc, out = self.corre('plan', '--perfil', 'mibox')
        self.assertEqual(rc, 0, out)
        quita, resto = out.split('SE QUITA (')[1].split('YA ESTABAN DESACTIVADOS')
        self.assertIn('Apps instaladas: se desinstalan del todo y sus datos se pierden (1)', quita)
        desinstala, desactiva = quita.split('Se desactivan; se pueden volver a activar')
        self.assertIn('org.xbmc.kodi', desinstala)
        self.assertIn('com.mitv.tvhome.mitvplus', desactiva)             # de fabrica por la tienda: no se desinstala
        for pkg in ('org.xbmc.kodi', 'com.mitv.tvhome.mitvplus', ANALITICA):
            self.assertIn(pkg, quita)
        self.assertNotIn('com.amazon.amazonvideo.livingroom', quita)     # ya estaba desactivado: no «se quita»
        self.assertIn('com.amazon.amazonvideo.livingroom', resto.split('AJUSTES QUE SE CAMBIAN')[0])
        dudoso = out.split('CON RIESGO ALTO: no se quitan salvo con --con-riesgo (1)')[1].split('SE QUEDA')[0]
        self.assertIn('com.vendor.arriesgado', dudoso)
        # lo que el plan dice que quita es lo que aplica toca, ni mas ni menos
        anunciado = set(l.split()[0] for l in quita.splitlines() if l.startswith('    ') and '.' in l.split()[0])
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si')[0], 0)
        self.assertEqual(set(self.resultados()), anunciado)

    def test_x46_la_pregunta_avisa_de_que_lo_instalado_pierde_sus_datos(self):                       # T05
        class Terminal(io.StringIO):
            def isatty(self):
                return True
        dicho = []

        def pregunta(texto):
            dicho.append(texto)
            return 'n'
        with mock.patch.object(sys, 'stdin', Terminal('n\n')), mock.patch('builtins.input', pregunta):
            rc, out = self.corre('aplica', '--perfil', 'mibox')
        self.assertEqual(rc, 0)
        self.assertIn('pierden sus datos', dicho[0])
        self.assertEqual(self.escrituras(), [])

    def test_x47_comprueba_vigila_lo_quitado_en_todas_las_limpiezas(self):                           # T03
        # primera limpieza parada a medias, segunda completa: lo quitado en la segunda tambien se vigila
        self.cambia(al_quitar={ANALITICA: {'fallos': [{'si': 'echo vivo', 'como': 'mudo', 'veces': 3}]}})
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 1)
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.assertEqual(len(self.copias()), 2)
        segunda = [p for p, r in self.resultados(1).items() if r in limpia_tv.HECHAS and self.resultados(0).get(p) not in limpia_tv.HECHAS]
        self.assertTrue(segunda)
        self.assertEqual(self.corre('comprueba', '--perfil', 'tv')[0], 0)
        self.paquete(segunda[0], activo=True)
        self.cambia(sin_proceso=[segunda[0]])
        rc, out = self.corre('comprueba', '--perfil', 'tv')
        self.assertEqual(rc, 1, out)
        self.assertIn('HAN VUELTO ' + segunda[0], out)


if __name__ == '__main__':
    unittest.main(verbosity=1)
