# Limpieza de Android TV (Xiaomi Mi Box S)

Quita por ADB lo que sobra en un Android TV: publicidad, recomendaciones, telemetría y apps de fábrica. Sin root y sin instalar
nada en el aparato.

- **Lo de fábrica se desactiva** (`pm disable-user --user 0`): no se borra nada y se vuelve a activar con `deshace` o desde
  Ajustes > Apps de la tele. También lo de fábrica que llegó por la tienda (Xiaomi TV+): desinstalado, la tienda lo puede traer otra vez.
- **Lo instalado a mano se desinstala, con sus datos,** solo si el perfil lo dice. Antes guarda su APK en `copias/`.
- Lo de fábrica que no está en la lista se deja como está. Lo imprescindible (lanzador, teclado, ajustes, Wi-Fi, Bluetooth,
  servicios de Google) no se toca aunque un perfil lo pida.

**Dónde se ha probado:** en dos Mi Box S (modelo MIBOX4) con Android 9, compilación PI.3933; con otra, el plan avisa. El perfil para
teles Xiaomi (`tv`) solo se ha ensayado con listados de paquetes, nunca en una tele. Quitar cosas de un aparato siempre tiene algún
riesgo: mira antes el `plan` y úsalo bajo tu responsabilidad.

## Antes de empezar

