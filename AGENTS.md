# Sistema de Inventario de Bomberos

> **Antes de empezar:** leer también `MEMORY.md` (estado del proyecto, historial de sesiones, trucos del entorno y pendientes). Este archivo tiene las reglas; el otro tiene el estado.

## Objetivo
Sistema para controlar el inventario de **elementos** de los bomberos (casacas, pantalones, botas, cascos, guantes...). Cada elemento tiene un código único, estado y historial de asignación. Los bomberos pueden reportar daños; solo el encargado de ropería puede cambiar estados y asignar prendas. Incluye las planillas anuales **"CONTROL DE ROPA"** (una por control a un bombero) con precarga desde inventario e impresión/PDF, proveedores, **panel de alertas** (reportes abiertos, stock mínimo, bomberos sin elementos, **garantías y vencimientos**), **detalle de elemento con historial**, **listado "qué tiene cada bombero"**, **etiquetas imprimibles con el código**, **tipos de elemento configurables** (en planilla / stock mínimo) y **respaldos automáticos de la base**.

> **Wording:** en toda la UI (títulos, botones, flashes) se dice **"elemento"**, nunca "prenda". En código (modelos, rutas, columnas, variables) se mantiene `prenda`.

## Stack
- Python 3 + Flask
- Flask-SQLAlchemy (SQLite)
- Flask-Login
- Bootstrap 5 (CDN)
- python-dotenv
- openpyxl (exportación Excel)

## Cómo correr (desarrollo)
```powershell
bomberosInventario\Scripts\Activate.ps1
pip install -r requirements.txt
python seed.py
python run.py
```
Luego abrir `http://localhost:5000` o, desde otra PC del cuartel, `http://<IP-del-servidor>:5000`.

## Reglas de negocio (no romperlas)
1. **Roles:** `BOMBERO` y `ENCARGADO_ROPERIA`. No hay Admin por ahora (el encargado se crea con un script de seed). **Accesos de los bomberos:** los crea/edita **solo el encargado** desde Personal → `Crear/Editar acceso` (`/personal/<id>/acceso`): rol fijo `BOMBERO`, usuario en minúsculas (mín. 3, único), contraseña mín. 6 caracteres y **no se guarda en texto plano**. El login **bloquea** si el usuario está desactivado **o** si su ficha de personal está inactiva. Desactivar la ficha desactiva también el acceso; **reactivar la ficha NO reactiva el acceso** (hay que activarlo desde Editar acceso). La columna "Acceso al sistema" y los botones de alta/baja son solo visibles para el encargado; `?inactivos=1` en `/personal/` muestra las fichas dadas de baja con opción de reactivar.
2. **Autorización server-side:** solo `ENCARGADO_ROPERIA` puede crear prendas, asignar/devolver, cambiar estados y resolver reportes de daño. Ocultar botones no es seguridad.
3. **Estados de prenda (enum cerrado):** `DISPONIBLE`, `RESERVA`, `DAÑADA`, `EN_REPARACION`, `EN_PROCESO`, `EN_GARANTIA`, `BAJA_DESTRUIDA`. Nunca texto libre.
   - `DISPONIBLE`: en buen estado, lista para usar
   - `RESERVA`: gastada pero no destruida, sirve en situaciones críticas
   - `EN_PROCESO` / `EN_GARANTIA`: los pone el encargado (o el flujo de reportes/garantías)
