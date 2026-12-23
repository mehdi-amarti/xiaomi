#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pruebas de lo corregido tras la segunda revision: vigilancia de caidas y del modo de rescate de Android, lo de
fabrica que llego por la tienda (se desactiva, no se desinstala), los APK guardados, lo que ya estaba desactivado
y el texto del plan. Usan el adb de mentira; no tocan ningun aparato.

  python3 pruebas/prueba_nuevas.py
"""
import io
import json
import os
import re
import sys
import unittest
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)
import adb_falso  # noqa: E402
import limpia_tv  # noqa: E402
from prueba_limpia import ADB_DE_VERDAD, Base, pk, aparato, LISTA, MIBOX, TV, CAIDA, LANZADOR, ANALITICA  # noqa: E402

ACTUALIZADOR = 'com.xiaomi.mitv.updateservice'
TVPLUS = 'com.mitv.tvhome.mitvplus'
PRIME = 'com.amazon.amazonvideo.livingroom'
TERCO = 'com.vendor.terco'
ESCRITURAS = ('pm uninstall', 'pm disable', 'pm enable', 'settings put', 'settings delete', 'install-existing',
              ' install ', 'install-multiple', 'reboot', 'pm clear')


def caidas(nombre, veces, desde=1):
    return ''.join(CAIDA % (n, nombre) for n in range(desde, desde + veces))


class Nuevas(Base):
    def escrituras(self):
        return [o for o in self.ordenes() if any(x in o for x in ESCRITURAS)]

    def lista(self, **fichas):
        lista = json.loads(json.dumps(LISTA))
        for pkg, f in fichas.items():
            lista['paquetes'].setdefault(pkg, {}).update(f)
        self.escribe('lista.json', lista)

    def activo(self, pkg):
        d = self.lee()['paquetes'].get(pkg)
        return bool(d and d['presente'] and d['activo'])

    # ------------------------------------------------------------ modo de rescate y caidas al aplicar
    def test_n01_si_android_entra_en_modo_de_rescate_repone_y_para(self):
        self.cambia(al_quitar={ANALITICA: {'props': {'sys.rescue_level': '1'}}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1, out)
        self.assertIn('modo de rescate (sys.rescue_level=1)', out)
        self.assertIn('lo he repuesto', out)
        self.assertTrue(self.activo(ANALITICA))
        self.assertTrue(self.activo(TERCO))                   # iba detras: ni se toca
        self.assertIn('parado', self.hecho())

    def test_n02_con_el_modo_de_rescate_ya_puesto_no_empieza(self):
        e = self.lee()
        e['props']['sys.rescue_level'] = '2'
        self.pon(e)
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('modo de rescate', out)
        self.assertIn('No empiezo', out)
        self.assertEqual(self.escrituras(), [])
        self.assertEqual(self.copias(), [])

    def test_n03_sin_poder_leer_los_procesos_fijos_no_empieza(self):
        self.cambia(fallos=[{'si': 'dumpsys activity processes', 'como': 'mudo', 'veces': -1}])
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('siempre en marcha', out)
        self.assertEqual(self.escrituras(), [])
        self.assertEqual(self.copias(), [])

    def test_n04_una_caida_de_un_proceso_fijo_o_de_un_paquete_protegido_para(self):
        for nombre, mas in (('xiaomi.tvservice', {'fijos': ['xiaomi.tvservice']}),      # fijo: lo vigila el rescate
                            ('com.google.android.gms', {}),                              # protegido
                            ('com.google.android.gms:persistent', {})):
            self.pon(aparato())
            self.cambia(al_quitar={ANALITICA: {'logcat': caidas(nombre, 1)}}, **mas)
            rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
            self.assertEqual(rc, 1, nombre)
            self.assertIn('se ha caido ' + nombre, out)
            self.assertIn('lo he repuesto', out)
            self.assertTrue(self.activo(ANALITICA), nombre)
            self.assertTrue(self.activo(TERCO), nombre)

    def test_n05_otra_app_que_se_cae_tres_veces_para_y_con_dos_sigue(self):
        self.cambia(al_quitar={ANALITICA: {'logcat': caidas('com.otra.app', 2)}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 0, out)
        self.assertFalse(self.activo(TERCO))
        self.pon(aparato())
        self.cambia(al_quitar={ANALITICA: {'logcat': caidas('com.otra.app', 3)}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1, out)
        self.assertIn('se ha caido com.otra.app (3 veces)', out)
        self.assertTrue(self.activo(ANALITICA))
        # las caidas se suman a lo largo de la limpieza: dos al quitar uno y la tercera al quitar otro
        self.pon(aparato())
        self.cambia(al_quitar={ANALITICA: {'logcat': caidas('com.otra.app', 2)},
                               TERCO: {'logcat': caidas('com.otra.app', 1, desde=5)}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1, out)
        self.assertIn('Tras quitar %s, se ha caido com.otra.app (3 veces)' % TERCO, out)
        self.assertFalse(self.activo(ANALITICA))              # el anterior se queda quitado
        self.assertTrue(self.activo(TERCO))                   # el ultimo vuelve a su sitio

    def test_n06_lo_que_se_esta_quitando_puede_caerse_sin_parar_la_limpieza(self):
        # p. ej. las descargas del actualizador de Xiaomi, que en la Mi Box se caen solas cada media hora
        self.cambia(al_quitar={'com.google.android.tvrecommendations': {'logcat': caidas(TERCO, 4)}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 0, out)
        self.assertFalse(self.activo(TERCO))

    def test_n07_las_caidas_de_antes_de_empezar_no_cuentan(self):
        self.cambia(logcat=caidas('com.otra.app', 5) + caidas('xiaomi.tvservice', 2, desde=6), fijos=['xiaomi.tvservice'])
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 0, out)

    def test_n08_al_parar_espera_a_que_android_lo_deje_escrito(self):
        estado = self.estado

        def duerme(s):
            with open(estado, encoding='utf-8') as f:
                e = json.load(f)
            e['reloj'] = e.get('reloj', 0) + s
            with open(estado, 'w', encoding='utf-8') as f:
                json.dump(e, f)

        de_verdad = limpia_tv.quita_sistema

        def quita(paso):
            de_verdad(paso)
            if paso['pkg'] == ACTUALIZADOR:                   # el primero: ctrl+C justo despues
                limpia_tv.PARAR.append(15)
        with mock.patch.object(limpia_tv.time, 'sleep', duerme), mock.patch.object(limpia_tv, 'quita_sistema', quita):
            self.cambia(escritura_retrasada=True)
            rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
            self.assertEqual(rc, 1, out)
            self.assertIn('Interrumpido', out)
            self.assertFalse(self.activo(ACTUALIZADOR))
            adb_falso.corre(['reboot'], estado)               # el dueno apaga y enciende nada mas ver el mensaje
            self.cambia(reiniciando=0)
            self.assertFalse(self.activo(ACTUALIZADOR))       # ya estaba en disco: sigue como dice el registro

    # ------------------------------------------------------------ nada que hacer
    def test_n09_repetir_la_limpieza_sin_nada_que_hacer_no_deja_otra_copia(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si')[0], 0)
        self.assertEqual(len(self.copias()), 1)
        hechas = len(self.escrituras())
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 0, out)
        self.assertIn('Nada que quitar', out)
        self.assertEqual(len(self.copias()), 1)
        self.assertEqual(len(self.escrituras()), hechas)
        # con un ajuste que alguien ha cambiado, si hay algo que hacer: lo pone y lo apunta
        e = self.lee()
        e['ajustes']['global']['window_animation_scale'] = '1.0'
        self.pon(e)
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.copias()), 2)
        self.assertEqual(self.lee()['ajustes']['global']['window_animation_scale'], '0.5')

    # ------------------------------------------------------------ APK guardados
    def test_n10_una_bajada_a_medias_no_deja_nada_y_lo_suelto_no_se_instala(self):
        trozos = ['/data/app/org.xbmc.kodi-1/base.apk', '/data/app/org.xbmc.kodi-1/split_config.es.apk']
        self.paquete('org.xbmc.kodi', apks=trozos)
        self.cambia(pull_falla_en=['split_config'], pull_deja_trozo=True)
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si')[0], 3)
        self.assertTrue(self.resultados()['org.xbmc.kodi'].startswith('no tocada'))
        self.assertFalse(os.path.exists(os.path.join(self.copias()[0], 'apks', 'org.xbmc.kodi')))
        # a la segunda baja entera y se desinstala; un fichero suelto en su carpeta no se instala al deshacer
        self.cambia(pull_falla_en=[], trozos_de={'org.xbmc.kodi': trozos})
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si')[0], 0)
        self.assertNotIn('org.xbmc.kodi', self.lee()['paquetes'])
        carpeta = os.path.join(self.copias()[1], 'apks', 'org.xbmc.kodi')
        with open(os.path.join(carpeta, 'split_de_otra_cosa.apk'), 'w') as f:
            f.write('no es suyo')
        self.assertEqual([os.path.basename(a) for a in limpia_tv.apks_de('org.xbmc.kodi', self.copias())],
                         ['base.apk', 'split_config.es.apk'])
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 0, out)
        orden = [o for o in self.ordenes() if 'install-multiple' in o][-1]
        self.assertNotIn('split_de_otra_cosa', orden)
        self.assertIn('org.xbmc.kodi', self.lee()['paquetes'])

    def test_n11_sin_los_apk_apuntados_o_con_uno_que_falta_no_instala_a_medias(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si')[0], 0)
        copia = self.copias()[0]
        self.assertEqual(len(limpia_tv.apks_de('org.xbmc.kodi', [copia])), 1)
        os.remove(os.path.join(copia, 'apks', 'org.xbmc.kodi', 'base.apk'))
        self.assertEqual(limpia_tv.apks_de('org.xbmc.kodi', [copia]), [])
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 1)
        self.assertIn('sin APK guardado', out)
        # un APK apuntado que no esta en la carpeta de esa app (aunque exista) no vale
        with open(os.path.join(self.tmp, 'fuera.apk'), 'w') as f:
            f.write('un apk de otro sitio')
        h = self.hecho()
        for p in h['paquetes']:
            if p['pkg'] == 'org.xbmc.kodi':
                p['apks'] = [os.path.join('..', '..', 'fuera.apk')]
        self.assertTrue(os.path.isfile(os.path.join(copia, '..', '..', 'fuera.apk')))
        with open(os.path.join(copia, 'hecho.json'), 'w', encoding='utf-8') as f:
            json.dump(h, f)
        self.assertEqual(limpia_tv.apks_de('org.xbmc.kodi', [copia]), [])

    def test_n12_los_apk_quedan_apuntados_antes_de_desinstalar(self):
        de_verdad, visto = limpia_tv.sh, {}

        def sh(orden, tiempo=90):
            if orden == 'pm uninstall org.xbmc.kodi':
                visto['apks'] = [p for p in self.hecho()['paquetes'] if p['pkg'] == 'org.xbmc.kodi'][0]['apks']
            return de_verdad(orden, tiempo=tiempo)
        with mock.patch.object(limpia_tv, 'sh', sh):
            self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si')[0], 0)
        self.assertEqual(visto['apks'], [os.path.join('apks', 'org.xbmc.kodi', 'base.apk')])

    # ------------------------------------------------------------ de fabrica por la tienda: se desactiva
    def test_n13_lo_de_fabrica_que_llego_por_la_tienda_se_desactiva_y_se_repone_activandolo(self):
        antes = self.foto()
        p = self.plan('tv')[TVPLUS]
        self.assertEqual((p['accion'], p['clase'], p.get('desactivar')), ('quitar', 'instalada', True))
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 0, out)
        d = self.lee()['paquetes'][TVPLUS]
        self.assertTrue(d['presente'] and not d['activo'])
        self.assertEqual(self.resultados()[TVPLUS], 'desactivada')
        self.assertFalse([o for o in self.ordenes() if o.split()[2:3] == ['pull'] or 'pm uninstall' in o])
        self.assertFalse(os.path.exists(os.path.join(self.copias()[0], 'apks')))
        self.assertNotIn('se desinstalan del todo', out)
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.foto(), antes)
        self.assertFalse([o for o in self.ordenes() if 'install' in o and 'shell' not in o])

    def test_n14_si_ya_estaba_desactivada_no_se_toca_y_si_va_mal_se_vuelve_a_activar(self):
        self.paquete(TVPLUS, activo=False)
        self.assertTrue(self.plan('tv')[TVPLUS].get('ya'))
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.assertNotIn(TVPLUS, self.resultados())
        self.assertIn(TVPLUS, self.hecho()['ya'])
        self.pon(aparato())
        self.cambia(al_quitar={TVPLUS: {'pid': '9999'}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('lo he repuesto', out)
        self.assertTrue(self.activo(TVPLUS))

    # ------------------------------------------------------------ comprobar
    def test_n15_comprueba_ve_volver_lo_que_ya_estaba_desactivado(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si')[0], 0)
        self.assertEqual(self.hecho()['ya'], [PRIME])
        rc, out = self.corre('comprueba', '--perfil', 'mibox')
        self.assertEqual(rc, 0, out)
        self.assertIn('lo que ya estaba desactivado sigue asi (1)', out)
        self.paquete(PRIME, activo=True)                      # el actualizador o la tienda lo reactivan
        rc, out = self.corre('comprueba', '--perfil', 'mibox')
        self.assertEqual(rc, 1, out)
        self.assertIn('lo que ya estaba desactivado sigue asi (1): HAN VUELTO ' + PRIME, out)

    def test_n16_tras_reiniciar_las_caidas_repetidas_de_lo_que_se_queda_cuentan(self):
        casos = ((caidas('com.otra.app', 3), 1), (caidas('com.otra.app', 2), 1), (caidas('com.otra.app', 1), 0),
                 (caidas('com.google.android.gms', 2), 1), (caidas('com.google.android.gms', 1), 0),
                 (caidas('xiaomi.tvservice', 2), 1), (caidas('xiaomi.tvservice', 1), 0),
                 (caidas(ANALITICA, 4), 0),                   # de lo quitado: no es por lo que se queda
                 (caidas('com.android.systemui', 1), 1))
        for registro, espera in casos:
            self.pon(aparato())
            self.cambia(fijos=['xiaomi.tvservice'])
            self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
            self.cambia(logcat_tras_reinicio=registro)
            rc, out = self.corre('comprueba', '--perfil', 'tv', '--reinicia')
            self.assertEqual(rc, espera, registro + out)
            self.assertEqual('PREOCUPAN' in out, bool(espera), registro)

    def test_n17_sin_reiniciar_solo_cuentan_las_caidas_de_despues_de_la_limpieza(self):
        self.cambia(logcat=caidas('com.otra.app', 4))
        rc, out = self.corre('comprueba', '--perfil', 'tv')   # sin limpieza hecha: solo es un dato
        self.assertEqual(rc, 0, out)
        self.assertIn('puede haberlas de antes', out)
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        rc, out = self.corre('comprueba', '--perfil', 'tv')   # las de antes de limpiar siguen sin contar
        self.assertEqual(rc, 0, out)
        self.assertNotIn('PREOCUPAN', out)
        e = self.lee()
        e['logcat'] += caidas('com.otra.app', 3, desde=5)
        self.pon(e)
        rc, out = self.corre('comprueba', '--perfil', 'tv')
        self.assertEqual(rc, 1, out)
        self.assertIn('PREOCUPAN: com.otra.app', out)

    def test_n18_no_reinicia_con_el_modo_de_rescate_ni_con_algo_cayendose(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        e = self.lee()
        e['props']['sys.rescue_level'] = '1'
        self.pon(e)
        rc, out = self.corre('comprueba', '--perfil', 'tv', '--reinicia')
        self.assertEqual(rc, 1)
        self.assertIn('No reinicio', out)
        self.assertIn('modo de rescate', out)
        self.assertFalse([o for o in self.ordenes() if o.split()[-1] == 'reboot'])
        e = self.lee()
        del e['props']['sys.rescue_level']
        e['logcat'] = e.get('logcat', '') + caidas('com.google.android.gms', 2)
        self.pon(e)
        rc, out = self.corre('comprueba', '--perfil', 'tv', '--reinicia')
        self.assertEqual(rc, 1)
        self.assertIn('No reinicio: desde la limpieza se ha caido com.google.android.gms', out)
        self.assertFalse([o for o in self.ordenes() if o.split()[-1] == 'reboot'])

    def test_n22_sin_poder_leer_los_procesos_no_lo_da_por_bueno(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.cambia(fallos=[{'si': 'ps -A -o', 'como': 'mudo', 'veces': -1}])
        rc, out = self.corre('comprueba', '--perfil', 'tv')
        self.assertEqual(rc, 1, out)
        self.assertIn('MAL   lo quitado no tiene procesos en marcha (no se pudo leer)', out)

    def test_n25_sin_poder_leer_el_modo_de_rescate_no_reinicia(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        # la primera lectura de «getprop» (que aparato es) va bien; las siguientes, no
        self.cambia(fallos=[{'si': 'getprop', 'como': 'mudo', 'veces': -1, 'salta': 1}])
        rc, out = self.corre('comprueba', '--perfil', 'tv', '--reinicia')
        self.assertEqual(rc, 1, out)
        self.assertIn('no reinicio a ciegas', out)
        self.assertFalse([o for o in self.ordenes() if o.split()[-1] == 'reboot'])

    # ------------------------------------------------------------ el recuento final y deshacer
    def test_n23_una_lectura_perdida_al_final_no_convierte_lo_hecho_en_un_error(self):
        pierde = lambda veces: {TERCO: {'fallos': [{'si': 'pm list packages --user 0 -e', 'como': 'mudo', 'veces': veces}]}}
        self.cambia(al_quitar=pierde(1))                      # TERCO es el ultimo: lo siguiente es el recuento final
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 0, out)
        self.assertIn('Hecho: 6 paquetes quitados, 0 sin quitar', out)
        self.assertEqual(self.hecho()['vueltos'], [])
        self.pon(aparato())
        self.cambia(al_quitar=pierde(-1))                     # no se deja leer de ninguna manera
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 3, out)
        self.assertIn('Hecho: 6 paquetes quitados, 0 sin quitar', out)
        self.assertIn('No he podido leer si algo de lo quitado ha vuelto', out)
        self.assertNotIn('ERROR', out)
        h = self.hecho(-1)
        self.assertIsNone(h['vueltos'])
        self.assertIn('despues', h)
        self.assertNotIn('parado', h)

    def test_n24_una_app_instalada_que_estaba_desactivada_vuelve_desactivada(self):
        self.paquete('org.xbmc.kodi', activo=False)
        antes = self.foto()
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si')[0], 0)
        self.assertNotIn('org.xbmc.kodi', self.lee()['paquetes'])
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 0, out)
        self.assertIn('desactivada, como estaba', out)
        self.assertEqual(self.foto(), antes)
        # y lo mismo si hay que reponerla a mitad de la limpieza porque algo ha ido mal
        self.pon(aparato())
        self.paquete('org.xbmc.kodi', activo=False)
        self.cambia(al_quitar={'org.xbmc.kodi': {'pid': '9999'}})
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('lo he repuesto', out)
        d = self.lee()['paquetes']['org.xbmc.kodi']
        self.assertTrue(d['presente'] and not d['activo'])

    # ------------------------------------------------------------ texto del plan
    def test_n19_el_plan_no_recorta_ninguna_nota(self):
        larga = ' '.join('palabra%d' % n for n in range(60)) + ' FINAL-DE-LA-NOTA'
        self.lista(**{ANALITICA: {'si_quita': larga}})
        rc, out = self.corre('plan', '--perfil', 'mibox')
        self.assertEqual(rc, 0, out)
        self.assertIn(larga, re.sub(r'\s+', ' ', out))
        self.assertLessEqual(max(len(l) for l in out.splitlines()), 200)

    def test_n20_cada_paquete_dice_lo_que_toca_segun_lo_que_se_hace_con_el(self):
        self.lista(**{'com.netflix.ninja': {'nota': 'SIEMPRE', 'si_quita': 'AL-QUITARLO', 'si_queda': 'AL-DEJARLO',
                                            'si_queda_tv': 'AL-DEJARLO-EN-LA-TELE'},
                      'com.vendor.arriesgado': {'si_quita': 'RIESGO-AL-QUITAR', 'si_queda': 'MIENTRAS-SIGA'}})
        linea = lambda out, pkg: re.sub(r'\s+', ' ', out.split('    ' + pkg, 1)[1].split('\n    com.', 1)[0])
        rc, out = self.corre('plan', '--perfil', 'mibox')
        netflix = linea(out, 'com.netflix.ninja')
        self.assertIn('SIEMPRE', netflix)
        self.assertIn('AL-QUITARLO', netflix)
        self.assertNotIn('AL-DEJARLO', netflix)
        dudoso = linea(out, 'com.vendor.arriesgado')          # se queda por su riesgo: dice las dos cosas
        self.assertIn('RIESGO-AL-QUITAR', dudoso)
        self.assertIn('MIENTRAS-SIGA', dudoso)
        self.assertNotIn('[riesgo alto]', out)
        rc, out = self.corre('plan', '--perfil', 'tv')
        netflix = linea(out, 'com.netflix.ninja')
        self.assertIn('SIEMPRE', netflix)
        self.assertIn('AL-DEJARLO-EN-LA-TELE', netflix)
        self.assertNotIn('AL-QUITARLO', netflix)
        rc, out = self.corre('plan', '--perfil', 'tv', '--con-riesgo')
        arriesgado = linea(out.split('SE QUITA (')[1], 'com.vendor.arriesgado')
        self.assertIn('RIESGO-AL-QUITAR', arriesgado)
        self.assertNotIn('MIENTRAS-SIGA', arriesgado)
        self.assertIn('[riesgo alto]', arriesgado)

    def test_n21_los_pasos_a_mano_salen_en_el_plan_y_al_acabar(self):
        self.escribe('tv.json', dict(TV, a_mano=['Apaga la depuracion USB', 'Quita la actualizacion automatica']))
        rc, out = self.corre('plan', '--perfil', 'tv')
        self.assertIn('A MANO EN LA TELE: lo que adb no puede hacer (2)', out)
        self.assertIn('- Apaga la depuracion USB', out)
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 0, out)
        final = out.split('Hecho: ')[1]
        self.assertIn('- Quita la actualizacion automatica', final)
        self.assertIn('paquetes de sistema no estan en las listas', final)
        self.assertEqual(self.hecho()['desconocidos'], sorted(p for p, e in self.plan('tv').items() if e.get('desconocido')))
        self.escribe('tv.json', dict(TV, a_mano='una frase suelta'))
        rc, out = self.corre('plan', '--perfil', 'tv')
        self.assertEqual(rc, 1)
        self.assertIn('a_mano', out)

    # ------------------------------------------------------------ lo que salio en la ultima revision
    def reinicios(self):
        return len([o for o in self.ordenes() if o.split()[-1] == 'reboot'])

    def aplica_y_al_acabar(self, texto):
        """Aplica el perfil tv y, en la vigilancia del final, el registro de caidas trae `texto`."""
        puesto = []

        def duerme(s):
            if s == limpia_tv.PAUSA_DISCO and not puesto:
                puesto.append(1)
                self.cambia(logcat=self.lee().get('logcat', '') + texto)
        with mock.patch.object(limpia_tv.time, 'sleep', duerme):
            return self.corre('aplica', '--perfil', 'tv', '--si')

    def pierde(self, orden, veces, **mas):
        self.cambia(fallos=[dict({'si': orden, 'como': 'mudo', 'veces': veces}, **mas)])

    def test_n26_lo_que_para_la_limpieza_al_acabar_repone_lo_ultimo_y_sigue_contando(self):
        for texto in (caidas('com.android.systemui', 1), caidas('com.google.android.gms', 2)):
            self.pon(aparato())
            antes = self.foto()
            rc, out = self.aplica_y_al_acabar(texto)
            self.assertEqual(rc, 1, out)
            self.assertIn('Al acabar, se ha caido', out)
            self.assertIn('he repuesto lo ultimo que habia quitado (%s)' % TERCO, out)
            self.assertTrue(self.activo(TERCO))
            self.assertFalse(self.activo(ANALITICA))
            habia = self.reinicios()
            self.assertEqual(self.corre('comprueba', '--perfil', 'tv')[0], 1)
            rc, out = self.corre('comprueba', '--perfil', 'tv', '--reinicia')
            self.assertEqual(rc, 1)
            self.assertIn('No reinicio', out)
            self.assertEqual(self.reinicios(), habia)
            self.assertEqual(self.corre('deshace')[0], 0)
            self.assertEqual(self.foto(), antes)
            self.assertEqual(self.corre('comprueba', '--perfil', 'tv', '--reinicia')[0], 0)     # deshecha, ya se puede
            self.assertEqual(self.reinicios(), habia + 1)

    def test_n27_si_la_limpieza_muere_a_mitad_tambien_hay_con_que_comparar(self):
        class Muere(BaseException):
            pass
        de_verdad = limpia_tv.quita_sistema

        def quita(paso):
            de_verdad(paso)
            if paso['pkg'] == ANALITICA:
                raise Muere()
        with mock.patch.object(limpia_tv, 'quita_sistema', quita):
            with self.assertRaises(Muere):
                self.corre('aplica', '--perfil', 'tv', '--si')
        self.cambia(logcat=self.lee().get('logcat', '') + caidas('com.android.systemui', 1))
        rc, out = self.corre('comprueba', '--perfil', 'tv', '--reinicia')
        self.assertEqual(rc, 1)
        self.assertIn('No reinicio', out)
        self.assertEqual(self.reinicios(), 0)

    def test_n28_otra_limpieza_no_tapa_lo_que_se_cayo_desde_la_primera(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.cambia(logcat=self.lee().get('logcat', '') + caidas('com.google.android.gms', 2))
        self.paquete(ANALITICA, activo=True)                  # algo ha vuelto: se limpia otra vez
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.assertEqual(len(self.copias()), 2)
        rc, out = self.corre('comprueba', '--perfil', 'tv')
        self.assertEqual(rc, 1, out)
        self.assertIn('PREOCUPAN: com.google.android.gms', out)

    def test_n29_deshacer_con_una_orden_perdida_no_manda_instalar_a_mano(self):
        for orden in ('pm list packages --user 0 -u ' + TVPLUS, 'pm enable --user 0 ' + TVPLUS):
            self.pon(aparato())
            antes = self.foto()
            self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
            self.assertFalse(self.activo(TVPLUS))
            self.pierde(orden, 1)
            rc, out = self.corre('deshace')
            self.assertEqual(rc, 0, out)
            self.assertEqual(self.foto(), antes)
        # y una que si se desinstalo se vuelve a instalar aunque la primera lectura se pierda
        self.pon(aparato())
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si')[0], 0)
        self.assertNotIn('org.xbmc.kodi', self.lee()['paquetes'])
        self.pierde('pm list packages --user 0 -u org.xbmc.kodi', 1)
        rc, out = self.corre('deshace')
        self.assertEqual(rc, 0, out)
        self.assertTrue(self.activo('org.xbmc.kodi'))

    def test_n30_sin_poder_leer_las_caidas_ni_empieza_ni_sigue(self):
        self.pierde('logcat -b crash', -1)
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('registro de caidas: no empiezo', out)
        self.assertEqual((self.escrituras(), self.copias()), ([], []))
        # una lectura perdida no para nada, ni hace pasar por nueva una caida de antes
        for orden in ('logcat -b crash', 'dumpsys activity processes'):
            self.pon(aparato())
            self.cambia(logcat=caidas('com.google.android.gms', 1))
            self.pierde(orden, 1)
            rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
            self.assertEqual(rc, 0, orden + out)
        # a mitad de la limpieza: repone lo ultimo y para
        self.pon(aparato())
        self.cambia(al_quitar={ANALITICA: {'fallos': [{'si': 'logcat -b crash', 'como': 'mudo', 'veces': -1}]}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('no consigo leer el registro de caidas; lo he repuesto', out)
        self.assertTrue(self.activo(ANALITICA) and self.activo(TERCO))

    def test_n31_sin_poder_leer_las_propiedades_ni_empieza_ni_sigue(self):
        self.pierde('getprop', -1, salta=1)                   # la primera (que aparato es) va bien
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1)
        self.assertIn('propiedades del aparato: no empiezo', out)
        self.assertEqual((self.escrituras(), self.copias()), ([], []))
        for veces, espera in ((1, 0), (-1, 1)):               # una perdida no para; todas, si
            self.pon(aparato())
            self.cambia(al_quitar={ANALITICA: {'fallos': [{'si': 'getprop', 'como': 'mudo', 'veces': veces}]}})
            rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
            self.assertEqual(rc, espera, out)
            self.assertEqual('no consigo leer las propiedades del aparato; lo he repuesto' in out, bool(espera))

    def test_n32_comprueba_no_da_por_bueno_lo_que_no_ha_podido_leer(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        for orden in ('pm list packages --user 0 -U', 'ps -A -o UID', 'logcat -b crash', 'dumpsys activity processes'):
            self.pierde(orden, 1)                             # una perdida: insiste
            rc, out = self.corre('comprueba', '--perfil', 'tv')
            self.assertEqual(rc, 0, orden + out)
            self.pierde(orden, -1)
            rc, out = self.corre('comprueba', '--perfil', 'tv')
            self.assertEqual(rc, 1, orden + out)
            self.assertIn('no se pudo leer', out)
        for orden in ('logcat -b crash', 'dumpsys activity processes'):
            self.pierde(orden, -1)
            rc, out = self.corre('comprueba', '--perfil', 'tv', '--reinicia')
            self.assertEqual(rc, 1, orden)
            self.assertIn('no reinicio a ciegas', out)
        self.assertEqual(self.reinicios(), 0)

    def test_n36_un_formato_que_no_se_entiende_no_es_que_no_haya_procesos_fijos(self):
        with mock.patch.object(limpia_tv, 'lee', lambda *a, **k: (0, 'ACTIVITY MANAGER RUNNING PROCESSES, otro formato')):
            self.assertIsNone(limpia_tv.persistentes())

    def test_n33_comprueba_insiste_si_se_pierde_una_lista_de_paquetes(self):
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.pierde('pm list packages --user 0 -e', 1)
        rc, out = self.corre('comprueba', '--perfil', 'tv')
        self.assertEqual(rc, 0, out)
        self.assertIn('bien  lo quitado sigue quitado', out)
        self.pierde('pm list packages --user 0 -e', -1)
        rc, out = self.corre('comprueba', '--perfil', 'tv')
        self.assertEqual(rc, 1, out)
        self.assertIn('no ha llegado entera', out)

    def test_n34_al_parar_lo_dice_antes_de_esperar_y_se_puede_repetir(self):
        self.cambia(al_quitar={TERCO: {'logcat': caidas('com.google.android.gms', 1)}})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 1, out)
        self.assertLess(out.index('  PARO: Tras quitar ' + TERCO), out.index('ERROR: '))
        self.assertIn('Puede venir tambien del anterior, ', out)
        self.assertIn('repite el mismo «aplica»', out)
        self.assertTrue(self.activo(TERCO))
        self.cambia(al_quitar={})
        rc, out = self.corre('aplica', '--perfil', 'tv', '--si')
        self.assertEqual(rc, 0, out)
        self.assertIn('SE QUITA (1)', out)                    # solo lo que faltaba
        self.assertFalse(self.activo(TERCO))

    def test_n35_las_caidas_de_antes_de_limpiar_no_impiden_reiniciar_y_se_espera_antes_y_despues(self):
        self.cambia(logcat=caidas('com.google.android.gms', 3))
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        registro = self.log

        def duerme(s):
            with open(registro, 'a', encoding='utf-8') as f:
                f.write('espera %s\n' % s)
        with mock.patch.object(limpia_tv.time, 'sleep', duerme):
            rc, out = self.corre('comprueba', '--perfil', 'tv', '--reinicia')
        self.assertEqual(rc, 0, out)
        self.assertIn('pasados diez minutos', out)
        o = self.ordenes()
        n = next(i for i, x in enumerate(o) if x.split()[-1] == 'reboot')
        self.assertIn('espera %s' % limpia_tv.PAUSA_DISCO, o[n - 3:n])      # lo ultimo quitado, ya en disco
        self.assertIn('espera 60', o[n:])                                   # y un minuto para que se asiente


    # ------------------------------------------------------------ lo propio de cada casa, fuera de lo que se publica
    def test_n36_aparatos_json_ata_un_perfil_a_una_de_dos_cajas_iguales(self):
        os.makedirs(limpia_tv.COPIAS)
        ruta = os.path.join(limpia_tv.COPIAS, 'aparatos.json')

        def ata(texto):
            with open(ruta, 'w', encoding='utf-8') as f:
                f.write(texto)
        ata('{"mibox": ["OTRA456"]}')                         # el perfil dice el modelo y casa, pero es el de la otra caja
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si', '--aparato', 'FALSO123')
        self.assertEqual(rc, 1, out)
        self.assertIn('es solo para OTRA456', out)
        for malo in ('[]', '{', '{"mibox": "FALSO123"}', '{"mibox": []}', '{"mibox": [7]}'):
            ata(malo)
            self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si', '--aparato', 'FALSO123')[0], 1, malo)
        self.assertEqual(self.escrituras(), [])
        self.assertEqual(os.listdir(limpia_tv.COPIAS), ['aparatos.json'])
        ata('{"tv": ["OTRA456"]}')                            # no dice nada de este perfil: vale lo que diga el
        self.assertEqual(self.corre('plan', '--perfil', 'mibox')[0], 0)
        ata('{"mibox": ["falso123"]}')
        antes = self.foto()
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si', '--aparato', 'FALSO123')[0], 0)
        self.assertNotEqual(self.foto(), antes)
        rc, out = self.corre('deshace')                       # el fichero suelto no se toma por una copia
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.foto()[1], antes[1])

    def test_n37_adb_el_de_la_variable_el_del_proyecto_o_el_del_ordenador(self):
        suyo = os.path.join(self.tmp, 'herramientas', 'platform-tools', 'adb')
        with mock.patch.object(limpia_tv, 'AQUI', self.tmp), mock.patch.dict(os.environ), \
                mock.patch.object(limpia_tv.shutil, 'which', lambda n: None):
            os.environ.pop('ADB', None)
            self.assertEqual(limpia_tv.busca_adb(), suyo)     # no hay ninguno: el error dice donde ponerlo
            with mock.patch.object(limpia_tv.shutil, 'which', lambda n: '/opt/adb' if n == 'adb' else None):
                self.assertEqual(limpia_tv.busca_adb(), '/opt/adb')
                os.makedirs(os.path.dirname(suyo))
                open(suyo, 'w').close()
                self.assertEqual(limpia_tv.busca_adb(), suyo)
                os.environ['ADB'] = '/otro/adb'
                self.assertEqual(limpia_tv.busca_adb(), '/otro/adb')

    # ------------------------------------------------------------ en el aparato de otra persona
    def test_n38_un_adb_que_no_es_para_este_ordenador_se_dice(self):
        ajeno = os.path.join(self.tmp, 'adb')
        with open(ajeno, 'wb') as f:
            f.write(b'\x7fELF' + b'\0' * 60)
        os.chmod(ajeno, 0o755)
        for ruta in (ajeno, os.path.join(self.tmp, 'no_hay')):
            with mock.patch.object(limpia_tv, 'adb', ADB_DE_VERDAD), mock.patch.object(limpia_tv, 'ADB', ruta):
                rc, out = self.corre('estado')
            self.assertEqual(rc, 1, out)
            self.assertIn('No encuentro adb en ' + ruta, out)

    def test_n39_el_plan_avisa_si_la_compilacion_no_es_la_probada(self):
        self.escribe('mibox.json', dict(MIBOX, probado_en='PI.3933'))
        e = self.lee()
        for compilacion, avisa in (('PI.3933 release-keys', False), ('PI.3595 release-keys', True), ('STTC.4560', True), ('', True)):
            e['props']['ro.build.display.id'] = compilacion
            self.pon(e)
            rc, out = self.corre('aplica', '--perfil', 'mibox', '--simula')
            self.assertEqual(rc, 0, out)
            self.assertEqual('OJO: este perfil solo se ha probado con la compilacion PI.3933' in out, avisa, compilacion)
        self.assertNotIn('OJO', self.corre('plan', '--perfil', 'tv')[1])       # un perfil que no lo dice
        self.escribe('mibox.json', dict(MIBOX, probado_en=['PI.3933']))
        self.assertEqual(self.corre('plan', '--perfil', 'mibox')[0], 1)

    def test_n40_el_salvapantallas_que_ha_elegido_cada_uno_se_respeta(self):
        clave, colores = 'screensaver_components', 'com.android.dreams.basic/.Colors'
        propio = 'org.videolan.vlc/.Sueno'
        for puesto, queda in ((propio, propio), ('com.google.android.backdrop/.Backdrop', colores), (None, colores), ('', colores),
                              ('com.no.existe/.Sueno', colores), (propio + ',com.google.android.backdrop/.Backdrop', colores),
                              ('org.xbmc.kodi/.Sueno', colores)):               # Kodi tambien se va
            e = aparato()
            e['ajustes']['secure'][clave] = puesto
            if puesto is None:
                del e['ajustes']['secure'][clave]
            self.pon(e)
            antes = self.foto()
            rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')
            self.assertEqual(rc, 0, out)
            self.assertEqual(self.lee()['ajustes']['secure'][clave], queda, puesto)
            self.assertEqual(clave in out, queda != puesto, puesto)              # ni lo toca ni lo anuncia
            self.assertFalse(self.activo('com.google.android.backdrop'))
            self.assertEqual(self.corre('deshace')[0], 0)
            self.assertEqual(self.foto()[1], antes[1], puesto)
        e = aparato()                                          # el que eligio es de una app apagada: ya no funciona
        e['ajustes']['secure'][clave] = propio
        e['paquetes']['org.videolan.vlc']['activo'] = False
        self.pon(e)
        self.assertEqual(self.corre('aplica', '--perfil', 'mibox', '--si')[0], 0)
        self.assertEqual(self.lee()['ajustes']['secure'][clave], colores)

    def test_n41_un_lector_de_pantalla_encendido_no_se_quita(self):
        lector = 'com.google.android.marvin.talkback'
        self.lista(**{lector: {'que': 'Lector de pantalla', 'mibox': 'quitar', 'tv': 'quitar', 'riesgo': 'bajo'}})
        e = self.lee()
        e['paquetes'][lector] = pk('/system/app/talkback/talkback.apk')
        self.pon(e)
        self.assertEqual(self.plan('mibox')[lector]['accion'], 'quitar')
        e['ajustes']['secure']['enabled_accessibility_services'] = 'org.otro/.Boton:%s/%s.Servicio' % (lector, lector)
        self.pon(e)
        ficha = self.plan('mibox')[lector]
        self.assertEqual((ficha['accion'], ficha['motivo']), ('proteger', 'en uso: accesibilidad'))
        self.cambia(fallos=[{'si': 'enabled_accessibility_services', 'como': 'mudo'}])
        rc, out = self.corre('aplica', '--perfil', 'mibox', '--si')             # si no se puede leer, no se decide
        self.assertEqual(rc, 1, out)
        self.assertIn('accesibilidad', out)
        self.assertEqual(self.escrituras(), [])

    def test_n42_comprueba_no_da_por_malo_lo_que_ya_estaba_asi_antes_de_limpiar(self):
        voz, netflix = 'com.google.android.katniss', 'com.netflix.ninja'
        self.escribe('mio.json', dict(TV, nombre='mio', se_quedan=[netflix, PRIME, voz]))
        e = self.lee()
        e['paquetes'][voz] = pk('/system/priv-app/Katniss/Katniss.apk')          # nunca ha tenido icono
        e['paquetes'][netflix]['activo'] = False                                # la habia apagado su dueno
        e['paquetes'].pop(PRIME, None)                                          # y esta nunca la tuvo
        self.pon(e)
        self.assertEqual(self.corre('aplica', '--perfil', 'mio', '--si')[0], 0)
        rc, out = self.corre('comprueba', '--perfil', 'mio')
        self.assertEqual(rc, 0, out)
        for texto in (voz + ' no tiene icono con que abrirla', netflix + ' esta desactivada', PRIME + ' no esta instalada'):
            self.assertIn('app: %s, igual que antes de limpiar' % texto, out)
        self.paquete(voz, activo=False)                                         # esto si es nuevo
        rc, out = self.corre('comprueba', '--perfil', 'mio')
        self.assertEqual(rc, 1, out)
        self.assertIn('MAL   app: %s esta desactivada' % voz, out)

    def test_n44_lo_que_quita_una_segunda_limpieza_no_pasa_por_ser_de_antes(self):
        netflix = 'com.netflix.ninja'
        self.escribe('sin_ella.json', dict(TV, nombre='sin_ella', se_quedan=[], se_quitan=[netflix]))
        self.lista(**{netflix: {'que': 'Netflix', 'mibox': 'quitar', 'tv': 'dejar', 'riesgo': 'bajo'}})
        self.paquete(netflix, activo=False)
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.paquete(netflix, activo=True)                                      # su dueno la enciende entre las dos
        self.assertEqual(self.corre('comprueba', '--perfil', 'tv')[0], 0)
        self.assertEqual(self.corre('aplica', '--perfil', 'sin_ella', '--si')[0], 0)
        self.assertFalse(self.activo(netflix))
        rc, out = self.corre('comprueba', '--perfil', 'tv')
        self.assertEqual(rc, 1, out)
        self.assertIn('MAL   app: %s esta desactivada' % netflix, out)

    def test_n46_con_dos_limpiezas_igual_que_antes_es_en_las_dos(self):
        netflix = 'com.netflix.ninja'
        self.paquete(netflix, activo=False)
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.assertEqual(self.corre('comprueba', '--perfil', 'tv')[0], 0)         # apagada estaba y apagada sigue
        self.paquete(netflix, activo=True)                                      # su dueno la enciende,
        self.paquete(ANALITICA, activo=True)                                    # algo vuelve y se limpia otra vez
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        self.assertEqual(len(self.copias()), 2)
        self.paquete(netflix, activo=False)                                     # y ahora se pierde
        rc, out = self.corre('comprueba', '--perfil', 'tv')
        self.assertEqual(rc, 1, out)
        self.assertIn('MAL   app: %s esta desactivada' % netflix, out)

    def test_n45_lo_que_su_dueno_vuelve_a_activar_y_su_perfil_deja_no_ha_vuelto_solo(self):
        self.escribe('mio.json', dict(TV, nombre='mio', se_quedan=[ANALITICA]))
        self.assertEqual(self.corre('aplica', '--perfil', 'tv', '--si')[0], 0)
        rc, out = self.corre('comprueba', '--perfil', 'mio')
        self.assertEqual(rc, 1, out)                                            # aun no la ha activado
        self.assertIn('MAL   app: %s esta desactivada' % ANALITICA, out)
        self.assertNotIn('HAN VUELTO', out)
        self.paquete(ANALITICA, activo=True, icono=True)
        self.cambia(procesos_de_mas=[ANALITICA + ':remoto'])                     # y tiene sus procesos en marcha
        rc, out = self.corre('comprueba', '--perfil', 'mio')
        self.assertEqual(rc, 0, out)
        self.assertIn('bien  app: ' + ANALITICA, out)
        for args in (('--perfil', 'tv'), ()):                                   # para otro perfil, o sin decirlo, si
            rc, out = self.corre('comprueba', *args)
            self.assertEqual(rc, 1, out)
            self.assertIn('HAN VUELTO ' + ANALITICA, out)

    def test_n43_arrepentirse_en_la_pregunta_no_toca_nada(self):
        class Terminal(io.StringIO):
            def isatty(self):
                return True
        for dicho, aplica in (('n', False), ('', False), ('no', False), (EOFError, False), (KeyboardInterrupt, False),
                              ('s', True), ('Si', True), ('sí', True)):
            self.pon(aparato())
            antes = self.foto()
            pregunta = mock.Mock(side_effect=dicho) if isinstance(dicho, type) else mock.Mock(return_value=dicho)
            with mock.patch.object(sys, 'stdin', Terminal()), mock.patch('builtins.input', pregunta):
                rc, out = self.corre('aplica', '--perfil', 'mibox')
            self.assertEqual(rc, 0, out)
            self.assertEqual(self.foto() != antes, aplica, dicho)
            self.assertEqual('No se ha tocado nada' in out, not aplica, dicho)
            if aplica:
                self.assertEqual(self.corre('deshace')[0], 0)


if __name__ == '__main__':
    unittest.main()
