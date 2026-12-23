#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Un adb de mentira para las pruebas: hace de aparato a partir de un JSON y apunta cada orden en un registro.
Solo entiende lo que usa limpia_tv.py. Se puede llamar como programa (ADB_FALSO_ESTADO, ADB_FALSO_LOG) o, desde
las pruebas, con corre(args, ruta_estado, ruta_log).

Para provocar fallos, en el JSON:
  fallos       [{"si": trozo de la orden, "veces": n, "como": "mudo" | "error" | "pierde" | "caido", "salta": las que van bien antes}]
               mudo: no hace nada ni contesta; error: «error: closed»; pierde: lo hace, pero la respuesta no llega;
               caido: la consola contesta, pero el servicio de paquetes de Android no (pm y cmd dan error)
  no_reinicia  true: «adb reboot» no hace nada
  oculta       {"-s": [paquetes]}  paquetes que faltan en las listas pedidas con esa opcion
  al_quitar    {paquete: {"pid": "999", "logcat": "...", "apaga": otro_paquete, "fallos": [...], "props": {...}}}  lo que pasa al quitarlo
  vuelven      [paquetes que reaparecen al reiniciar]
  selector     true: con dos lanzadores, HOME lo atiende el selector de Android
  procesos_de  {paquete: [nombres de sus procesos]}  cuando no se llaman como el paquete
  procesos_de_mas  [nombre | [uid, nombre]]  procesos de mas que salen en «ps»
  fijos        [nombres de procesos que Android mantiene siempre en marcha], ademas de los paquetes con "fijo": true