4. **Asignación es historial:** una prenda tiene una asignación vigente (fecha fin NULL) y un historial. Nunca guardar `id_bombero_actual` en la prenda.
5. **Reporte de daño:** ciclo `PENDIENTE → EN_PROCESO → EN_GARANTIA → RESUELTO` (`TRANSICIONES_REPORTE` en `roperia.py`). Solo el encargado lo mueve de estado, y en cada transición puede escribir un **mensaje libre** (campo "Mensaje (opcional)" en `/ropa/reportes`) que se guarda en `historial_estado`. Al cambiar el estado del reporte, **el estado del elemento se sincroniza solo** (EN_PROCESO/EN_GARANTIA) dejando entrada en `historial_estado` con el mensaje incluido. **Al pasar a RESUELTO hay que elegir el desenlace** (campo `resultado`, desplegable "Resultado" al lado del botón) y es eso lo que define el estado final del elemento: `REPARADO → DISPONIBLE` (por defecto si no viene nada o viene inválido), `NO_REPARABLE → DAÑADA` (sigue en inventario, ya no se asigna) o `DESTRUIDO → BAJA_DESTRUIDA` (sale del stock y de las alertas; la UI pide confirmación). Si el desenlace deja el elemento sin uso (DAÑADA/BAJA_DESTRUIDA) **se cierra también la asignación vigente** para que no quede "entregado" al bombero. Un elemento ya `BAJA_DESTRUIDA` nunca se resucita (el reporte igual cierra). El desenlace se guarda en `reporte_dano.resultado` y se muestra como texto legible (`resultado_etiqueta`, inyectado en todas las plantillas vía context processor) en la lista de reportes, el detalle del elemento y "Mis reportes" del bombero.
6. **No asignar prendas en `RESERVA`, `DAÑADA`, `EN_REPARACION` o `BAJA_DESTRUIDA`.** Solo se asignan prendas `DISPONIBLE`.
7. **Planillas CONTROL DE ROPA:** solo `ENCARGADO_ROPERIA` puede ver, crear, editar, imprimir y borrar (`/planillas`). Se permiten varias por bombero por año (recontroles). Cada ítem guarda `descripcion` como **snapshot**: las planillas históricas no cambian si se renombra un tipo. La precarga llena `control_nro`/`talle`/`del_cuartel` desde las asignaciones vigentes del bombero. El catálogo de tipos se filtra por `tipo_prenda.en_planilla`; al editar se preservan los ítems que quedaron fuera del catálogo (y se renumeran). **Imágenes por planilla** (`/planillas/<id>/imagenes`, solo encargado): evidencia de la devolución del material cuando el bombero se va. Modelo `PlanillaImagen`, archivos en `instance/planillas_img/<planilla_id>/` con **nombre generado** (`uuid.ext`, nunca el del cliente) y servidos por una ruta autorizada (`send_file` + `solo_encargado`). Validación server-side: formatos JPG/PNG/WEBP/GIF, **máx 8 MB** por archivo y **máx 10 fotos** por planilla (se avisa por archivo rechazado). Borrar la planilla borra también sus fotos del disco. **No salen al imprimir** (decisión del usuario: solo en pantalla). El botón 📷 en la lista muestra el conteo con un badge.
8. **Impresión:** es con el diálogo del navegador (`window.print()` → papel o "Guardar como PDF"), sin PDF server-side. La plantilla `planillas/imprimir.html` NO extiende `base.html` (es un layout A4 autónomo).
9. **Proveedores:** entidad propia (`/proveedores`, solo encargado). Cada prenda tiene `proveedor_id` **opcional** (nullable). Si un proveedor tiene prendas asociadas, borrarlo lo da de baja en lugar de eliminarlo (conserva el vínculo).
10. **La alta NUNCA asigna:** ni `/ropa/agregar` ni la carga masiva asignan a un bombero (se probó y se revertió). La asignación se hace siempre desde `/ropa/asignar`, que acepta **selección múltiple** (`prenda_ids`). La lista muestra **todos los elementos sin asignación vigente y no dados de baja** (`_elementos_sin_asignar()`), en cualquier estado, para poder **filtrar por texto, estado y talla**; solo los `DISPONIBLE` se pueden marcar (los demás salen **deshabilitados**) y el POST los rechaza igual ("no está DISPONIBLE" / "ya está asignado"). Los ya asignados no aparecen como opción. En el inventario, un elemento asignado lleva el badge **ASIGNADA** junto al estado (el estado sigue siendo `DISPONIBLE`: asignar no lo cambia). Solo bomberos **activos**; un elemento ya asignado no se duplica (la vigente se respeta). *(La función "equipo esencial" se eliminó: elegía ropa sin mirar tallas.)*
11. **Panel de alertas** (`/panel`, solo encargado): **presentación en dos secciones** — *"Requiere atención"* (filas accionables con icono y un botón: reportes abiertos, vencidos, stock mínimo, por vencer, garantía vencida, bomberos sin elementos, sin fecha de fabricación; si no hay nada, mensaje "Todo en orden") e *"Información"* (últimas novedades, bomberos sin elementos, garantías y vencimientos, respaldo). Arriba, **una línea de resumen** (total / dañados / vencidos / por vencer / reportes / bomberos sin elementos) en lugar de tarjetas de colores. Las filas se arman en `index()` como `filas_accion`; los destinos usan los filtros de `/ropa/inventario-imprimir`. El stock cuenta prendas **no dadas de baja**.
12. **Detalle de prenda** (`/ropa/detalle/<id>`): datos, historial de estados, quién la tuvo (asignaciones) y reportes de daño. Es la vista de historial; el código en el inventario enlaza ahí.
13. **Listado por bombero** (`/ropa/por-bombero`): todos los bomberos activos con sus prendas vigentes, con resumen e impresión (`window.print()`).
14. **Respaldos** (`/panel/respaldos`): copia consistente vía API de `sqlite3`, se guardan con timestamp y se conservan solo los **últimos 10** (`MAX_BACKUPS = 10`, poda automática después de cada creación). **Carpeta configurable** desde la misma página (`POST /panel/respaldos/ubicacion`): se crea si no existe, se verifica escritura real, los respaldos existentes se **mueven** a la nueva ubicación y la elección se guarda en `instance/respaldos_config.json` (si el archivo está corrupto se cae a la predeterminada `instance/backups/`; hay acción para restablecerla). Uno automático al arrancar si el último tiene >24h (`_respaldo_automatico` en `create_app()`; nunca frena el arrancar), más creación y descarga manual (con validación anti path-traversal).
15. **Tipos de elemento** (`/ropa/tipos`, solo encargado): CRUD de `TipoPrenda` con `stock_minimo` y **`en_planilla`** (si es False el tipo no aparece en las planillas). No se puede borrar un tipo con elementos asociados (se avisa en vez de romper).
16. **Garantía y vencimiento:** `prenda.garantia_hasta` se carga a mano; `prenda.fecha_fabricacion` también y el **vencimiento se calcula** = fabricación + `VIDA_UTIL_ANIOS` (10 años), nunca se ingresa. Propiedades: `en_garantia` (hoy ≤ garantía_hasta), `estado_vencimiento` (`VENCIDO` / `POR_VENCER` ≤30 días). Formatos de fecha en formularios: `dd/mm/aaaa`, `yyyy-mm-dd` o solo el año (`_parse_fecha`).
17. **Envíos a garantía** (`EnvioGarantia`): desde el detalle → "Enviar a garantía" (bloquea si ya hay un envío `PENDIENTE`). El elemento pasa a `EN_GARANTIA`. En `/ropa/garantias` se registra el regreso: `RESUELTO` → elemento vuelve a `DISPONIBLE`, `RECHAZADO` → pasa a `DAÑADA`. Todo el ciclo queda en el historial del detalle (`envios_garantia`). **Regla 10 sigue vigente acá:** no asignar un elemento `EN_GARANTIA`.
18. **Etiquetas** (`/ropa/etiquetas`, solo encargado): **solo texto** (código grande, tipo, talla — sin QR ni código de barras, decisión del usuario). Se llega con los filtros de la página o con los checkboxes del inventario ("Imprimir etiquetas (N)" → `?ids=`). La salida usa `window.print()` con `@media print` (`.no-print` oculta el resto).
19. **Novedades / mensajes (historial):** el encargado deja mensajes de dos formas, ambas quedan en `historial_estado`: (a) al **cambiar el estado** (`/ropa/<id>/cambiar-estado`, campo "Observación") y al **avanzar un reporte** (campo "Mensaje" en `/ropa/reportes`); (b) con **"Agregar novedad"** en el detalle (`POST /ropa/<id>/nota`), que registra una entrada con `estado_anterior == estado_nuevo` **sin cambiar el estado**. La página **`/ropa/historial`** ("Novedades", solo encargado, link en el menú) muestra el historial global de todos los elementos (últimas 200) con filtro `?q=` por código o texto; el panel tiene la tarjeta **"Últimas novedades"** (5) con enlace "Ver todo". Los bomberos no pueden ver `/ropa/historial` ni crear notas.
20. **Inventario imprimible** (`/ropa/inventario-imprimir`, solo encargado): listado en A4 para mostrar a la comisión, **PDF vía `window.print()`** (sigue la regla 8, sin PDF server-side). Filtros combinables por GET: `estado` (múltiple), `venc` (`vencidos`/`por_vencer`/`garantia`), `tipo_id`, `asignado` (`si`/`no`), `bombero_id`, `q`. Los vencimientos se filtran **en Python** porque son propiedades calculadas; los elementos **sin `fecha_fabricacion` quedan fuera del filtro de vencidos** y se avisan en el resumen. Imprime encabezado (fecha + filtros aplicados) y resumen (total, dañados, en proceso/garantía, vencidos, por vencer, garantía vencida). Se llega desde el botón "Imprimir inventario" del inventario (hereda el filtro de estado actual).

