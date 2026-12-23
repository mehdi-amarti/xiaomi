# Cómo se hace la guía

`fichero_guia.py` junta varias guías públicas (XMLTV) en una sola, en la que cada canal lleva los nombres exactos de
`listas/canales.json` (con su HD, 4K, SD, B…). Así el reproductor los casa solos, sin asignar canal a canal. Solo usa Python, sin
instalar nada.

`python3 fichero_guia.py --sale guia.xml.gz --copia copia --informe`

- `listas/fuentes.json`: de dónde se saca, por orden de preferencia. Todas se renuevan solas en su web.
- `listas/canales.json`: los nombres exactos de los canales. Los de Tivify y Pluto van aparte: cogen antes su propia guía.
- `listas/parejas.json`: los que no salen por el nombre (`[[fuente, guía]]`) y los que no tienen guía (`null`).

Si un canal cambia de nombre o entra uno nuevo, se añade en `listas/canales.json` tal cual sale en el reproductor. Al guardar el
cambio, GitHub rehace la guía.

## Qué hace por su cuenta

- Casa por el nombre sin la calidad; también los nombres que han perdido las tildes («Runtime Acci»).
- Añade a cada canal las demás calidades: si mañana sale «La Septima FHD», ya tiene guía.
- Pone en hora la guía que sale corrida (OpenEPG va una hora atrasada en invierno), comparándola con las demás.
- Si una guía se acaba o deja de renovarse, sigue con otra que diga lo mismo.
- Descarta el relleno: «Programa a determinar» o el nombre del canal todo el día, si hay otra mejor.
- Con `--copia`, si una web no contesta usa lo que bajó la última vez. Si falla media lista, no pisa el fichero anterior.

## Pruebas

`for f in pruebas/prueba_*.py; do python3 $f; done`