1. En el ordenador, Python 3.9 o posterior (hecho y probado en macOS) y esta carpeta: «Code» > «Download ZIP».
2. `adb`, que va en las [platform-tools de Google](https://developer.android.com/tools/releases/platform-tools). Vale el que ya tengas
   instalado, o descomprimirlas aquí dentro, en `herramientas/`.
3. Una copia de seguridad, fuera del aparato, de lo que te importe (en TiviMate, sus listas y ajustes). Con `mibox`, lo que se
   desinstala pierde sus datos; y si el aparato no arrancara, la única salida sería restablecerlo de fábrica.
4. En el aparato: Ajustes > Preferencias del dispositivo > Información > pulsar 7 veces «Compilación», y luego Opciones para
   desarrolladores > Depuración USB. La primera vez sale en la tele un aviso para permitir el ordenador. **Ojo:** mientras la
   depuración está encendida, el puerto USB de la Mi Box S no da corriente (ni red por cable, ni teclado, ni disco) y ADB queda
   abierto en la red de casa. Si algo deja de ir, apaga la depuración.

## Uso

Desde esta carpeta. `IP` es la dirección del aparato en la red de casa (en sus ajustes de red).

| Qué | Orden |
|---|---|
| Conectar | `python3 limpia_tv.py conecta IP` |
| Ver qué haría (no toca nada) | `python3 limpia_tv.py plan --perfil mibox2 --aparato IP` |
| Limpiar | `python3 limpia_tv.py aplica --perfil mibox2 --aparato IP` |
| Comprobar | `python3 limpia_tv.py comprueba --perfil mibox2 --aparato IP` |
| Comprobar, reiniciando | `python3 limpia_tv.py comprueba --perfil mibox2 --reinicia --aparato IP` |
| Dejarlo como estaba | `python3 limpia_tv.py deshace --aparato IP` |

`aplica` enseña el plan y pide confirmación (con `--simula`, lo enseña y no toca nada; con `--si`, no pregunta). Va paso a paso: tras
cada paquete mira que el aparato sigue en pie (lanzador, sistema, modo de rescate de Android y lo que se haya caído) y, si algo va mal,
repone ese paquete y para. Si fue casualidad, se repite la misma orden y sigue por donde iba. Código de salida: 0 bien; 1 parado o algo
mal (entonces no reiniciar: mirar qué dice y, en la duda, `deshace`); 3 aplicado, con algo sin hacer.

Cada limpieza deja una carpeta en `copias/` con cómo estaba todo, lo hecho, los APK y el registro. `deshace` la necesita: no la borres.
Lleva el número de serie y los ajustes del aparato: no la publiques.

`comprueba` mira que arranca, que siguen su lanzador, su teclado y sus apps, que lo quitado sigue quitado y sin procesos, y que nada se
cae una y otra vez. Conviene repetirlo diez minutos después de reiniciar, pasados unos días y después de iniciar sesión en Google: la
tienda o el actualizador pueden reactivar algo.

## Perfiles

- `mibox`: Mi Box S. **Solo se quedan TiviMate y VLC: desinstala todo lo demás que hayas puesto tú,** salvo lo que esté en uso como
  lanzador, teclado o servicio de accesibilidad.
- `mibox2`: Mi Box S. Se quedan Netflix, YouTube, Prime Video y todo lo que hayas puesto tú.
- `tv`: tele Xiaomi. Se quedan Netflix y todo lo que hayas puesto tú; quita la publicidad, la telemetría y otras apps de fábrica,
  también YouTube y Prime Video. Sin probar en una tele.

Los dos de la Mi Box S quitan además lo que sigue. Si usas algo, pon su paquete en `se_quedan` de un perfil tuyo; si ya lo has quitado,
actívalo en Ajustes > Apps:

- La voz del mando: `com.google.android.katniss` y `com.google.android.speech.pumpkin`.
- Enviar desde el móvil (Chromecast): `com.google.android.apps.mediashell`. Alguna app lo necesita para reproducir (se ha visto con Stremio).
- El lector de pantalla TalkBack: `com.google.android.marvin.talkback`. Si está encendido, no se quita.
- El salvapantallas de fotos de Google: `com.google.android.backdrop`. Queda el de colores de Android, o el que
  hayas elegido tú. Si lo reactivas, vuelve a elegirlo como salvapantallas.
- Las actualizaciones de firmware: `com.xiaomi.mitv.updateservice` y `com.mitv.download.service`.

Para hacer un perfil propio, copia uno en `perfiles/`: `mibox2` si es otra Mi Box S y `tv` si es cualquier otro aparato (en una tele hay
cosas de riesgo alto que los de la Mi Box S quitan sin más). Cambia:

- `nombre`: letras sin acento, cifras, `-` y `_`. Y `que`, su descripción.
- `solo_en`: en qué aparatos vale (modelo, nombre en clave o número de serie: salen con `conecta`).
- `se_quedan`: los nombres de los paquetes salen en el `plan`.
- `a_mano`: lo que adb no puede hacer y hay que hacer en la tele. Sale al final del plan.

Con dos cajas iguales, crea `copias/aparatos.json`, que ata cada perfil a la suya para no aplicarlo a la otra por error:
`{"mibox": ["NÚMERO DE SERIE"]}`.

## Los anuncios del inicio

El anuncio grande de arriba («Patrocinado») lo pone el propio lanzador de Google y no tiene interruptor. En las dos Mi Box S probadas se
fue volviendo a la versión de fábrica del lanzador (2.1.3), que no lo tiene; con otra compilación, la de fábrica es otra y no está
comprobado. Si adb está en `herramientas/`, escribe `herramientas/platform-tools/adb` donde pone `adb`; con más de un aparato
conectado, `adb -s IP:5555`.

1. Guarda la versión puesta: `adb shell pm path com.google.android.tvlauncher` y `adb pull` de cada APK que salga.
2. Play Store > Ajustes > Actualizar apps automáticamente > «No actualizar»: si no, la tienda lo vuelve a poner.
3. `adb shell pm uninstall com.google.android.tvlauncher`: quita la actualización y queda la de fábrica. Se pierde el orden del inicio
   (favoritas y filas).
4. En el inicio, «Personalizar canales»: apaga todas las filas y las vistas previas de vídeo y de audio.

Para deshacerlo: `adb install-multiple -r` con los APK guardados. Con la tienda sin actualizar sola, las apps se actualizan a mano; el
lanzador («Android TV Home»), mejor no.

## Si algo falla después

- **Play Store pide iniciar sesión y no deja:** reactiva `com.google.android.partnersetup` y `com.google.android.tvrecommendations`
  (Ajustes > Apps, o `deshace`), inicia sesión y vuelve a limpiar.
- **Actualizar el firmware** (también a Android 12): primero `deshace`, que repone también el actualizador de Xiaomi, y reinicia. Ya
  actualizado, `plan` y `aplica` otra vez: cambian los paquetes.

## Al acabar

Apaga la depuración USB en Opciones para desarrolladores.

## De dónde sale la lista

`listas/paquetes.json` lleva una ficha por paquete: qué es, qué se hace con él en cada perfil, el riesgo, qué pasa al quitarlo y por qué se
queda. Lo de riesgo alto solo se quita con `--con-riesgo`. Conoce los 90 paquetes de la Mi Box S y 215 más de otras teles, cajas y sticks
Xiaomi (Android 9 a 14). Lo de fábrica que no conoce sale en el plan como «no están en las listas» y se queda como está.

Está hecha con los datos de las listas públicas, cruzados y revisados; los textos son propios. Gracias a quienes las hacen:

- [cleanyourtv](https://github.com/Gathin23/cleanyourtv): la base. Su lista de la Mi Box S está probada en cinco cajas con esta misma compilación.
- [Universal Android Debloater NG](https://github.com/Universal-Debloater-Alliance/universal-android-debloater-next-generation),
  [tv-detox](https://github.com/Ansub/tv-detox) y otras, para lo que la primera no cubre.
- Los listados de otros aparatos con los que se prueba (`pruebas/otros_xiaomi.json`), de
  [cleanyourtv-app](https://github.com/udhaykumarbala/cleanyourtv-app/issues), [xiaomi-tv-debloat](https://github.com/AlPeFe/xiaomi-tv-debloat) y
  [Serwy-Launcher](https://github.com/lastcodeb/Serwy-Launcher).

Los avisos de licencia, en `listas/LICENCIAS.txt`.

## Pruebas

En macOS o Linux: `for f in pruebas/prueba_*.py; do python3 $f; done`. Usan un adb de mentira (`pruebas/adb_falso.py`): no tocan ningún
aparato.