## Estructura de carpetas
```
run.py                  # Entry point
requirements.txt        # Dependencias
seed.py                 # Script de siembra inicial
.env                    # Variables de entorno
AGENTS.md               # Este archivo (reglas de negocio)
MEMORY.md               # Memoria de sesión: estado, historial, entorno, pendientes

app/                    # Paquete principal
├── __init__.py         # App factory + _migraciones_livianas (ALTER TABLE) + _respaldo_automatico
├── config.py           # Configuración
├── extensions.py       # db, login_manager
├── models/             # Modelos SQLAlchemy (usuario, personal, prenda, planilla)
├── routes/             # Blueprints (auth, personal, roperia, bombero, planillas, proveedores, panel)
├── templates/          # Plantillas Jinja2
├── static/             # CSS, JS, imágenes
└── utils/              # backup.py (respaldos de SQLite)

instance/               # Base de datos SQLite + backups/ (respaldos) + planillas_img/ (fotos de planillas)
```

## Convenciones
- Nombres de variables y clases en inglés (estándar Python/Flask).
- Rutas en español para usuarios (ej. `/ropa/asignar`, `/ropa/reportar-dano`).
- Tablas y columnas en snake_case.
- Todos los cambios de estado quedan registrados en `historial_estado`.
- Importar desde `app.*` (ej. `from app.models import Prenda`).