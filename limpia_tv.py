#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Limpieza de un Android TV por ADB, sin root: quita lo que sobra segun un perfil y guarda con que deshacerlo.

  python3 limpia_tv.py conecta [IP]              conecta por red (o usa lo que haya por USB) y dice que aparato es
  python3 limpia_tv.py estado                    que hay instalado, memoria y disco
  python3 limpia_tv.py plan     --perfil mibox   lee el aparato y ensena que haria; no toca nada
  python3 limpia_tv.py aplica   --perfil mibox   guarda una copia del estado y aplica el plan
  python3 limpia_tv.py comprueba [--reinicia]    que sigue arrancando, con su lanzador, su teclado y sus apps
  python3 limpia_tv.py deshace  [COPIA]          deja paquetes y ajustes como estaban antes de limpiar

Lo de sistema, y lo de fabrica que llego por la tienda, se desactiva para el usuario («pm disable-user --user 0»,
el metodo de las listas publicas: no borra nada y se repone con «pm enable» o desde Ajustes > Apps de la tele); lo
instalado a mano, solo en los perfiles que lo piden, se desinstala del todo, guardando antes su APK. Lo de fabrica
que no esta en las listas se deja como esta.
Las listas (listas/paquetes.json) salen de los repositorios publicos de limpieza de Android TV; ver LIMPIEZA.md.
Codigo de salida: 0 bien; 1 no se ha hecho, se ha parado o algo esta mal; 3 aplicado, pero con cosas sin hacer.
"""
import argparse
import datetime
import fnmatch
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import textwrap
import time

AQUI = os.path.dirname(os.path.abspath(__file__))


def busca_adb():
    """adb: el que diga la variable ADB, el de herramientas/ o el que haya instalado en el ordenador."""
    suyo = os.path.join(AQUI, 'herramientas', 'platform-tools', 'adb.exe' if os.name == 'nt' else 'adb')
    return os.environ.get('ADB') or (suyo if os.path.isfile(suyo) else shutil.which('adb') or suyo)


ADB = busca_adb()
COPIAS = os.environ.get('LIMPIA_COPIAS') or os.path.join(AQUI, 'copias')
LISTA = os.environ.get('LIMPIA_LISTA') or os.path.join(AQUI, 'listas', 'paquetes.json')
PERFILES = os.path.join(AQUI, 'perfiles')
SERIE = None
REGISTRO = None               # fichero de la copia donde se apunta tambien lo que se va diciendo
PARAR = []                    # senales recibidas a mitad de una limpieza: se acaba el paso y se para

NOMBRE_OK = re.compile(r'[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)*')
VALOR_OK = re.compile(r'[A-Za-z0-9_.,:/+\-]+')
CLAVE_OK = re.compile(r'[A-Za-z0-9_.]+')
PERFIL_OK = re.compile(r'[A-Za-z0-9_-]+')
COMPONENTE = re.compile(r'[A-Za-z0-9_.]+/[A-Za-z0-9_.$]+')

# Lo que no se quita nunca, digan lo que digan la lista y el perfil: sin esto el aparato no arranca, no se maneja,
# se queda sin red o no se puede volver atras. (com.android.location.fused: quitarlo deja el arranque en bucle;
# com.google.android.tungsten.setupwraith: suele ser el dueno de la Wi-Fi guardada, y al quitarlo Android la borra.)
PROTEGIDOS = [
    'android', 'com.android.systemui', 'com.android.shell', 'com.android.settings', 'com.android.tv.settings',
    'com.android.providers.media.module', 'com.google.android.providers.media.module',
    'com.android.externalstorage', 'com.android.bluetooth', 'com.android.inputdevices',
    'com.android.location.fused', 'com.android.keychain', 'com.android.certinstaller',
    'com.android.packageinstaller', 'com.google.android.packageinstaller',
    'com.android.permissioncontroller', 'com.google.android.permissioncontroller',
    'com.android.ext.services', 'com.google.android.ext.services',
    'com.android.ext.shared', 'com.google.android.ext.shared',
    'com.android.networkstack*', 'com.google.android.networkstack*',
    'com.android.connectivity.resources', 'com.google.android.connectivity.resources',
    'com.android.captiveportallogin', 'com.google.android.captiveportallogin',
    'com.android.wifi*', 'com.google.android.wifi*',
    'com.android.modulemetadata', 'com.google.android.modulemetadata',
    'com.android.sdksandbox', 'com.google.android.sdksandbox',
    'com.android.defcontainer', 'com.android.proxyhandler', 'com.android.pacprocessor', 'com.android.vpndialogs',
    'com.android.documentsui', 'com.google.android.documentsui',
    'com.android.webview', 'com.google.android.webview',
    'com.google.android.gms', 'com.google.android.gsf', 'com.google.android.tungsten.setupwraith',
    'com.droidlogic*', 'com.mediatek.tvinput', 'com.mediatek.tis', 'mitv.service',
]
# De com.android.providers.* solo estos cuatro se pueden llegar a quitar; el resto guarda ajustes, medios o canales.
PROVEEDORES_QUITABLES = ('com.android.providers.calendar', 'com.android.providers.contacts',
                         'com.android.providers.userdictionary', 'com.android.providers.blockednumber')
# Ajustes que un perfil no puede tocar: cierran la puerta por la que se entra o dejan el aparato sin manejo.
AJUSTES_PROHIBIDOS = ('adb_enabled', 'adb_wifi_enabled', 'development_settings_enabled', 'bluetooth_on', 'wifi_on',
                      'airplane_mode_on', 'device_provisioned', 'user_setup_complete', 'tv_user_setup_complete',
                      'default_input_method', 'enabled_input_methods')

ACCION = {'remove': 'quitar', 'keep': 'dejar', 'protect': 'proteger',
          'quitar': 'quitar', 'dejar': 'dejar', 'proteger': 'proteger'}
RIESGO = {'low': 'bajo', 'bajo': 'bajo', 'medium': 'medio', 'medio': 'medio', 'high': 'alto',
          'alto': 'alto'}     # cualquier otra palabra, o ninguna, cuenta como alto
HECHAS = ('quitada', 'desactivada')
FIN = '; _r=$?; echo; echo FIN:$_r'
PAUSA_DISCO = 15              # Android guarda en disco el estado de los paquetes con 10 s de retraso
# procesos sin los que el aparato no se maneja: si uno se cae al quitar algo, se repone y se para
VITALES = ['com.android.systemui', 'com.android.tv.settings', 'system_server', 'surfaceflinger', 'zygote', 'zygote64']
ANCHO_TEXTO = 110             # a lo ancho, lo que se dice de cada paquete en el plan; lo que no cabe sigue debajo


class Fallo(Exception):
    pass


def di(*trozos):
    """print que no tumba el trabajo si quien lee la salida se ha ido (| head)."""
    if REGISTRO:
        try:
            REGISTRO.write(' '.join(str(t) for t in trozos) + '\n')
            REGISTRO.flush()
        except (OSError, ValueError):
            pass
    try:
        print(*trozos)
        sys.stdout.flush()
    except (BrokenPipeError, OSError):
        try:
            sys.stdout = open(os.devnull, 'w')
        except OSError:
            pass


def _pide_parar(numero, marco):
    PARAR.append(numero)


def ahora():
    return datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')


# ---------------------------------------------------------------- adb

def adb(*args, tiempo=90, serie=True, junto=True):
    orden = [ADB]
    if serie and SERIE:
        orden += ['-s', SERIE]
    orden += list(args)
    try:
        p = subprocess.run(orden, capture_output=True, text=True, errors='replace', timeout=tiempo)
    except subprocess.TimeoutExpired:
        return 124, ''
    except OSError as e:                              # no esta, no se deja abrir o es para otro tipo de ordenador
        raise Fallo('No encuentro adb en %s, o no se puede abrir (%s). Son las «platform-tools» de Google: ver LIMPIEZA.md '
                    '(o di donde esta con la variable ADB)' % (ADB, e.strerror or type(e).__name__))
    return p.returncode, (p.stdout + (p.stderr if junto else '')).replace('\r', '')


def sh(orden, tiempo=90):
    """Una orden en el aparato. Lo que conteste no se da por bueno: despues se mira como ha quedado."""
    rc, out = adb('shell', orden, tiempo=tiempo)
    return rc, out.strip()


def lee(orden, tiempo=90):
    """Una lectura del aparato que sabe si ha llegado entera: (codigo de salida alli, o None si se corto; texto)."""
    rc, out = adb('shell', orden + FIN, tiempo=tiempo, junto=False)
    m = re.search(r'(^|\n)FIN:(\d+)\s*$', out)
    if not m:
        return None, out.strip()
    return int(m.group(2)), out[:m.start()].strip()


def aparatos():
    rc, out = adb('devices', '-l', serie=False)
    res = []
    for linea in out.splitlines():
        t = linea.split()
        if len(t) >= 2 and t[1] in ('device', 'unauthorized', 'offline', 'authorizing', 'connecting', 'recovery'):
            res.append({'serie': t[0], 'estado': t[1], 'extra': ' '.join(t[2:])})
    return res


def elige(pedido=None):
    """Deja en SERIE el aparato con el que se trabaja."""
    global SERIE
    lista = aparatos()
    if pedido:
        lista = [a for a in lista if a['serie'] == pedido or a['serie'].split(':')[0] == pedido]
    listos = [a for a in lista if a['estado'] == 'device']
    if len(listos) == 1:
        SERIE = listos[0]['serie']
        return SERIE
    if len(listos) > 1:
        raise Fallo('Hay varios aparatos (%s): elige uno con --aparato' % ', '.join(a['serie'] for a in listos))
    if not lista:
        raise Fallo('No hay ningun aparato conectado. Prueba: python3 limpia_tv.py conecta IP')
    if any(a['estado'] == 'unauthorized' for a in lista):
        raise Fallo('El aparato espera permiso: acepta en la tele «¿Permitir depuracion USB?» '
                    '(marca «Permitir siempre desde este ordenador») y repite.')
    raise Fallo('El aparato %s esta «%s»' % (lista[0]['serie'], lista[0]['estado']))


# ---------------------------------------------------------------- lectura del aparato

PROPS = ['ro.product.brand', 'ro.product.manufacturer', 'ro.product.model', 'ro.product.device', 'ro.product.name',
         'ro.build.version.release', 'ro.build.version.sdk', 'ro.build.display.id', 'ro.build.fingerprint',
         'ro.serialno', 'ro.boot.serialno', 'ro.hardware', 'ro.build.characteristics',
         'ro.build.version.security_patch']


def info():
    rc, out = lee('getprop')
    if rc != 0:
        raise Fallo('El aparato no ha contestado entero a «getprop»: no sigo a ciegas.')
    d = {}
    for linea in out.splitlines():
        m = re.match(r'\[(.+?)\]: \[(.*)\]$', linea)
        if m and m.group(1) in PROPS:
            d[m.group(1)] = m.group(2)
    return d


def serie_de(inf):
    return inf.get('ro.serialno') or inf.get('ro.boot.serialno') or ''


def sdk(inf):
    try:
        return int(inf.get('ro.build.version.sdk', '0'))
    except ValueError:
        return 0


def _lista(opciones):
    rc, out = lee('pm list packages --user 0 ' + opciones)
    if rc != 0:
        raise Fallo('La lista de paquetes (%s) no ha llegado entera: no sigo.' % (opciones.strip() or 'presentes'))
    return [l[8:].strip() for l in out.splitlines() if l.startswith('package:')]


def paquetes():
    """Paquete -> datos, de todo lo que hay en el aparato (tambien lo ya quitado para el usuario 0)."""
    todos = {}
    for linea in _lista('-f -u'):
        ruta, _, pkg = linea.rpartition('=')
        if NOMBRE_OK.fullmatch(pkg):
            todos[pkg] = {'ruta': ruta, 'instalador': ''}
    de_sistema, de_fuera, presentes, activos, parados = [set(p for p in _lista(o) if NOMBRE_OK.fullmatch(p))
                                                         for o in ('-s -u', '-3 -u', '', '-e', '-d')]
    sueltos = sorted(p for p in (de_sistema | de_fuera | presentes | activos | parados) if p not in todos)
    sueltos += sorted(p for p in todos if (p in de_sistema) == (p in de_fuera))     # ni de fabrica ni de fuera, o las dos
    sueltos += sorted(p for p in presentes if (p in activos) == (p in parados))     # ni activo ni desactivado, o las dos
    sueltos += sorted((activos | parados) - presentes)
    if 'android' not in de_sistema or 'android' not in presentes or sueltos:
        raise Fallo('Las listas de paquetes del aparato no cuadran entre si (%s): no sigo.'
                    % (', '.join(sueltos[:5]) or 'falta «android»'))
    for pkg, d in todos.items():
        # lo que no vive en /data es de fabrica aunque la lista de sistema no lo traiga: nunca «instalado a mano»
        d['sistema'] = pkg in de_sistema or not d['ruta'].startswith('/data/')
        d['presente'] = pkg in presentes
        d['activo'] = pkg in activos
        d['actualizado'] = bool(pkg in de_sistema and d['ruta'].startswith('/data/'))
    for linea in _lista('-i'):
        t = linea.split()
        if t and t[0] in todos and len(t) > 1 and t[1].startswith('installer='):
            ins = t[1][10:]
            todos[t[0]]['instalador'] = '' if ins == 'null' else ins
    return todos


def paquetes_firme(intentos=4, pausa=5):
    """Como paquetes, pero insiste: una lectura que se pierde por la red no tira por tierra lo ya hecho o mirado."""
    for n in range(intentos):
        try:
            return paquetes()
        except Fallo:
            if n + 1 == intentos:
                raise
            time.sleep(pausa)


def insiste(leer):
    """Una lectura que da None si no llega: se intenta dos veces."""
    v = leer()
    return leer() if v is None else v


def estado_de(pkg):
    """Como esta ahora un paquete para el usuario 0: 'presente', 'desactivado', 'ausente' (sigue en el aparato,
    quitado para el usuario), 'fuera' (ni rastro) o None si no se pudo leer."""
    rc, out = lee('pm list packages --user 0 -u %s; echo "@@$?"; pm list packages --user 0 %s; echo "@@$?"; '
                  'pm list packages --user 0 -d %s' % (pkg, pkg, pkg))
    trozos = re.split(r'^@@(\d+)$', out, flags=re.M)          # [lista, codigo, lista, codigo, lista]
    if rc != 0 or len(trozos) != 5 or trozos[1] != '0' or trozos[3] != '0':
        return None
    esta = [('package:' + pkg) in [l.strip() for l in t.splitlines()] for t in trozos[0::2]]
    if not esta[0]:
        return 'fuera'
    if not esta[1]:
        return 'ausente'
    return 'desactivado' if esta[2] else 'presente'


def estado_firme(pkg, intentos=6, pausa=5):
    """Como estado_de, pero insiste un rato si el aparato no se deja leer (Android reiniciandose por dentro)."""
    for n in range(intentos):
        como = estado_de(pkg)
        if como is not None:
            return como
        time.sleep(pausa)
    return None


def _componentes(out):
    return [t for t in out.split() if COMPONENTE.fullmatch(t)]


def lanzador():
    """El componente que atiende el boton de inicio ('paquete/Clase'); '' si no hay ninguno; None si no se pudo leer."""
    rc, out = lee('cmd package resolve-activity --brief -a android.intent.action.MAIN '
                  '-c android.intent.category.HOME')
    if rc != 0:
        return None
    comp = _componentes(out)
    if comp:
        return comp[-1]
    return '' if 'No activity found' in out else None


def lanzador_firme(intentos=4, pausa=5):
    for n in range(intentos):
        lz = lanzador()
        if lz is not None:
            return lz
        time.sleep(pausa)
    return None


def paquete_de(comp):
    return comp.split('/')[0] if comp else ''


def lanzador_claro(comp):
    """Hay un lanzador de verdad: ni el selector de Android ni la pantalla vacia de los ajustes (FallbackHome)."""
    return bool(comp) and paquete_de(comp) != 'android' and not comp.endswith('FallbackHome')


def lanzadores():
    rc, out = lee('cmd package query-activities --brief -a android.intent.action.MAIN '
                  '-c android.intent.category.HOME')
    return sorted(set(c.split('/')[0] for c in _componentes(out)))


def con_icono():
    """Paquetes con icono en el lanzador de la tele (o en uno de movil). None si no se pudo leer."""
    res = set()
    for cat in ('android.intent.category.LEANBACK_LAUNCHER', 'android.intent.category.LAUNCHER'):
        rc, out = lee('cmd package query-activities --brief -a android.intent.action.MAIN -c ' + cat)
        if rc != 0:
            return None
        res.update(c.split('/')[0] for c in _componentes(out))
    return res


def teclado():
    """El paquete del teclado por defecto; '' si no hay; None si no se pudo leer."""
    rc, out = lee('settings get secure default_input_method')
    if rc != 0:
        return None
    return out.split('/')[0] if '/' in out else ''


def teclados():
    rc, out = lee('ime list -s -a')
    if rc != 0:
        return None
    return sorted(set(c.split('/')[0] for c in _componentes(out)))


def webview():
    rc, out = lee('dumpsys webviewupdate')
    if rc != 0:
        return None
    m = re.search(r'Current WebView package \(name, version\): \(([A-Za-z0-9_.]+),', out)
    return m.group(1) if m else ''


def entradas_tv():
    """Paquetes que dan las entradas fisicas de la tele (HDMI, antena): sin ellos no se ven. None si no se leyo."""
    rc, out = lee('dumpsys tv_input')
    if rc != 0:
        return None
    return sorted(set(re.findall(r'([A-Za-z0-9_.]+)/[A-Za-z0-9_.$]+/HW\d+', out)))


def accesibilidad():
    """Paquetes con un servicio de accesibilidad encendido, como un lector de pantalla. None si no se leyo."""
    rc, out = lee('settings get secure enabled_accessibility_services')
    if rc != 0:
        return None
    return sorted(set(paquete_de(c) for c in out.split(':') if '/' in c))


def usuario():
    rc, out = lee('am get-current-user')
    return int(out) if rc == 0 and out.strip().isdigit() else None


def pid_sistema():
    """El proceso del sistema (system_server): si cambia, Android se ha reiniciado por dentro. None si no se lee."""
    rc, out = lee('pidof system_server', tiempo=20)
    return out.split()[0] if rc == 0 and out.split() and out.split()[0].isdigit() else None


CAIDA_APP = re.compile(r'^(\d\d-\d\d \d\d:\d\d:\d\d\.\d+).*AndroidRuntime: Process: ([A-Za-z0-9_.:]+)', re.M)
CAIDA_SIS = re.compile(r'^(\d\d-\d\d \d\d:\d\d:\d\d\.\d+).*FATAL EXCEPTION IN SYSTEM PROCESS', re.M)
CAIDA_NAT = re.compile(r'^(\d\d-\d\d \d\d:\d\d:\d\d\.\d+).*>>> (\S+) <<<', re.M)


def caidas():
    """Lo que se ha caido segun el registro del aparato: [(cuando, 'app'|'sistema'|'nativa', nombre)]. None si no se lee."""
    rc, out = lee('logcat -b crash -d -v threadtime -t 400', tiempo=40)
    if rc != 0:
        return None
    res = [(m.group(1), 'app', m.group(2)) for m in CAIDA_APP.finditer(out)]
    res += [(m.group(1), 'sistema', 'system_server') for m in CAIDA_SIS.finditer(out)]
    res += [(m.group(1), 'nativa', os.path.basename(m.group(2))) for m in CAIDA_NAT.finditer(out)]
    return sorted(set(res))


def arranque_id():
    """Cambia en cada arranque del aparato: sirve para saber si de verdad se ha reiniciado. None si no se lee."""
    rc, out = lee('cat /proc/sys/kernel/random/boot_id', tiempo=15)
    return out.strip() if rc == 0 and out.strip() else None


def rescate():
    """Senales de que Android ha entrado en su modo de rescate (el paso anterior a borrarlo todo). None si no se lee."""
    rc, out = lee('getprop')
    if rc != 0:
        return None
    vistas = re.findall(r'^\[(sys\.(?:rescue_level|max_rescue_level_attempted|attempting_reboot|'
                        r'attempting_factory_reset))\]: \[(.*)\]$', out, re.M)
    return sorted('%s=%s' % kv for kv in vistas if kv[1] not in ('', '0', 'false'))


def procesos():
    """Los procesos en marcha: [(uid, nombre)], con uid None si esa columna no es un numero. None si no se leyo."""
    rc, out = lee('ps -A -o UID,NAME')
    if rc != 0:
        return None
    res = []
    for linea in out.splitlines()[1:]:
        t = linea.split(None, 1)
        if len(t) == 2:
            res.append((int(t[0]) if t[0].isdigit() else None, t[1].strip()))
    return res


def uids():
    """Paquete -> uid (el usuario de Android con el que corren sus procesos). None si no se pudo leer."""
    rc, out = lee('pm list packages --user 0 -U -u')
    if rc != 0:
        return None
    return dict((m.group(1), int(m.group(2))) for m in re.finditer(r'^package:(\S+) uid:(\d+)\s*$', out, re.M))


def persistentes():
    """Los procesos que Android mantiene siempre en marcha: si uno se cae cinco veces en medio minuto, Android
    entra en su modo de rescate. None si no se pudo leer (alguno hay siempre: ninguno es que no se ha entendido)."""
    rc, out = lee('dumpsys activity processes', tiempo=60)
    if rc != 0:
        return None
    return sorted(set(re.findall(r'\*PERS\* UID \d+ ProcessRecord\{\S+ \d+:([^/\s]+)/', out))) or None


def graves_de(cuenta, vitales, fijos, fuera, minimo=1, otros=3):
    """De {proceso: caidas}, los que son para parar: lo que mantiene el aparato en pie (lo de `vitales`, los
    procesos fijos de Android y los paquetes protegidos) con `minimo` caidas, o con una si es de VITALES; y
    cualquier otro proceso que no sea de lo quitado (`fuera`) y lleve `otros`."""
    graves = []
    for nombre, veces in sorted(cuenta.items()):
        base = nombre.split(':')[0]
        if nombre in VITALES:
            pide = 1
        elif base in vitales or nombre in fijos or base in fijos or protegido(base):
            pide = minimo
        elif base in fuera:
            continue
        else:
            pide = otros
        if veces >= pide:
            graves.append(nombre)
    return graves


def recursos():
    r = {}
    rc, out = lee('cat /proc/meminfo')
    mem = dict((m.group(1), int(m.group(2))) for m in re.finditer(r'^(\w+):\s+(\d+) kB', out, re.M))
    if mem.get('MemTotal'):
        r['ram_total_mb'] = mem['MemTotal'] // 1024
        libre = mem.get('MemAvailable')
        if libre is None:
            libre = mem.get('MemFree', 0) + mem.get('Cached', 0)
        r['ram_libre_mb'] = libre // 1024
    rc, out = lee('df -k /data')
    for linea in out.splitlines():
        t = linea.split()
        if len(t) >= 4 and t[1].isdigit() and t[3].isdigit():
            r['datos_total_mb'] = int(t[1]) // 1024
            r['datos_libre_mb'] = int(t[3]) // 1024
    rc, out = lee('ps -A')
    lineas = [l for l in out.splitlines()[1:] if l.strip()]
    if lineas:
        r['procesos'] = len(lineas)
        r['procesos_apps'] = len([l for l in lineas if re.match(r'^u\d+_a\d+\s', l)])
    return r


def lee_estado():
    inf = info()
    return {'info': inf, 'sdk': sdk(inf), 'paquetes': paquetes(), 'lanzador': lanzador_firme(2, 3),
            'lanzadores': lanzadores(), 'teclado': teclado(), 'teclados': teclados(), 'webview': webview(),
            'entradas_tv': entradas_tv(), 'accesibilidad': accesibilidad(), 'usuario': usuario(),
            'iconos': sorted(con_icono() or []), 'recursos': recursos(), 'cuando': ahora()}


def ilegible(estado):
    """Lo que no se ha podido leer y hace falta para decidir sin riesgo."""
    faltan = [k for k in ('lanzador', 'teclado', 'teclados', 'webview', 'entradas_tv', 'accesibilidad', 'usuario')
              if estado.get(k) is None]
    if not serie_de(estado['info']):
        faltan.append('numero de serie')
    if not estado['sdk']:
        faltan.append('version de Android')
    return faltan


# ---------------------------------------------------------------- listas, perfiles y plan

def carga_json(ruta):
    try:
        with open(ruta, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise Fallo('No se puede leer %s: %s' % (ruta, e))


def carga_lista(columna):
    """Paquete -> ficha ya revisada (accion para esta columna, riesgo, orden...). Una lista rara no se usa a medias.
    De cada paquete se puede decir una nota fija («nota»), lo que pasa al quitarlo («si_quita») y por que o con que
    coste se queda («si_queda»); cualquiera de las tres puede ser distinta en un perfil (p. ej. «si_queda_mibox»)."""
    if not os.path.isfile(LISTA):
        raise Fallo('Falta la lista de paquetes: %s' % LISTA)
    datos = carga_json(LISTA)
    fichas = datos.get('paquetes') if isinstance(datos, dict) else None
    if not isinstance(fichas, dict) or not fichas:
        raise Fallo('%s no tiene la forma {"paquetes": {paquete: ficha}}' % LISTA)
    lista, con_columna = {}, 0
    for pkg, f in fichas.items():
        if not isinstance(f, dict):
            raise Fallo('Ficha mal escrita en la lista: %s' % pkg)
        if not NOMBRE_OK.fullmatch(str(pkg)):
            continue
        accion = str(f.get(columna, 'dejar')).strip().lower()
        if accion not in ACCION:
            raise Fallo('La lista dice «%s» para %s (%s): solo vale quitar, dejar o proteger' % (accion, pkg, columna))
        try:
            orden = int(f.get('orden', 50))
        except (TypeError, ValueError):
            raise Fallo('La lista trae un «orden» que no es un numero en %s' % pkg)
        con_columna += columna in f
        riesgo = f.get('riesgo_' + columna, f.get('riesgo', ''))       # puede ser distinto segun el aparato
        lista[pkg] = {'accion': ACCION[accion], 'riesgo': RIESGO.get(str(riesgo).strip().lower(), 'alto'),
                      'orden': orden, 'que': str(f.get('que') or ''), 'grupo': str(f.get('grupo') or ''),
                      'aunque_instalada': f.get('aunque_instalada') is True}
        for clave in ('nota', 'si_quita', 'si_queda'):
            lista[pkg][clave] = str(f.get('%s_%s' % (clave, columna), f.get(clave)) or '')
    if not con_columna:
        raise Fallo('Ninguna ficha de la lista tiene la columna «%s»' % columna)
    return lista


def _lista_de_textos(perfil, clave, nombres=True):
    v = perfil[clave]
    if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
        raise Fallo('Perfil %s: «%s» tiene que ser una lista de textos' % (perfil['nombre'], clave))
    if nombres and not all(NOMBRE_OK.fullmatch(x) for x in v):
        raise Fallo('Perfil %s: «%s» lleva nombres de paquete enteros, sin comodines' % (perfil['nombre'], clave))


def atado(nombre):
    """El aparato al que se ata un perfil en esta casa: copias/aparatos.json, {"mibox": ["numero de serie"]}. Manda sobre
    el «solo_en» del perfil, que va publicado y solo puede decir el modelo: con dos cajas iguales, evita aplicar a una
    el perfil de la otra. None si no dice nada de este perfil."""
    ruta = os.path.join(COPIAS, 'aparatos.json')
    if not os.path.isfile(ruta):
        return None
    datos = carga_json(ruta)
    if not isinstance(datos, dict):
        raise Fallo('%s no tiene la forma {"perfil": ["numero de serie"]}' % ruta)
    return datos.get(nombre)


def carga_perfil(nombre):
    ruta = nombre if os.path.isfile(nombre) else os.path.join(PERFILES, nombre + '.json')
    if not os.path.isfile(ruta):
        hay = sorted(f[:-5] for f in os.listdir(PERFILES) if f.endswith('.json')) if os.path.isdir(PERFILES) else []
        raise Fallo('No existe el perfil «%s». Hay: %s' % (nombre, ', '.join(hay) or 'ninguno'))
    p = carga_json(ruta)
    if not isinstance(p, dict):
        raise Fallo('El perfil %s no es un objeto JSON' % ruta)
    p.setdefault('nombre', os.path.basename(ruta)[:-5])
    if not isinstance(p['nombre'], str) or not PERFIL_OK.fullmatch(p['nombre']):
        raise Fallo('Nombre de perfil raro en %s' % ruta)
    p.setdefault('columna', p['nombre'])
    p.setdefault('apps_instaladas', 'dejar')
    for k in ('se_quedan', 'se_quitan', 'solo_en', 'ajustes', 'a_mano'):
        p.setdefault(k, [])
    if not isinstance(p.setdefault('probado_en', ''), str):
        raise Fallo('Perfil %s: «probado_en» es la compilacion con que se ha probado, como texto' % p['nombre'])
    if atado(p['nombre']) is not None:
        p['solo_en'] = atado(p['nombre'])
    if p['apps_instaladas'] not in ('quitar', 'dejar'):
        raise Fallo('Perfil %s: apps_instaladas es «quitar» o «dejar»' % p['nombre'])
    _lista_de_textos(p, 'se_quedan')
    _lista_de_textos(p, 'se_quitan')
    _lista_de_textos(p, 'solo_en', nombres=False)
    _lista_de_textos(p, 'a_mano', nombres=False)
    if p['apps_instaladas'] == 'quitar' and not p['solo_en']:
        raise Fallo('Perfil %s: quita lo instalado a mano, asi que tiene que decir en que aparato vale («solo_en»: '
                    'modelo o numero de serie)' % p['nombre'])
    if p.get('ordenes'):
        raise Fallo('Perfil %s: las «ordenes» sueltas ya no se admiten' % p['nombre'])
    if not isinstance(p['ajustes'], list):
        raise Fallo('Perfil %s: «ajustes» tiene que ser una lista' % p['nombre'])
    for a in p['ajustes']:
        bien = isinstance(a, dict) and a.get('ns') in ('global', 'secure', 'system') \
            and isinstance(a.get('clave'), str) and CLAVE_OK.fullmatch(a['clave']) \
            and a['clave'] not in AJUSTES_PROHIBIDOS \
            and isinstance(a.get('valor'), (str, int, float)) and not isinstance(a.get('valor'), bool) \
            and VALOR_OK.fullmatch(str(a['valor'])) \
            and isinstance(a.get('si_se_quita', []), list) \
            and all(isinstance(x, str) and NOMBRE_OK.fullmatch(x) for x in a.get('si_se_quita', []))
        if not bien:
            raise Fallo('Ajuste mal escrito (o prohibido) en el perfil %s: %s'
                        % (p['nombre'], json.dumps(a, ensure_ascii=False)))
        try:
            vale_sdk(a, 0)
        except (TypeError, ValueError):
            raise Fallo('Ajuste con sdk_min o sdk_max raro en el perfil %s' % p['nombre'])
    return p


def protegido(pkg):
    if pkg.startswith('com.android.providers.') and pkg not in PROVEEDORES_QUITABLES:
        return True
    return any(fnmatch.fnmatchcase(pkg, pat) for pat in PROTEGIDOS)


def en_uso(estado):
    """Paquete -> para que se esta usando ahora mismo (eso no se quita)."""
    usos = {}
    for motivo, pkgs in (('lanzador', [paquete_de(estado.get('lanzador'))]), ('teclado', [estado.get('teclado')]),
                         ('WebView', [estado.get('webview')]), ('entradas de la tele', estado.get('entradas_tv') or []),
                         ('accesibilidad', estado.get('accesibilidad') or [])):
        for p in pkgs:
            if p:
                usos.setdefault(p, []).append(motivo)
    return usos


def monta_plan(estado, perfil, lista, con_riesgo=False):
    """Una entrada por paquete presente: que se hace con el y por que."""
    plan = []
    usos = en_uso(estado)
    iconos = set(estado.get('iconos') or [])
    for pkg in sorted(estado['paquetes']):
        d = estado['paquetes'][pkg]
        if not d['presente']:
            continue
        ficha = lista.get(pkg)
        f = ficha or {}
        e = {'pkg': pkg, 'clase': 'sistema' if d['sistema'] else 'instalada', 'que': f.get('que', ''),
             'grupo': f.get('grupo', ''), 'riesgo': f.get('riesgo', 'medio'), 'nota': f.get('nota', ''),
             'si_quita': f.get('si_quita', ''), 'si_queda': f.get('si_queda', ''),
             'orden': f.get('orden', 50), 'icono': pkg in iconos, 'actualizado': d['actualizado'],
             'activo': d['activo']}
        segun_lista = False
        if pkg in usos:
            e['accion'], e['motivo'] = 'proteger', 'en uso: ' + ', '.join(usos[pkg])
        elif protegido(pkg):
            e['accion'], e['motivo'] = 'proteger', 'imprescindible'
        elif f.get('accion') == 'proteger':
            e['accion'], e['motivo'] = 'proteger', 'segun las listas'
        elif pkg in perfil['se_quedan']:
            e['accion'], e['motivo'] = 'dejar', 'el perfil lo deja'
        elif pkg in perfil['se_quitan']:
            e['accion'], e['motivo'] = 'quitar', 'el perfil lo quita'
        elif not d['sistema']:
            if perfil['apps_instaladas'] == 'quitar':
                e['accion'], e['motivo'] = 'quitar', 'app instalada que no es de las que se quedan'
            elif f.get('accion') == 'quitar' and f.get('aunque_instalada'):
                e['accion'], e['motivo'] = 'quitar', 'viene de fabrica aunque llegara por la tienda'
                segun_lista = True
            else:
                e['accion'] = 'dejar'
                e['motivo'] = 'instalada a mano' + (' (de fabrica las listas la quitan)' if f.get('accion') == 'quitar' else '')
        elif not ficha:
            e['accion'], e['motivo'] = 'dejar', 'no esta en las listas'
            e['desconocido'] = True
        else:
            e['accion'], e['motivo'] = f['accion'], 'segun las listas'
            segun_lista = True
        if segun_lista and e['accion'] == 'quitar' and e['riesgo'] == 'alto':
            if con_riesgo:
                e['con_riesgo'] = True              # esta en lo que se quita solo porque se ha pedido con --con-riesgo
            else:
                e['accion'], e['motivo'] = 'dejar', 'las listas lo quitan, pero con riesgo alto (--con-riesgo)'
                e['dudoso'] = True
        if e['accion'] == 'quitar' and not d['sistema'] and f.get('aunque_instalada'):
            # de fabrica, aunque llegara por la tienda: desinstalada, la tienda la repone; desactivada se queda quieta
            e['desactivar'] = True
        if e['accion'] == 'quitar' and (d['sistema'] or e.get('desactivar')) and not d['activo']:
            e['ya'] = True                          # se desactivaria y ya esta desactivado: no hay nada que hacerle
        plan.append(e)
    return plan


def por_quitar(plan):
    """Lo que hay que tocar, en el orden en que se toca."""
    return ordena([e for e in plan if e['accion'] == 'quitar' and not e.get('ya')])


def se_desinstala(e):
    """Lo unico que se desinstala del todo (y pierde sus datos): lo instalado a mano. El resto se desactiva."""
    return e['clase'] == 'instalada' and not e.get('desactivar')


def ordena(quitar):
    """En que orden se quita: primero lo que la lista manda delante (el actualizador de Xiaomi repone PatchWall si
    sigue vivo), luego lo instalado a mano y lo de menos riesgo."""
    return sorted(quitar, key=lambda e: (e['orden'], 0 if e['clase'] == 'instalada' else 1,
                                         {'bajo': 0, 'medio': 1}.get(e['riesgo'], 2), e['pkg']))


def vale_sdk(regla, n):
    return int(regla.get('sdk_min', 0)) <= n <= int(regla.get('sdk_max', 999))


def pegas_de(estado, perfil):
    """Motivos para no aplicar en este aparato tal como esta."""
    pegas = []
    if not lanzador_claro(estado['lanzador']):
        pegas.append('no hay un lanzador por defecto claro (%s; candidatos: %s): elige uno en la tele'
                     % (estado['lanzador'] or 'ninguno', ', '.join(estado['lanzadores']) or 'ninguno'))
    if not estado['teclado']:
        pegas.append('no hay un teclado por defecto')
    if perfil['apps_instaladas'] == 'quitar':
        pk = estado['paquetes']
        faltan = [p for p in perfil['se_quedan'] if not (p in pk and pk[p]['presente'])]
        if faltan:
            pegas.append('el perfil quita lo instalado a mano y no encuentro las apps que tenia que dejar (%s): '
                         'puede que aqui se llamen de otra forma' % ', '.join(faltan))
    return pegas


def prepara(args):
    """Lo comun de plan y aplica: aparato, perfil, estado legible, plan y ajustes que tocan."""
    elige(args.aparato)
    perfil = carga_perfil(args.perfil)
    estado = lee_estado()
    faltan = ilegible(estado)
    if faltan:
        raise Fallo('No he podido leer del aparato: %s. Sin eso no decido que quitar; repite.' % ', '.join(faltan))
    if estado['usuario'] != 0:
        raise Fallo('El usuario en pantalla no es el principal (es el %s): cambia al principal y repite.'
                    % estado['usuario'])
    inf = estado['info']
    if perfil['solo_en']:
        suyos = [x.lower() for x in (inf.get('ro.product.model'), inf.get('ro.product.device'), serie_de(inf)) if x]
        if not any(s.strip().lower() in suyos for s in perfil['solo_en']):
            raise Fallo('El perfil %s es solo para %s, y este aparato es %s (%s), serie %s.' % (
                perfil['nombre'], ', '.join(perfil['solo_en']), inf.get('ro.product.model', '?'),
                inf.get('ro.product.device', '?'), serie_de(inf)))
    plan = monta_plan(estado, perfil, carga_lista(perfil['columna']), con_riesgo=args.con_riesgo)
    fuera = set(e['pkg'] for e in plan if e['accion'] == 'quitar')
    ajustes = [a for a in perfil['ajustes'] if vale_sdk(a, estado['sdk']) and hace_falta(a, estado, fuera)]
    return perfil, estado, plan, ajustes


def hace_falta(a, estado, fuera):
    """Un ajuste que sustituye a algo que se quita («si_se_quita») sobra si lo que hay puesto es otra cosa que se
    queda: el salvapantallas que haya elegido cada uno se respeta."""
    if not a.get('si_se_quita'):
        return True
    if not fuera & set(a['si_se_quita']):
        return False
    rc, puesto = lee('settings get %s %s' % (a['ns'], a['clave']))
    suyos = [paquete_de(c) for c in puesto.split(',') if '/' in c] if rc == 0 else []
    pk = estado['paquetes']
    return not suyos or not all(p in pk and pk[p]['presente'] and pk[p]['activo'] and p not in fuera for p in suyos)


def texto_de(e):
    """Lo que el plan dice de un paquete: que es y, segun lo que este plan hace con el, que pasa al quitarlo o por
    que (y con que coste) se queda."""
    trozos = [e['que'] or e['motivo']]
    if e.get('nota'):
        trozos.append(e['nota'])
    # lo que se quita dice que pasa al quitarlo; lo que se queda, por que; lo que se queda por su riesgo, las dos
    for segun in (['si_quita'] if e['accion'] == 'quitar' else ['si_quita', 'si_queda'] if e.get('dudoso') else ['si_queda']):
        if e.get(segun):
            trozos.append(e[segun])
    texto = ' · '.join(trozos)
    if e.get('icono'):
        texto += ' [icono]'
    if not e.get('activo') and not e.get('ya'):
        texto += ' [desactivado]'
    if e.get('con_riesgo'):
        texto += ' [riesgo alto]'
    return texto


def pinta_linea(e, ancho):
    """Un paquete en el plan: su texto entero, partido en varias lineas si no cabe (nunca recortado)."""
    trozos = textwrap.wrap(texto_de(e), width=ANCHO_TEXTO, break_long_words=False, break_on_hyphens=False) or ['']
    di('    %-*s %s' % (ancho, e['pkg'], trozos[0]))
    for t in trozos[1:]:
        di(' ' * (5 + ancho) + t)


def pinta_cabecera(estado):
    i = estado['info']
    r = estado.get('recursos') or {}
    di('Aparato: %s %s (%s) · Android %s (SDK %s) · serie %s' % (
        i.get('ro.product.brand', '?'), i.get('ro.product.model', '?'), i.get('ro.product.device', '?'),
        i.get('ro.build.version.release', '?'), i.get('ro.build.version.sdk', '?'), serie_de(i) or '?'))
    di('Compilacion: %s' % i.get('ro.build.display.id', '?'))
    di('Lanzador: %s · Teclado: %s · WebView: %s' % (estado.get('lanzador') or '?', estado.get('teclado') or '?',
                                                    estado.get('webview') or '?'))
    if r:
        di('RAM libre: %s de %s MB · /data libre: %s de %s MB · procesos: %s (%s de apps)' % (
            r.get('ram_libre_mb', '?'), r.get('ram_total_mb', '?'), r.get('datos_libre_mb', '?'),
            r.get('datos_total_mb', '?'), r.get('procesos', '?'), r.get('procesos_apps', '?')))


def pinta_plan(estado, perfil, plan, ajustes):
    pinta_cabecera(estado)
    di('Perfil %s: %s' % (perfil['nombre'], perfil.get('que', '')))
    ancho = min(52, max([len(e['pkg']) for e in plan] + [20]))
    quitar = por_quitar(plan)
    inst = [e for e in quitar if se_desinstala(e)]
    sist = [e for e in quitar if not se_desinstala(e)]
    di('\nSE QUITA (%d)' % len(quitar))
    if inst:
        di('  Apps instaladas: se desinstalan del todo y sus datos se pierden (%d)' % len(inst))
        for e in inst:
            pinta_linea(e, ancho)
    if sist:
        di('  Se desactivan; se pueden volver a activar, tambien desde Ajustes > Apps (%d)' % len(sist))
        grupos = []
        for e in sist:
            if e['grupo'] not in grupos:
                grupos.append(e['grupo'])
        for grupo in grupos:
            di('   - %s' % (grupo or 'sin grupo'))
            for e in [x for x in sist if x['grupo'] == grupo]:
                pinta_linea(e, ancho)
    ya = [e for e in plan if e.get('ya')]
    if ya:
        di('\nYA ESTABAN DESACTIVADOS: no hay que tocarlos (%d)' % len(ya))
        for e in ya:
            pinta_linea(e, ancho)
    di('\nAJUSTES QUE SE CAMBIAN (%d)' % len(ajustes))
    for a in ajustes:
        di('    %s %s = %s   (%s)' % (a['ns'], a['clave'], a['valor'], a.get('que', '')))
    dudosos = [e for e in plan if e.get('dudoso')]
    if dudosos:
        di('\nCON RIESGO ALTO: no se quitan salvo con --con-riesgo (%d)' % len(dudosos))
        for e in dudosos:
            pinta_linea(e, ancho)
    desc = [e for e in plan if e.get('desconocido')]
    if desc:
        di('\nNO ESTAN EN LAS LISTAS: se dejan como estan, asi que la limpieza no las cubre (%d)' % len(desc))
        for e in desc:
            pinta_linea(e, ancho)
    quedan = [e for e in plan if e['accion'] != 'quitar' and not e.get('desconocido') and not e.get('dudoso')]
    di('\nSE QUEDA (%d)' % len(quedan))
    for titulo, filtro in (('Instaladas', lambda e: e['clase'] == 'instalada'),
                           ('De sistema que se dejan', lambda e: e['clase'] == 'sistema' and e['accion'] == 'dejar'),
                           ('Protegidas', lambda e: e['clase'] == 'sistema' and e['accion'] == 'proteger')):
        trozo = [e for e in quedan if filtro(e)]
        if trozo:
            di('  %s (%d)' % (titulo, len(trozo)))
            for e in trozo:
                pinta_linea(e, ancho)
    pinta_a_mano(perfil)
    esta = estado['info'].get('ro.build.display.id') or '?'
    if perfil.get('probado_en') and perfil['probado_en'] not in esta:
        di('\nOJO: este perfil solo se ha probado con la compilacion %s y este aparato lleva la %s. Lee el plan entero antes de '
           'aplicarlo.' % (perfil['probado_en'], esta))


def pinta_a_mano(perfil):
    if perfil['a_mano']:
        di('\nA MANO EN LA TELE: lo que adb no puede hacer (%d)' % len(perfil['a_mano']))
        for paso in perfil['a_mano']:
            for n, t in enumerate(textwrap.wrap(paso, width=ANCHO_TEXTO + 40, break_long_words=False,
                                                break_on_hyphens=False)):
                di('    %s %s' % (' ' if n else '-', t))


# ---------------------------------------------------------------- copias

def limpio(texto):
    return re.sub(r'[^A-Za-z0-9_.-]', '_', texto)


def carpeta_copia(estado, perfil):
    nombre = '%s_%s_%s' % (limpio(serie_de(estado['info'])), datetime.datetime.now().strftime('%Y%m%d-%H%M%S'),
                           perfil['nombre'])
    ruta, n = os.path.join(COPIAS, nombre), 1
    while os.path.exists(ruta):                     # dos limpiezas en el mismo segundo
        n += 1
        ruta = os.path.join(COPIAS, '%s-%d' % (nombre, n))
    os.makedirs(ruta)
    return ruta


def guarda(ruta, nombre, datos):
    tmp = os.path.join(ruta, nombre + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(datos, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, os.path.join(ruta, nombre))


def copias_de(serie, modelo=''):
    """Las limpiezas de este aparato que siguen sin deshacer, de la mas antigua a la mas nueva."""
    res = []
    if not serie or not os.path.isdir(COPIAS):
        return res
    for n in sorted(os.listdir(COPIAS)):
        r = os.path.join(COPIAS, n)
        if not os.path.isfile(os.path.join(r, 'hecho.json')) or os.path.isfile(os.path.join(r, 'deshecho.json')):
            continue
        try:
            hecho = carga_json(os.path.join(r, 'hecho.json'))
        except Fallo:
            continue
        if isinstance(hecho, dict) and hecho.get('serie') == serie and not otro_modelo(hecho, modelo):
            res.append((float(hecho.get('marca') or 0), n, r))
    return [r for marca, n, r in sorted(res)]


def otro_modelo(hecho, modelo):
    """La copia dice un modelo y no es el de este aparato (hay placas genericas que comparten numero de serie)."""
    return bool(hecho.get('modelo') and modelo and hecho['modelo'] != modelo)


def apks_de(pkg, carpetas):
    """Los APK guardados de una app, de la copia mas nueva que los tenga enteros: solo los que quedaron apuntados
    al guardarlos (lo que haya suelto en la carpeta, de una bajada a medias, no vale para volver a instalarla)."""
    for r in reversed(carpetas):
        try:
            hecho = carga_json(os.path.join(r, 'hecho.json'))
        except Fallo:
            continue
        pasos = hecho.get('paquetes') if isinstance(hecho, dict) else None
        suya = os.path.realpath(os.path.join(r, 'apks', pkg))
        for p in reversed(pasos if isinstance(pasos, list) else []):
            if not isinstance(p, dict) or p.get('pkg') != pkg or not isinstance(p.get('apks'), list) or not p['apks']:
                continue
            fs = sorted(os.path.realpath(os.path.join(r, str(a))) for a in p['apks'])
            if all(f.endswith('.apk') and os.path.dirname(f) == suya and os.path.isfile(f) and os.path.getsize(f) > 0
                   for f in fs):
                return fs
    return []


# ---------------------------------------------------------------- quitar y reponer

def responde(intentos=3, pausa=5):
    for n in range(intentos):
        rc, out = lee('echo vivo', tiempo=20)
        if rc == 0 and 'vivo' in out:
            return True
        time.sleep(pausa)
    return False


def copia_apk(pkg, ruta_copia):
    """Guarda el APK (o los APK) de una app instalada para poder volver a ponerla. Devuelve los ficheros."""
    rc, out = lee('pm path ' + pkg)
    rutas = [l[8:].strip() for l in out.splitlines() if l.startswith('package:')]
    if rc != 0 or not rutas:
        return []
    destino = os.path.join(ruta_copia, 'apks', pkg)
    os.makedirs(destino, exist_ok=True)
    hechos = []
    for r in rutas:
        local = os.path.join(destino, os.path.basename(r))
        rc, out = adb('pull', r, local, tiempo=900)
        if rc == 0 and os.path.isfile(local) and os.path.getsize(local) > 0 and local not in hechos:
            hechos.append(local)
        else:
            shutil.rmtree(destino, ignore_errors=True)      # nada a medias: una app a trozos no se puede reponer
            return []
    return hechos


def quita_instalada(paso, ruta_copia, con_apk=True, apunta=None):
    pkg = paso['pkg']
    # ultima barrera antes de lo unico que no tiene vuelta atras: que el aparato la siga dando por instalada a mano
    rc, out = lee('pm list packages --user 0 -3 ' + pkg)
    if rc != 0 or ('package:' + pkg) not in [l.strip() for l in out.splitlines()]:
        paso['resultado'] = 'no tocada: el aparato no la da ahora por instalada a mano'
        return
    if con_apk:
        paso['apks'] = [os.path.relpath(a, ruta_copia) for a in copia_apk(pkg, ruta_copia)]
        if not paso['apks']:
            paso['resultado'] = 'no tocada: no se pudo guardar su APK (--sin-apk para quitarla igual)'
            return
        if apunta:
            apunta()                                # los APK quedan apuntados antes de desinstalar: deshace los encuentra
    rc, out = sh('pm uninstall ' + pkg)
    como = estado_firme(pkg)
    if como in ('fuera', 'ausente'):
        paso['resultado'] = 'quitada'
    elif como is None:
        paso['resultado'] = 'sin comprobar: ' + out[:120]
    else:
        paso['resultado'] = 'fallo: ' + out[:160]


def quita_sistema(paso):
    """Desactiva un paquete para el usuario, como hacen las listas publicas (lo de sistema y lo de fabrica que
    llego por la tienda). No se usa «pm uninstall --user 0»: borra sus datos y, en los paquetes que comparten
    identidad con el sistema, tambien las claves que Android guarda para el sistema (hasta Android 11), y eso no
    tiene vuelta atras."""
    pkg = paso['pkg']
    rc, out = sh('pm disable-user --user 0 ' + pkg)
    como = estado_firme(pkg)
    if como == 'desactivado':
        paso['resultado'] = 'desactivada'
    elif como is None:
        paso['resultado'] = 'sin comprobar: ' + out[:120]
    else:
        paso['resultado'] = 'fallo: ' + out[:160]


def repone_sistema(pkg, activo=True, intentos=6):
    """Vuelve a poner un paquete de sistema para el usuario y lo deja activo o desactivado, como estaba.
    Devuelve si ha quedado asi (se mira en el aparato, no en lo que contesta la orden)."""
    queda = 'presente' if activo else 'desactivado'
    for n in range(intentos):
        como = estado_de(pkg)
        if como is None:
            # no se deja leer (Android puede estar reiniciandose por dentro): se manda igual, que repetirlo no hace dano
            sh('cmd package install-existing --user 0 ' + pkg)
            sh('pm %s --user 0 %s' % ('enable' if activo else 'disable-user', pkg))
            como = estado_de(pkg)
        if como == 'ausente':
            sh('cmd package install-existing --user 0 ' + pkg)
            como = estado_de(pkg)
            if como == 'ausente':
                sh('pm install-existing --user 0 ' + pkg)
                como = estado_de(pkg)
        if como == 'desactivado' and activo:
            sh('pm enable --user 0 ' + pkg)
            como = estado_de(pkg)
        elif como == 'presente' and not activo:
            sh('pm disable-user --user 0 ' + pkg)
            como = estado_de(pkg)
        if como == queda:
            return True
        if n + 1 < intentos:
            time.sleep(10)
    return False


def repone_instalada(pkg, carpetas):
    apks = apks_de(pkg, carpetas)
    if not apks:
        return False, 'sin APK guardado: hay que instalarla a mano'
    rc, out = adb(*((['install', '-r'] if len(apks) == 1 else ['install-multiple', '-r']) + apks), tiempo=900)
    if estado_de(pkg) in ('presente', 'desactivado'):
        return True, 'instalada de nuevo (sin sus datos)'
    return False, 'no se pudo instalar: ' + out.strip()[:100]


def comilla(valor):
    return "'" + valor.replace("'", "'\\''") + "'"


def pon_ajuste(ns, clave, valor):
    """Escribe un ajuste (None lo borra) y mira que ha quedado asi."""
    if valor is None:
        sh('settings delete %s %s' % (ns, clave))
    else:
        sh('settings put %s %s %s' % (ns, clave, comilla(valor)))
    rc, queda = lee('settings get %s %s' % (ns, clave))
    return rc == 0 and queda == ('null' if valor is None else valor)


def revisa(estado, base, vitales):
    """Tras quitar algo: None si todo sigue en pie; si no, que ha pasado."""
    lz = lanzador_firme()
    if lz is None:
        return 'no consigo leer el lanzador'
    if not lanzador_claro(lz) or paquete_de(lz) != paquete_de(estado['lanzador']):
        return 'el lanzador pasa de %s a %s' % (estado['lanzador'], lz or 'ninguno')
    pid = pid_sistema() or pid_sistema()
    if pid is None:
        return 'no consigo leer el proceso del sistema'
    if pid != base['pid']:
        return 'Android se ha reiniciado por dentro (system_server %s -> %s)' % (base['pid'], pid)
    alarma = insiste(rescate)
    if alarma is None:
        return 'no consigo leer las propiedades del aparato'
    if alarma:
        return 'Android ha entrado en su modo de rescate (%s)' % ', '.join(alarma)
    registro = insiste(caidas)
    if registro is None:
        return 'no consigo leer el registro de caidas'
    nuevas = [c for c in registro if c not in base['caidas']]
    base['caidas'].update(nuevas)
    for c in nuevas:
        base['cuenta'][c[2]] = base['cuenta'].get(c[2], 0) + 1
    # una caida de lo que mantiene el aparato en pie basta; de cualquier otra cosa que no se este quitando, tres
    graves = graves_de(base['cuenta'], vitales, base['fijos'], base['fuera'])
    if graves:
        return 'se ha caido %s' % ', '.join(g if base['cuenta'][g] < 2 else '%s (%d veces)' % (g, base['cuenta'][g])
                                            for g in graves)
    return None


# ---------------------------------------------------------------- aplicar

def cmd_aplica(args):
    perfil, estado, plan, ajustes = prepara(args)
    pinta_plan(estado, perfil, plan, ajustes)
    pegas = pegas_de(estado, perfil)
    if pegas:
        raise Fallo('No aplico: ' + ' · '.join(pegas))
    quitar = por_quitar(plan)
    if args.si and not args.aparato and not perfil['solo_en']:
        raise Fallo('Con --si hay que decir en que aparato se aplica: --aparato, o «solo_en» en el perfil.')
    if args.simula:
        di('\nSimulacion: no se ha tocado nada.')
        return 0
    if not quitar and all(lee('settings get %s %s' % (a['ns'], a['clave'])) == (0, str(a['valor'])) for a in ajustes):
        di('\nNada que quitar ni que ajustar: no se ha tocado nada.')      # ni se guarda una copia de mas
        return 0
    if not args.si:
        if not sys.stdin.isatty():
            raise Fallo('Para aplicar sin preguntar hace falta --si')
        try:
            dicho = input('\n¿Aplicar? Las apps instaladas que se quitan pierden sus datos. [s/N] ').strip().lower()
        except (EOFError, KeyboardInterrupt):
            dicho = ''
            di('')
        if dicho not in ('s', 'si', 'sí'):
            di('No se ha tocado nada.')
            return 0
    base = {'pid': pid_sistema(), 'caidas': insiste(caidas), 'cuenta': {}, 'fijos': insiste(persistentes),
            'fuera': set(e['pkg'] for e in quitar)}
    if not base['pid']:
        raise Fallo('No consigo leer el proceso del sistema (system_server): no empiezo.')
    if base['caidas'] is None:
        raise Fallo('No consigo leer el registro de caidas: no empiezo.')
    base['caidas'] = set(base['caidas'])
    if base['fijos'] is None:
        raise Fallo('No consigo leer que procesos mantiene Android siempre en marcha: no empiezo.')
    alarma = insiste(rescate)
    if alarma is None:
        raise Fallo('No consigo leer las propiedades del aparato: no empiezo.')
    if alarma:
        raise Fallo('Android esta en su modo de rescate (%s): algo se esta cayendo una y otra vez. No empiezo.'
                    % ', '.join(alarma))
    vitales = set([paquete_de(estado['lanzador']), estado['teclado']] + VITALES + perfil['se_quedan'])
    ruta = carpeta_copia(estado, perfil)
    guarda(ruta, 'estado.json', estado)
    guarda(ruta, 'plan.json', {'perfil': perfil, 'plan': plan, 'ajustes': ajustes})
    for ns in ('global', 'secure', 'system'):
        rc, out = lee('settings list ' + ns)
        with open(os.path.join(ruta, 'ajustes_%s.txt' % ns), 'w', encoding='utf-8') as f:
            f.write(out + '\n')
    hecho = {'serie': serie_de(estado['info']), 'modelo': estado['info'].get('ro.product.model', ''),
             'perfil': perfil['nombre'], 'cuando': ahora(), 'marca': time.time(), 'paquetes': [], 'ajustes': [],
             'antes': estado['recursos'], 'caidas': sorted(base['caidas']),     # lo que se cayo antes de tocar nada
             'ya': sorted(e['pkg'] for e in plan if e.get('ya')),
             'desconocidos': sorted(e['pkg'] for e in plan if e.get('desconocido')), 'a_mano': perfil['a_mano']}
    guarda(ruta, 'hecho.json', hecho)
    global REGISTRO
    REGISTRO = open(os.path.join(ruta, 'registro.txt'), 'a', encoding='utf-8')
    di('\nCopia del estado en %s' % ruta)

    def para(texto):
        hecho['parado'] = texto                     # lo que se ha caido no se da por visto: «comprueba» lo tiene que decir
        guarda(ruta, 'hecho.json', hecho)
        if any(not p['resultado'].startswith('no tocada') for p in hecho['paquetes']):
            di('  PARO: %s Espero %d s a que Android lo deje escrito.' % (texto, PAUSA_DISCO))
            time.sleep(PAUSA_DISCO)
        raise Fallo(texto + ' Para dejarlo todo como estaba: python3 limpia_tv.py deshace')

    # una senal (ctrl+C, un corte del terminal) no deja un paso a medias: se acaba, se apunta y se para
    del PARAR[:]
    de_antes = {}
    for s in [getattr(signal, n) for n in ('SIGINT', 'SIGTERM', 'SIGHUP') if hasattr(signal, n)]:     # en Windows no hay SIGHUP
        try:
            de_antes[s] = signal.signal(s, _pide_parar)
        except (ValueError, OSError):
            pass
    try:
        return _aplica(args, perfil, estado, quitar, ajustes, ruta, hecho, base, vitales, para)
    finally:
        for s, antes in de_antes.items():
            signal.signal(s, antes)


def _aplica(args, perfil, estado, quitar, ajustes, ruta, hecho, base, vitales, para):
    def repon(e, paso, mal):
        """Lo ultimo que se quito vuelve a su sitio; devuelve si lo ha conseguido. Sea o no por el: si Android se
        esta reiniciando por dentro, cada minuto cuenta."""
        if se_desinstala(e):
            vuelto = repone_instalada(e['pkg'], [ruta])[0]
            if vuelto and not e['activo']:          # estaba desactivada: instalada de nuevo, se vuelve a desactivar
                vuelto = repone_sistema(e['pkg'], activo=False, intentos=1)
        else:
            vuelto = repone_sistema(e['pkg'], activo=e['activo'])
        if vuelto:
            paso['resultado'] = 'repuesta: ' + mal
        else:
            paso['reposicion'] = 'fallida'
        return vuelto

    def coletilla(mal):
        return ' Si ha sido casualidad, repite el mismo «aplica»: sigue por donde iba.' if mal.startswith('se ha caido') else ''

    # despierto, para que no este en marcha el salvapantallas que se va a cambiar (si ya lo esta, la tecla no hace nada)
    sh('input keyevent KEYCODE_WAKEUP', tiempo=20)
    time.sleep(2)
    # los ajustes van antes: el salvapantallas se cambia antes de quitar el que estaba puesto
    sin_ajuste = set()
    for a in ajustes:
        valor = str(a['valor'])
        rc, antes = lee('settings get %s %s' % (a['ns'], a['clave']))
        reg = {'ns': a['ns'], 'clave': a['clave'], 'valor': valor, 'antes': antes if rc == 0 else None, 'ok': False,
               'tocado': False}
        hecho['ajustes'].append(reg)
        if rc != 0:
            di('  ajuste %s %s: no se pudo leer como estaba, no lo toco' % (a['ns'], a['clave']))
        elif antes == valor:
            reg['ok'] = reg['igual'] = True
            di('  ajuste %s %s: ya estaba en %s' % (a['ns'], a['clave'], valor))
        else:
            reg['tocado'] = True
            guarda(ruta, 'hecho.json', hecho)          # apuntado antes de tocarlo
            reg['ok'] = pon_ajuste(a['ns'], a['clave'], valor)
            di('  ajuste %s %s: %s -> %s %s' % (a['ns'], a['clave'], antes, valor, '' if reg['ok'] else '(FALLO)'))
        guarda(ruta, 'hecho.json', hecho)
        if not reg['ok']:
            sin_ajuste.update(a.get('si_se_quita', []))

    for n, e in enumerate(quitar, 1):
        pkg = e['pkg']
        paso = {'pkg': pkg, 'clase': e['clase'], 'resultado': 'empezada', 'apks': []}
        hecho['paquetes'].append(paso)
        if pkg in sin_ajuste:
            paso['resultado'] = 'no tocada: no se pudo poner antes su ajuste'
        guarda(ruta, 'hecho.json', hecho)          # apuntado antes de tocar: si esto se corta, deshace lo sabe
        if paso['resultado'] == 'empezada':
            if se_desinstala(e):
                quita_instalada(paso, ruta, con_apk=not args.sin_apk,
                                apunta=lambda: guarda(ruta, 'hecho.json', hecho))
            else:
                quita_sistema(paso)
            guarda(ruta, 'hecho.json', hecho)
        di('  [%d/%d] %-50s %s' % (n, len(quitar), pkg, paso['resultado']))
        if not responde():
            para('El aparato ha dejado de contestar tras tocar %s.' % pkg)
        mal = None
        if paso['resultado'].startswith('sin comprobar'):
            mal = 'el aparato no deja leer como ha quedado'
        elif paso['resultado'] in HECHAS:
            time.sleep(2)                           # lo que se cae al faltarle algo tarda un momento en caerse
            mal = revisa(estado, base, vitales)
        if mal:
            vuelto = repon(e, paso, mal)
            anterior = [p['pkg'] for p in hecho['paquetes'][:-1] if p['resultado'] in HECHAS][-1:]
            para('Tras quitar %s, %s; %s y paro aqui.%s%s' % (
                pkg, mal, 'lo he repuesto' if vuelto else 'NO HE PODIDO REPONERLO',
                ' (Puede venir tambien del anterior, %s.)' % anterior[0] if anterior else '', coletilla(mal)))
        if PARAR and n < len(quitar):
            para('Interrumpido tras %s (quedaban %d por quitar).' % (pkg, len(quitar) - n))

    quitados = [(e, p) for e, p in zip(quitar, hecho['paquetes']) if p['resultado'] in HECHAS]
    for espera in (PAUSA_DISCO, 18):                # que Android lo deje escrito, y medio minuto de vigilancia
        time.sleep(espera)
        if not responde():
            para('El aparato ha dejado de contestar al acabar.')
        mal = revisa(estado, base, vitales) if quitados else None
        if mal:
            e, paso = quitados[-1]
            vuelto = repon(e, paso, mal)
            para('Al acabar, %s; %s lo ultimo que habia quitado (%s).%s' % (
                mal, 'he repuesto' if vuelto else 'NO HE PODIDO REPONER', e['pkg'], coletilla(mal)))
    try:
        pk = paquetes_firme()
    except Fallo:                                   # una lectura que se pierde no convierte lo hecho en un error
        pk = None
    vueltos = None if pk is None else [p['pkg'] for p in hecho['paquetes'] if p['resultado'] in HECHAS
                                       and pk.get(p['pkg'], {}).get('presente') and pk[p['pkg']]['activo']]
    hecho['despues'] = recursos()
    hecho['vueltos'] = vueltos
    hecho['caidas'] = sorted(base['caidas'])        # lo que ya se habia caido hasta aqui: comprueba mira lo de despues
    guarda(ruta, 'hecho.json', hecho)
    bien = len([p for p in hecho['paquetes'] if p['resultado'] in HECHAS])
    mal = [p for p in hecho['paquetes'] if p['resultado'] not in HECHAS]
    sin = [a for a in hecho['ajustes'] if not a['ok']]
    di('\nHecho: %d paquetes quitados, %d sin quitar; %d ajustes puestos, %d sin poner.' % (
        bien, len(mal), len(hecho['ajustes']) - len(sin), len(sin)))
    for p in mal:
        di('    %s: %s' % (p['pkg'], p['resultado']))
    if vueltos:
        di('    HAN VUELTO solos: %s' % ', '.join(vueltos))
    if vueltos is None:
        di('    No he podido leer si algo de lo quitado ha vuelto: python3 limpia_tv.py comprueba')
    if hecho['desconocidos']:
        di('    Ojo: %d paquetes de sistema no estan en las listas y siguen como estaban (estan en el plan): esta '
           'limpieza no los cubre.' % len(hecho['desconocidos']))
    a, d = hecho['antes'], hecho['despues']
    di('RAM libre: %s -> %s MB · /data libre: %s -> %s MB · procesos: %s -> %s' % (
        a.get('ram_libre_mb', '?'), d.get('ram_libre_mb', '?'), a.get('datos_libre_mb', '?'),
        d.get('datos_libre_mb', '?'), a.get('procesos', '?'), d.get('procesos', '?')))
    pinta_a_mano(perfil)
    di('\nPara volver atras: python3 limpia_tv.py deshace')
    return 3 if mal or sin or vueltos or vueltos is None else 0


# ---------------------------------------------------------------- deshacer

def cmd_deshace(args):
    elige(args.aparato)
    inf = info()
    serie, modelo = serie_de(inf), inf.get('ro.product.model', '')
    if not serie:
        raise Fallo('No consigo leer el numero de serie del aparato: no deshago a ciegas.')
    quien = usuario()
    if quien != 0:
        raise Fallo('No consigo leer que usuario esta en pantalla.' if quien is None else
                    'El usuario en pantalla no es el principal (es el %s): cambia al principal y repite.' % quien)
    if args.copia:
        copias = [os.path.abspath(args.copia)]
        if not os.path.isfile(os.path.join(copias[0], 'hecho.json')):
            raise Fallo('No encuentro una copia en %s' % copias[0])
    else:
        copias = copias_de(serie, modelo)
        if not copias:
            raise Fallo('No hay ninguna limpieza de este aparato (serie %s) por deshacer en %s' % (serie, COPIAS))
    hechos = [carga_json(os.path.join(r, 'hecho.json')) for r in copias]
    for r, h in zip(copias, hechos):
        if (h.get('serie') != serie or otro_modelo(h, modelo)) and not args.fuerza:
            raise Fallo('La copia %s es de otro aparato (%s, serie %s); este es %s, serie %s. Con --fuerza se aplica igual.'
                        % (os.path.basename(r), h.get('modelo') or '?', h.get('serie') or '?', modelo or '?', serie))
    antes = carga_json(os.path.join(copias[0], 'estado.json'))     # como estaba antes de la primera limpieza
    di('Deshaciendo %d limpieza(s): dejo el aparato como estaba el %s' % (len(copias), antes.get('cuando', '?')))
    tocados = []
    for h in hechos:
        for p in h.get('paquetes', []):
            if isinstance(p.get('pkg'), str) and NOMBRE_OK.fullmatch(p['pkg']) and p['pkg'] not in tocados:
                tocados.append(p['pkg'])
    pendientes = []
    # primero los paquetes, que es lo que puede tener el aparato en mal estado; no se mira lo apuntado sino
    # como esta cada uno ahora frente a como estaba
    for pkg in reversed(tocados):
        era = antes['paquetes'].get(pkg)
        if not era or not era.get('presente'):
            continue
        como = estado_firme(pkg, intentos=3, pausa=3)
        quiere = 'presente' if era.get('activo') else 'desactivado'
        if como == quiere:
            continue
        if era.get('sistema'):
            ok = repone_sistema(pkg, activo=bool(era.get('activo')))
            texto = 'repuesta' if ok else 'NO repuesta'
        elif como not in ('fuera', 'ausente'):      # sigue instalada (o no se deja leer): no hace falta su APK
            ok = repone_sistema(pkg, activo=bool(era.get('activo')), intentos=3)
            texto = 'como estaba' if ok else 'NO ha quedado como estaba'
        else:
            ok, texto = repone_instalada(pkg, copias)
            if ok and not era.get('activo'):        # estaba desactivada: instalada de nuevo, se vuelve a desactivar
                ok = repone_sistema(pkg, activo=False, intentos=1)
                texto += ' y desactivada, como estaba' if ok else ', pero NO ha quedado desactivada como estaba'
        di('  %-50s %s' % (pkg, texto))
        if not ok:
            pendientes.append('%s (%s)' % (pkg, texto))
    for h in reversed(hechos):
        for a in reversed(h.get('ajustes', [])):
            if a.get('igual') or not a.get('tocado', True) or a.get('ns') not in ('global', 'secure', 'system') \
                    or not CLAVE_OK.fullmatch(str(a.get('clave', ''))):
                continue
            era = a.get('antes')
            if era is None or '\n' in era:
                di('  ajuste %s %s: no se sabe como estaba; mira ajustes_%s.txt en la copia' % (a['ns'], a['clave'], a['ns']))
                pendientes.append('ajuste %s %s' % (a['ns'], a['clave']))
                continue
            ok = pon_ajuste(a['ns'], a['clave'], None if era == 'null' else era)
            di('  ajuste %s %s -> %s %s' % (a['ns'], a['clave'], era, '' if ok else '(FALLO)'))
            if not ok:
                pendientes.append('ajuste %s %s' % (a['ns'], a['clave']))
    time.sleep(PAUSA_DISCO)
    lz = lanzador_firme()
    if lz is None or paquete_de(lz) != paquete_de(antes.get('lanzador')):
        pendientes.append('el lanzador es %s y era %s' % (lz or 'ilegible', antes.get('lanzador')))
    if pendientes:
        di('Sin acabar (%d): %s' % (len(pendientes), '; '.join(pendientes)))
        di('Se puede repetir: python3 limpia_tv.py deshace')
        return 1
    for r in copias:
        guarda(r, 'deshecho.json', {'cuando': ahora()})
    di('Hecho: paquetes y ajustes como estaban. Reinicia el aparato para que todo arranque de nuevo.')
    return 0


# ---------------------------------------------------------------- comprobar

def espera_arranque(objetivo, minutos=6):
    """'bien' cuando Android ha arrancado; si no, 'sin permiso' o 'sin respuesta'."""
    avisado = False
    for n in range(minutos * 12):
        if ':' in objetivo:
            adb('connect', objetivo, serie=False, tiempo=15)
        como = dict((a['serie'], a['estado']) for a in aparatos()).get(objetivo)
        if como == 'unauthorized' and not avisado:
            avisado = True
            di('La tele ha arrancado y vuelve a pedir permiso: acepta «¿Permitir depuracion USB?» '
               '(marca «Permitir siempre desde este ordenador»).')
        if como == 'device':
            rc, out = lee('getprop sys.boot_completed', tiempo=15)
            if rc == 0 and out.strip() == '1':
                return 'bien'
        elif ':' in objetivo and como in ('offline', None) and n % 6 == 5:
            # la conexion de antes del reinicio puede quedarse colgada: se suelta para que «connect» abra otra
            adb('disconnect', objetivo, serie=False, tiempo=15)
        time.sleep(5)
    return 'sin permiso' if avisado else 'sin respuesta'


def faltan_vitales(pk, antes):
    """Paquetes sin los que el aparato puede no arrancar o no manejarse y que no estan como estaban (o, sin copia
    con que comparar, que estan quitados para el usuario)."""
    era = antes['paquetes'] if antes else {}
    vitales = set(p for p in pk if protegido(p))
    if antes:
        vitales.update(p for p in (paquete_de(antes.get('lanzador')), antes.get('teclado'), antes.get('webview')) if p)
    faltan = []
    for p in sorted(vitales):
        d = pk.get(p)
        if p in era:
            if era[p].get('presente') and era[p].get('activo') and not (d and d['presente'] and d['activo']):
                faltan.append(p)
        elif d is not None and not d['presente']:
            faltan.append(p)
    return faltan


def caidas_de_ahora(vistas, lz, tk, perfil, fuera, otros=3):
    """Lo que dice el registro de caidas: ({proceso: veces} de todo, los graves de entre lo que no estaba ya en
    `vistas`). (None, []) si no se pudo leer."""
    cs, fijos = insiste(caidas), insiste(persistentes)
    if cs is None or fijos is None:
        return None, []
    todas, nuevas = {}, {}
    for c in cs:
        todas[c[2]] = todas.get(c[2], 0) + 1
        if tuple(c) not in vistas:
            nuevas[c[2]] = nuevas.get(c[2], 0) + 1
    vitales = set([paquete_de(lz), tk or ''] + VITALES + (perfil['se_quedan'] if perfil else []))
    return todas, graves_de(nuevas, vitales, fijos, fuera, minimo=2, otros=otros)


def pega_de_app(p, pk, iconos):
    """Por que no se puede usar una app, o '' si se puede."""
    if p not in pk or not pk[p]['presente']:
        return 'no esta instalada'
    if not pk[p]['activo']:
        return 'esta desactivada'
    return 'no tiene icono con que abrirla' if iconos is not None and p not in iconos else ''


def comprueba(perfil=None, estados=(), quitados=(), tras_reinicio=False, ya=(), vistas=None):
    """Lista de (bien, texto) con lo que tiene que seguir funcionando; bien None es solo un dato. `estados` es como
    estaba todo al empezar cada limpieza sin deshacer, de la mas antigua a la mas nueva; `ya`, lo que el plan
    encontro desactivado de antes; `vistas`, las caidas que ya habia al acabar la ultima limpieza."""
    res = []
    antes = estados[0] if estados else None
    # lo que este perfil deja y una limpieza quito, si esta activo es que lo ha activado su dueno: no «ha vuelto»
    suyas = set(perfil['se_quedan']) if perfil else set()
    quitados, ya = [p for p in quitados if p not in suyas], [p for p in ya if p not in suyas]
    rc, out = lee('getprop sys.boot_completed')
    res.append((rc == 0 and out.strip() == '1', 'arranque completo'))
    lz = lanzador_firme()
    ok = lanzador_claro(lz)
    era_lz = (antes or {}).get('lanzador')
    if ok and era_lz and paquete_de(lz) != paquete_de(era_lz):
        ok = False
    res.append((ok, 'lanzador: %s (%s; candidatos: %s)' % (lz or 'ninguno', 'antes: %s' % era_lz if era_lz else 'sin copia con que comparar',
                                                           ', '.join(lanzadores()) or 'ninguno')))
    tk = teclado()
    res.append((bool(tk) and tk in (teclados() or []), 'teclado: %s' % (tk or 'ninguno')))
    pk = paquetes_firme()
    for nombre in ('com.android.tv.settings', 'com.android.settings'):
        if nombre in pk:
            res.append((pk[nombre]['presente'] and pk[nombre]['activo'], 'ajustes: %s' % nombre))
    iconos = con_icono()
    for p in (perfil['se_quedan'] if perfil else []):
        pega = pega_de_app(p, pk, iconos)
        if pega and estados and all(pega == pega_de_app(p, e.get('paquetes') or {}, e.get('iconos') or None) for e in estados):
            res.append((None, 'app: %s %s, igual que antes de limpiar' % (p, pega)))
        else:
            res.append((not pega, 'app: %s %s' % (p, pega) if pega else 'app: %s' % p))
    faltan = faltan_vitales(pk, antes)
    res.append((not faltan, 'imprescindibles en su sitio%s' % (': FALTAN ' + ', '.join(faltan) if faltan else '')))
    vueltos = sorted(p for p in quitados if pk.get(p, {}).get('presente') and pk[p]['activo'])
    fuera = set(quitados) | set(ya)
    if quitados:
        res.append((not vueltos, 'lo quitado sigue quitado (%d)%s' % (len(quitados), ': HAN VUELTO ' + ', '.join(vueltos) if vueltos else '')))
    if ya:
        otra_vez = sorted(p for p in ya if pk.get(p, {}).get('presente') and pk[p]['activo'])
        res.append((not otra_vez, 'lo que ya estaba desactivado sigue asi (%d)%s' % (
            len(ya), ': HAN VUELTO ' + ', '.join(otra_vez) if otra_vez else '')))
    if fuera:
        # un proceso es de lo quitado si se llama como el paquete o si corre con un uid que solo usa lo quitado
        # (hay procesos que no se llaman como su paquete)
        ps, us = insiste(procesos), insiste(uids)
        de_uid = {}
        for p, u in (us or {}).items():
            de_uid.setdefault(u, set()).add(p)
        solo_suyos = set(u for u, suyos in de_uid.items() if suyos <= fuera)
        vivos = sorted(set(n for u, n in (ps or []) if n.split(':')[0] in fuera or u in solo_suyos))
        ciego = ps is None or us is None
        res.append((not ciego and not vivos, 'lo quitado no tiene procesos en marcha%s' % (
            ': SIGUEN ' + ', '.join(vivos) if vivos else ' (no se pudo leer)' if ciego else '')))
    p1 = pid_sistema()
    time.sleep(15)
    p2 = pid_sistema()
    res.append((bool(p1) and p1 == p2, 'el sistema no se reinicia solo (system_server %s)' % (p1 if p1 == p2 else '%s -> %s' % (p1, p2))))
    alarma = insiste(rescate)
    res.append((alarma == [], 'sin modo de rescate de Android%s' % (': ' + ', '.join(alarma) if alarma else
                                                                    ' (no se pudo leer)' if alarma is None else '')))
    rc, bt = lee('settings get global bluetooth_on')
    res.append((None, 'Bluetooth (el mando): %s' % {'1': 'encendido', '0': 'APAGADO'}.get(bt, bt)))
    # tras reiniciar, todo el registro es de este arranque; sin reiniciar solo se juzga lo posterior a la limpieza.
    # Recien arrancado bastan dos caidas de cualquier app: Android deja de levantarla y no habra una tercera
    cuenta, graves = caidas_de_ahora(set() if tras_reinicio or vistas is None else vistas, lz, tk, perfil, fuera,
                                     otros=2 if tras_reinicio else 3)
    texto = ', '.join('%s x%d' % kv for kv in sorted((cuenta or {}).items())) or 'ninguna'
    if graves:
        texto += ' · PREOCUPAN: ' + ', '.join(graves)
    if cuenta is None:
        res.append((None if vistas is None and not tras_reinicio else False, 'caidas: no se pudo leer el registro'))
    elif tras_reinicio:
        res.append((not graves, 'caidas desde el arranque: %s' % texto))
    elif vistas is not None:
        res.append((not graves, 'caidas en el registro (preocupan las de despues de la limpieza): %s' % texto))
    else:
        res.append((None, 'caidas en el registro (puede haberlas de antes): %s' % texto))
    rc, out = lee('dumpsys window windows | grep -E "mCurrentFocus|mFocusedApp" | head -2')
    m = re.search(r'mCurrentFocus=\S+ \S+ ([^\s}]+)', out)
    res.append((None, 'en pantalla: %s' % (m.group(1) if m else '?')))
    return res


def cmd_comprueba(args):
    elige(args.aparato)
    perfil = carga_perfil(args.perfil) if args.perfil else None
    inf = info()
    copias = copias_de(serie_de(inf), inf.get('ro.product.model', ''))
    estados, quitados, ya, vistas = [carga_json(os.path.join(r, 'estado.json')) for r in copias], [], [], None
    antes = estados[0] if estados else None
    if copias:
        for r in copias:
            hecho = carga_json(os.path.join(r, 'hecho.json'))
            for p in hecho.get('paquetes', []):
                if p.get('resultado') in HECHAS and p['pkg'] not in quitados:
                    quitados.append(p['pkg'])
            ya += [p for p in hecho.get('ya', []) if isinstance(p, str) and NOMBRE_OK.fullmatch(p) and p not in ya]
            if vistas is None and isinstance(hecho.get('caidas'), list):
                # las de la limpieza mas antigua sin deshacer: otra posterior no tapa lo que se cayo entre medias
                vistas = set(tuple(c) for c in hecho['caidas'] if isinstance(c, list))
        ya = [p for p in ya if p not in quitados]
    if args.reinicia:
        faltan = faltan_vitales(paquetes_firme(), antes)
        if faltan:
            raise Fallo('No reinicio: faltan paquetes imprescindibles para el usuario (%s) y podria no arrancar. '
                        'Antes: python3 limpia_tv.py deshace' % ', '.join(faltan))
        # con algo cayendose una y otra vez, reiniciar puede acabar en la pantalla de Android que pide borrarlo todo
        alarma = insiste(rescate)
        if alarma is None:
            raise Fallo('No consigo leer las propiedades del aparato: no reinicio a ciegas. Repite.')
        if alarma:
            raise Fallo('No reinicio: Android esta en su modo de rescate (%s), algo se cae una y otra vez. '
                        'Antes: python3 limpia_tv.py deshace' % ', '.join(alarma))
        if vistas is not None:
            cuenta, graves = caidas_de_ahora(vistas, lanzador_firme(), teclado(), perfil, set(quitados) | set(ya))
            if cuenta is None:
                raise Fallo('No consigo leer el registro de caidas: no reinicio a ciegas. Repite.')
            if graves:
                raise Fallo('No reinicio: desde la limpieza se ha caido %s, y si es por lo quitado puede no arrancar '
                            'bien. Mira el detalle con «comprueba» sin --reinicia; para volver atras: python3 '
                            'limpia_tv.py deshace' % ', '.join(graves))
        objetivo = SERIE
        if ':' in objetivo:
            di('Aviso: este aparato va por red. Si tras reiniciar no arrancara, por red no se le puede reponer nada.')
        time.sleep(PAUSA_DISCO)                     # que lo ultimo que se quito este ya escrito en disco
        de_antes = arranque_id()
        di('Reiniciando %s...' % objetivo)
        adb('reboot', tiempo=30)
        cae = False
        for n in range(30):
            rc, out = lee('echo vivo', tiempo=8)
            cae = not (rc == 0 and 'vivo' in out)
            if cae:
                break
            time.sleep(3)
        if not cae and (de_antes is None or arranque_id() == de_antes):
            raise Fallo('Le he pedido reiniciar y sigue contestando: no se ha reiniciado.')
        time.sleep(15)
        como = espera_arranque(objetivo)
        if como != 'bien':
            raise Fallo('adb no contesta 6 minutos despues de reiniciar%s. Mira la tele: si se ve la pantalla de '
                        'inicio, ha arrancado y solo falta la conexion (repite «conecta»). Si se queda en el logo, '
                        'espera unos minutos y repite «conecta»; cuando conteste, «deshace».'
                        % (' (la tele pide permiso de depuracion)' if como == 'sin permiso' else ''))
        if de_antes and arranque_id() == de_antes:
            raise Fallo('El aparato contesta, pero es el mismo arranque de antes: no se ha reiniciado.')
        di('Ha arrancado. Espero un minuto a que se asiente...')
        time.sleep(60)
    res = comprueba(perfil, estados, quitados, tras_reinicio=args.reinicia, ya=ya, vistas=vistas)
    for ok, texto in res:
        di('  %s %s' % ({True: 'bien ', False: 'MAL  ', None: '  ·  '}[ok], texto))
    r = recursos()
    di('RAM libre: %s de %s MB · /data libre: %s MB · procesos: %s (%s de apps)' % (
        r.get('ram_libre_mb', '?'), r.get('ram_total_mb', '?'), r.get('datos_libre_mb', '?'),
        r.get('procesos', '?'), r.get('procesos_apps', '?')))
    if args.reinicia:
        di('Hay cosas que arrancan mas tarde: repite «comprueba» (sin --reinicia) pasados diez minutos.')
    return 1 if any(ok is False for ok, _ in res) else 0


# ---------------------------------------------------------------- resto de ordenes

def cmd_conecta(args):
    if args.ip:
        if not re.fullmatch(r'[0-9A-Za-z_.\-]+(:\d+)?', args.ip):
            raise Fallo('IP rara: %s' % args.ip)
        objetivo = args.ip if ':' in args.ip else args.ip + ':5555'
        rc, out = adb('connect', objetivo, serie=False, tiempo=20)
        di(out.strip())
        time.sleep(1)
    lista = aparatos()
    if not lista:
        di('Ningun aparato. En la tele: Ajustes > Informacion > 7 pulsaciones en «Compilacion»; despues, '
           'Opciones para desarrolladores > Depuracion USB.')
        return 1
    for a in lista:
        di('%s  %s  %s' % (a['serie'], a['estado'], a['extra']))
    elige(args.aparato or (args.ip.split(':')[0] if args.ip else None))
    pinta_cabecera({'info': info(), 'lanzador': lanzador(), 'teclado': teclado(), 'webview': webview(),
                    'recursos': recursos()})
    return 0


def cmd_estado(args):
    elige(args.aparato)
    estado = lee_estado()
    if args.json:
        di(json.dumps(estado, ensure_ascii=False, indent=1, sort_keys=True))
        return 0
    pinta_cabecera(estado)
    pk = estado['paquetes']
    pres = [p for p in pk if pk[p]['presente']]
    inst = sorted(p for p in pres if not pk[p]['sistema'])
    di('Paquetes: %d presentes (%d de sistema, %d instalados a mano) · %d ya quitados para el usuario · %d desactivados' % (
        len(pres), len(pres) - len(inst), len(inst), len(pk) - len(pres), len([p for p in pres if not pk[p]['activo']])))
    di('Instalados a mano:')
    for p in inst:
        di('    %-50s %s' % (p, pk[p]['instalador'] or 'sin instalador (APK suelto)'))
    return 0


def cmd_plan(args):
    perfil, estado, plan, ajustes = prepara(args)
    pegas = pegas_de(estado, perfil)
    if args.json:
        di(json.dumps({'estado': estado, 'perfil': perfil, 'plan': plan, 'ajustes': ajustes, 'pegas': pegas},
                      ensure_ascii=False, indent=1, sort_keys=True))
    else:
        pinta_plan(estado, perfil, plan, ajustes)
        for p in pegas:
            di('\nASI NO SE PODRIA APLICAR: %s' % p)
    return 1 if pegas else 0


def main(argv=None):
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument('--aparato', default=argparse.SUPPRESS, help='serie o IP del aparato, si hay mas de uno')
    ap = argparse.ArgumentParser(description='Limpieza de un Android TV por ADB, segun un perfil y con vuelta atras.')
    ap.add_argument('--aparato', default=None, help='serie o IP del aparato, si hay mas de uno conectado')
    sub = ap.add_subparsers(dest='orden')
    p = sub.add_parser('conecta', parents=[comun], help='conecta por red y dice que aparato es')
    p.add_argument('ip', nargs='?')
    p.set_defaults(f=cmd_conecta)
    p = sub.add_parser('estado', parents=[comun], help='que hay instalado, memoria y disco')
    p.add_argument('--json', action='store_true')
    p.set_defaults(f=cmd_estado)
    p = sub.add_parser('plan', parents=[comun], help='ensena que haria, sin tocar nada')
    p.add_argument('--perfil', required=True)
    p.add_argument('--con-riesgo', action='store_true', help='tambien lo que las listas quitan con riesgo alto')
    p.add_argument('--json', action='store_true')
    p.set_defaults(f=cmd_plan)
    p = sub.add_parser('aplica', parents=[comun], help='guarda una copia del estado y aplica el plan')
    p.add_argument('--perfil', required=True)
    p.add_argument('--con-riesgo', action='store_true')
    p.add_argument('--si', action='store_true', help='no preguntar')
    p.add_argument('--simula', action='store_true', help='ensenarlo todo y no tocar nada')
    p.add_argument('--sin-apk', action='store_true', help='no guardar el APK de las apps instaladas que se quitan')
    p.set_defaults(f=cmd_aplica)
    p = sub.add_parser('comprueba', parents=[comun], help='que sigue arrancando y con lo suyo')
    p.add_argument('--perfil')
    p.add_argument('--reinicia', action='store_true', help='reiniciar antes de comprobar')
    p.set_defaults(f=cmd_comprueba)
    p = sub.add_parser('deshace', parents=[comun], help='deja paquetes y ajustes como estaban antes de limpiar')
    p.add_argument('copia', nargs='?', help='carpeta de una copia (por defecto, todas las de este aparato sin deshacer)')
    p.add_argument('--fuerza', action='store_true', help='aunque la copia sea de otro aparato')
    p.set_defaults(f=cmd_deshace)
    args = ap.parse_args(argv)
    if not getattr(args, 'f', None):
        ap.print_help()
        return 2
    global REGISTRO
    try:
        return args.f(args)
    except Fallo as e:
        if REGISTRO:
            REGISTRO.write('ERROR: %s\n' % e)
        print('ERROR: %s' % e, file=sys.stderr)
        return 1
    finally:
        if REGISTRO:
            REGISTRO.close()
            REGISTRO = None


if __name__ == '__main__':
    sys.exit(main())