"""
import json
import os
import re
import shlex
import sys


def carga(ruta):
    with open(ruta, encoding='utf-8') as f:
        return json.load(f)


def guarda(ruta, e):
    with open(ruta, 'w', encoding='utf-8') as f:
        json.dump(e, f, ensure_ascii=False, indent=1)


def vivo(e, pkg):
    d = e['paquetes'].get(pkg)
    return bool(d and d['presente'] and d['activo'])


def uid_de(e, pkg):
    """El uid de un paquete: el que diga su ficha o uno propio segun su sitio en la lista."""
    d = e['paquetes'].get(pkg) or {}
    return d.get('uid') or 10000 + sorted(e['paquetes']).index(pkg)


def lista(e, t):
    op, filtro, salta = set(), '', False
    for x in t:
        if salta:
            salta = False
        elif x == '--user':
            salta = True
        elif x.startswith('-'):
            op.add(x)
        else:
            filtro = x
    out = []
    for pkg in sorted(e['paquetes']):
        d = e['paquetes'][pkg]
        if filtro not in pkg:
            continue
        if '-u' not in op and not d['presente']:
            continue
        if '-s' in op and not d['sistema']:
            continue
        if '-3' in op and d['sistema']:
            continue
        if '-e' in op and not (d['presente'] and d['activo']):
            continue
        if '-d' in op and d['activo']:
            continue
        if any(o in op and pkg in ps for o, ps in e.get('oculta', {}).items()):
            continue
        if '-f' in op:
            out.append('package:%s=%s' % (d['ruta'], pkg))
        elif '-i' in op:
            out.append('package:%s  installer=%s' % (pkg, d.get('instalador') or 'null'))
        elif '-U' in op:
            out.append('package:%s uid:%d' % (pkg, uid_de(e, pkg)))
        else:
            out.append('package:' + pkg)
    return '\n'.join(out)


def casa(e):
    """El componente que atiende HOME, como lo resolveria Android; None si no hay ninguno."""
    cand = [p for p in e['paquetes'] if e['paquetes'][p].get('home', 0) > 0 and vivo(e, p)]
    if e.get('selector') and len(cand) > 1:
        return 'android/com.android.internal.app.ResolverActivity'
    if cand:
        return max(cand, key=lambda p: (e['paquetes'][p]['home'], p)) + '/.MainActivity'
    if vivo(e, 'com.android.tv.settings'):
        return 'com.android.tv.settings/.system.FallbackHome'
    return None


def efectos(e, pkg):
    ef = e.get('al_quitar', {}).get(pkg)
    if not ef:
        return
    if 'pid' in ef:
        e['pid'] = ef['pid']
    if 'logcat' in ef:
        e['logcat'] = e.get('logcat', '') + ef['logcat']
    if 'apaga' in ef:
        e['paquetes'][ef['apaga']]['activo'] = False
    if 'fallos' in ef:
        e.setdefault('fallos', []).extend(ef['fallos'])
    if 'props' in ef:                                   # p. ej. sys.rescue_level: Android entra en su modo de rescate
        e['props'].update(ef['props'])
    for otro in ef.get('enciende', []):                 # EXTRA: algo que vuelve solo (el actualizador, la tienda)
        e['paquetes'][otro]['activo'] = True
        e['paquetes'][otro]['presente'] = True
    for otro, campos in ef.get('cambia', {}).items():   # EXTRA: otro paquete cambia (pasa a ser de sistema, otro lanzador...)
        e['paquetes'][otro].update(campos)


def apunta_sin_escribir(e, pkg, antes):
    if e.get('escritura_retrasada'):
        e.setdefault('sin_escribir', []).append({'pkg': pkg, 'antes': antes, 'cuando': e.get('reloj', 0)})


def vuelca(e):
    """EXTRA: lo cambiado hace 10 s o mas (del primer cambio sin escribir) queda escrito en disco."""
    pend = e.get('sin_escribir', [])
    if pend and e.get('reloj', 0) - pend[0]['cuando'] >= 10:
        e['sin_escribir'] = []


def una(e, t):
    """Una orden de la consola del aparato, ya partida en palabras."""
    for regla in e.get('falla_orden', []):               # EXTRA: una sola orden de dentro de «a; b; c» falla
        if regla['si'] in ' '.join(t) and regla.get('veces', 1) != 0:
            regla['veces'] = regla.get('veces', 1) - 1
            return 20, "cmd: Can't find service: package"
    if t[:1] == ['getprop']:
        if len(t) > 1:
            if t[1] == 'sys.boot_completed' and e.get('arrancando', 0) > 0:      # EXTRA: aun no ha acabado de arrancar
                e['arrancando'] -= 1
                return 0, ''
            return 0, e['props'].get(t[1], '')
        return 0, '\n'.join('[%s]: [%s]' % kv for kv in sorted(e['props'].items()))
    if t[:3] == ['pm', 'list', 'packages']:
        return 0, lista(e, t[3:])
    if t[:2] == ['pm', 'path']:
        d = e['paquetes'].get(t[-1])
        if not d or not d['presente']:
            return 1, ''
        return 0, '\n'.join('package:' + r for r in (d.get('apks') or [d['ruta']]))
    if t[:2] == ['pm', 'uninstall']:
        pkg = t[-1]
        d = e['paquetes'].get(pkg)
        if not d:
            return 1, 'Failure [not installed for 0]'
        if '--user' in t:
            if not d['presente']:
                return 1, 'Failure [not installed for 0]'
            if d.get('no_se_deja'):
                return 1, 'Failure [DELETE_FAILED_INTERNAL_ERROR]'
            d['presente'] = False
            d['activo'] = True                  # como en Android: al quitarlo para el usuario olvida si estaba desactivado
            efectos(e, pkg)
            return 0, 'Success'
        if not d['sistema']:
            if pkg in e.get('uninstall_falla', []):          # EXTRA
                return 1, 'Failure [DELETE_FAILED_INTERNAL_ERROR]'
            del e['paquetes'][pkg]
            efectos(e, pkg)
            return 0, 'Success'
        if d['ruta'].startswith('/data/'):
            d['ruta'] = d.get('ruta_fabrica') or '/system/app/%s/%s.apk' % (pkg, pkg)
            return 0, 'Success'
        return 1, 'Failure [DELETE_FAILED_INTERNAL_ERROR]'
    if t[:2] == ['pm', 'disable-user']:
        d = e['paquetes'].get(t[-1])
        if not d or d.get('no_se_desactiva'):
            return 1, 'Error: java.lang.SecurityException: Cannot disable a protected package'
        apunta_sin_escribir(e, t[-1], d['activo'])
        d['activo'] = False
        efectos(e, t[-1])
        return 0, 'Package %s new state: disabled-user' % t[-1]
    if t[:2] == ['pm', 'enable']:
        d = e['paquetes'].get(t[-1])
        if not d or d.get('no_se_activa'):
            return 1, 'Error: unknown package'
        apunta_sin_escribir(e, t[-1], d['activo'])
        d['activo'] = True
        return 0, 'Package %s new state: enabled' % t[-1]
    if t[:3] == ['cmd', 'package', 'install-existing'] or t[:2] == ['pm', 'install-existing']:
        d = e['paquetes'].get(t[-1])
        if not d or d.get('no_vuelve'):
            return 1, 'Error: package not found'
        d['presente'] = True               # como en Android: lo instala para el usuario, no cambia si esta activo
        return 0, 'Package %s installed for user: 0' % t[-1]
    if t[:3] == ['cmd', 'package', 'resolve-activity']:
        c = casa(e)
        if not c:
            return 0, 'No activity found'
        return 0, 'priority=0 preferredOrder=0 match=0x108000 specificIndex=-1 isDefault=true\n' + c
    if t[:3] == ['cmd', 'package', 'query-activities']:
        cat = t[t.index('-c') + 1]
        clave = {'android.intent.category.HOME': 'home', 'android.intent.category.LEANBACK_LAUNCHER': 'icono'}.get(cat)
        ps = [p for p in sorted(e['paquetes']) if clave and e['paquetes'][p].get(clave) and e['paquetes'][p]['presente']]
        return 0, '%d activities found:\n' % len(ps) + '\n'.join('  priority=0 preferredOrder=0\n  %s/.Main' % p for p in ps)
    if t[:1] == ['settings']:
        aj = e.setdefault('ajustes', {})
        if t[1] == 'get':
            return 0, str(aj.get(t[2], {}).get(t[3], 'null'))
        if t[1] == 'put':
            if t[3] in e.get('ajustes_que_fallan', []):
                return 1, 'Error: java.lang.SecurityException'
            aj.setdefault(t[2], {})[t[3]] = t[4]
            return 0, ''
        if t[1] == 'delete':
            aj.get(t[2], {}).pop(t[3], None)
            return 0, 'Deleted 1 rows'
        if t[1] == 'list':
            return 0, '\n'.join('%s=%s' % kv for kv in sorted(aj.get(t[2], {}).items()))
    if t[:2] == ['ime', 'list']:
        return 0, '\n'.join('%s/.Ime' % p for p in sorted(e['paquetes'])
                            if e['paquetes'][p].get('ime') and e['paquetes'][p]['presente']
                            and (e['paquetes'][p]['activo'] or not e.get('ime_como_android')))
    if t[:2] == ['dumpsys', 'webviewupdate']:
        return 0, 'Current WebView Update Service state\n  Current WebView package (name, version): (%s, 95.0)' % e.get('webview', '')
    if t[:2] == ['dumpsys', 'tv_input']:
        return 0, 'TvInputHardwareManager Info:\n  mHardwareInputIdMap: deviceId -> inputId\n' + \
            '\n'.join('    %d: %s' % (n, x) for n, x in enumerate(e.get('entradas', [])))
    if t[:3] == ['dumpsys', 'activity', 'processes']:
        fijos = [(1000, 'system'), (uid_de(e, 'com.android.systemui') if 'com.android.systemui' in e['paquetes'] else 10007,
                                    'com.android.systemui')]
        for p in sorted(e['paquetes']):
            if e['paquetes'][p].get('fijo') and vivo(e, p):
                fijos += [(uid_de(e, p), n) for n in e.get('procesos_de', {}).get(p, [p])]
        fijos += [(1000, n) for n in e.get('fijos', [])]
        return 0, 'ACTIVITY MANAGER RUNNING PROCESSES (dumpsys activity processes)\n' + \
            '\n'.join('  *PERS* UID %d ProcessRecord{abc%d %d:%s/%d}' % (u, i, 3000 + i, n, u) for i, (u, n) in enumerate(fijos))
    if t[:2] == ['dumpsys', 'window']:
        return 0, '  mCurrentFocus=Window{abc u0 %s}' % (casa(e) or 'nada')
    if t[:2] == ['cat', '/proc/sys/kernel/random/boot_id']:
        return 0, 'arranque-%s' % e.get('arranque', 0)
    if t[:2] == ['cat', '/proc/meminfo']:
        vivos = len([1 for p in e['paquetes'] if vivo(e, p)])
        return 0, 'MemTotal:        2000000 kB\nMemFree:          100000 kB\nMemAvailable:    %d kB\nCached: 1 kB' % (1500000 - vivos * 9000)
    if t[:2] == ['df', '-k']:
        return 0, 'Filesystem     1K-blocks    Used Available Use% Mounted on\n/dev/block/data  5000000 3000000   2000000  60% /data'
    if t[:1] == ['ps'] and '-o' in t:
        filas = [(0, 'init'), (1000, 'system_server')]
        for p in sorted(e['paquetes']):
            if vivo(e, p) and p not in e.get('sin_proceso', []):
                filas += [(uid_de(e, p), n) for n in e.get('procesos_de', {}).get(p, [p])]
        filas += [tuple(x) if isinstance(x, list) else (99999, x) for x in e.get('procesos_de_mas', [])]
        if t[t.index('-o') + 1] == 'NAME':
            return 0, 'NAME\n' + '\n'.join(n for u, n in filas)
        return 0, '  UID NAME\n' + '\n'.join('%5d %s' % f for f in filas)
    if t[:1] == ['ps']:
        vivos = [p for p in sorted(e['paquetes']) if vivo(e, p)]
        return 0, 'USER PID PPID VSZ RSS WCHAN ADDR S NAME\nroot 1 0 1 1 0 0 S init\n' + \
            '\n'.join('u0_a%d %d 1 1 1 0 0 S %s' % (n, 100 + n, p) for n, p in enumerate(vivos))
    if t[:2] == ['input', 'keyevent']:
        return 0, ''
    if t[:2] == ['am', 'get-current-user']:
        return 0, str(e.get('usuario', 0))
    if t[:2] == ['pidof', 'system_server']:
        if e.get('pid_cambia'):                              # EXTRA: Android reiniciandose por dentro una y otra vez
            e['pid'] = str(int(e.get('pid', '1234')) + 1)
        return 0, str(e.get('pid', '1234'))
    if t[:1] == ['logcat']:
        return 0, e.get('logcat', '')
    return 127, '/system/bin/sh: orden que el adb falso no entiende: ' + ' '.join(t)


def consola(e, orden, caido=False):
    """Lo que haria la consola del aparato con «a; b; c» (lo que va tras una tuberia no se mira)."""
    lex = shlex.shlex(orden, posix=True, punctuation_chars=';|')
    lex.whitespace_split = True
    ordenes, actual = [], []
    for palabra in lex:
        if palabra == ';':
            ordenes.append(actual)
            actual = []
        else:
            actual.append(palabra)
    ordenes.append(actual)
    rc, salida, variables = 0, [], {}
    for t in ordenes:
        if '|' in t:
            t = t[:t.index('|')]
        if not t:
            continue
        m = re.fullmatch(r'(\w+)=\$\?', t[0]) if len(t) == 1 else None
        if m:
            variables[m.group(1)] = str(rc)
            rc = 0
        elif t[0] == 'echo':
            texto = ' '.join(t[1:]).replace('$?', str(rc))
            for nombre, valor in variables.items():
                texto = texto.replace('$' + nombre, valor)
            salida.append(texto)
            rc = 0
        elif caido and t[0] in ('pm', 'cmd', 'settings', 'dumpsys', 'am', 'ime'):
            rc = 20
            salida.append("cmd: Can't find service: package")
        else:
            rc, out = una(e, t)
            salida.append(out)
    return rc, '\n'.join(salida)


def corre(args, ruta, log=None):
    """Como el programa adb: devuelve (codigo, salida, errores)."""
    args = list(args)
    if log:
        with open(log, 'a', encoding='utf-8') as f:
            f.write(' '.join(args) + '\n')
    e = carga(ruta)
    if args[:1] == ['-s']:
        args = args[2:]
    rc, out, err = 0, '', ''
    vuelca(e)
    sueltos = [a for a in args[1:] if not a.startswith('-')]
    if args[:1] == ['devices']:
        lineas = e.get('aparatos', ['FALSO123               device product:oneday model:MIBOX4 device:oneday'])
        if e.get('tras_reinicio'):                  # 'offline' | 'unauthorized' tras un reinicio
            lineas = [re.sub(r'\bdevice\b', e['tras_reinicio'], l, count=1) for l in lineas]
        if e.get('colgado'):                        # la conexion de antes del reinicio, colgada
            lineas = [l.replace(' device ', ' offline ', 1) for l in lineas]
        elif e.get('suelto') or e.get('desconectado'):      # por red, hasta el siguiente «connect» que salga bien
            lineas = []
        out = 'List of devices attached\n%s\n' % '\n'.join(lineas)
    elif args[:1] == ['shell'] and (e.get('colgado') or e.get('suelto')):
        return 1, '', 'error: device offline\n'
    elif args[:1] == ['shell']:
        orden = ' '.join(args[1:])
        if e.get('tras_reinicio'):
            guarda(ruta, e)
            return 1, '', 'error: device %s\n' % e['tras_reinicio']
        if e.get('desconectado'):
            return 1, '', "adb: device 'x' not found\n"
        if e.get('reiniciando', 0) > 0:
            e['reiniciando'] -= 1
            guarda(ruta, e)
            return 1, '', 'error: device offline\n'
        regla = next((f for f in e.get('fallos', []) if f['si'] in orden and f.get('veces', 1) != 0), None)
        if regla and regla.get('salta', 0) > 0:              # las primeras van bien
            regla['salta'] -= 1
            regla = None
        como = regla.get('como', 'mudo') if regla else ''
        if regla:
            regla['veces'] = regla.get('veces', 1) - 1
        if como in ('mudo', 'error'):
            rc, err = 1, ('error: closed\n' if como == 'error' else '')
        else:
            rc, out = consola(e, orden, caido=(como == 'caido'))
            if como == 'pierde':
                rc, out = 255, ''
        guarda(ruta, e)
    elif args[:1] == ['pull']:
        if e.get('pull_falla'):
            return 1, '', 'adb: error: failed to stat remote object\n'
        if any(x in args[1] for x in e.get('pull_falla_en', [])):     # un trozo que no baja (puede quedar a medias)
            if e.get('pull_deja_trozo'):
                with open(args[2], 'w') as f:
                    f.write('apk a med')
            return 1, '', 'adb: error: failed to copy: connection reset\n'
        with open(args[2], 'w') as f:
            f.write('' if e.get('pull_vacio') else 'apk de mentira de ' + args[1])
        out = '1 file pulled'
    elif args[:1] in (['install'], ['install-multiple']):
        pkg = os.path.basename(os.path.dirname(sueltos[0]))
        if e.get('install_no_instala'):             # contesta que si y no instala nada
            return 0, 'Success\n', ''
        if args[0] == 'install' and len(sueltos) != 1:
            return 1, '', 'adb: install requires exactly one apk\n'      # como el adb de verdad
        if len(sueltos) < len(e.get('trozos_de', {}).get(pkg, [1])):
            return 1, 'Failure [INSTALL_FAILED_MISSING_SPLIT]\n', ''
        e['paquetes'][pkg] = {'ruta': '/data/app/%s-1/base.apk' % pkg, 'sistema': False, 'presente': True, 'activo': True,
                              'instalador': ''}
        guarda(ruta, e)
        out = 'Success'
    elif args[:1] == ['connect']:
        if e.get('desconectado') and e.get('reiniciando', 0) > 0:      # aun arrancando
            e['reiniciando'] -= 1
            guarda(ruta, e)
            return 1, "failed to connect to '%s': Connection refused\n" % args[1], ''
        if e.get('colgado'):
            out = 'already connected to ' + args[1]
        else:
            e['suelto'] = e['desconectado'] = False
            guarda(ruta, e)
            out = 'connected to ' + args[1]
    elif args[:1] == ['disconnect']:
        if e.get('colgado'):
            e['colgado'], e['suelto'] = False, True
            guarda(ruta, e)
        out = 'disconnected ' + ' '.join(args[1:])
    elif args[:1] == ['reboot'] and e.get('no_reinicia'):
        pass
    elif args[:1] == ['reboot']:
        for c in reversed(e.get('sin_escribir', [])):        # lo que Android aun no habia escrito en disco se pierde
            if c['pkg'] in e['paquetes']:
                e['paquetes'][c['pkg']]['activo'] = c['antes']
        e['sin_escribir'] = []
        if e.get('al_reiniciar'):                            # 'offline' | 'unauthorized': adb no vuelve bien
            e['tras_reinicio'] = e['al_reiniciar']
        if e.get('por_red'):                                 # la conexion por red se pierde al reiniciar
            e['desconectado'] = True
        e['arrancando'] = e.get('arranque_lento', 0)
        e['reiniciando'] = e.get('tarda', 2)
        e['colgado'] = bool(e.get('se_cuelga'))
        e['arranque'] = e.get('arranque', 0) + 1
        e['logcat'] = e.get('logcat_tras_reinicio', '')
        e['pid'] = str(int(e.get('pid', '1234')) + 1)
        for pkg in e.get('vuelven', []):
            e['paquetes'][pkg]['presente'] = True
            e['paquetes'][pkg]['activo'] = True
        guarda(ruta, e)
    else:
        rc, err = 1, 'adb falso: no entiendo ' + ' '.join(args)
    return rc, out + ('\n' if out and not out.endswith('\n') else ''), err


def main():
    rc, out, err = corre(sys.argv[1:], os.environ['ADB_FALSO_ESTADO'], os.environ.get('ADB_FALSO_LOG'))
    sys.stdout.write(out)
    sys.stderr.write(err)
    return rc


if __name__ == '__main__':
    sys.exit(main())
