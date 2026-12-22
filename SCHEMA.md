# Especificación de plugins (`schema_version: 1`)

Fuente de verdad para personas y modelos de IA. La aplica [`scripts/plugin_tool.py`](scripts/plugin_tool.py); si cambias una, cambia la otra.

## Paquete

Un plugin es un `.zip` con `plugin.json` **en la raíz** (no dentro de una carpeta):

```text
mi-plugin.zip
├── plugin.json      obligatorio
├── index.html       archivo indicado en "entry"
└── assets/          opcional
```

## `plugin.json`

JSON en UTF-8, sin comentarios. Un campo desconocido o repetido hace fallar la validación.
Plantilla: [`docs/templates/plugin.json`](docs/templates/plugin.json).

| Campo | Tipo | Obligatorio | Regla |
|---|---|---|---|
| `schema_version` | entero | sí | `1` |
| `id` | texto | sí | 3 a 50 caracteres: `a-z`, `0-9` y guiones simples. No cambia entre versiones |
| `name` | texto | sí | 1 a 50 caracteres |
| `author` | texto | sí | 1 a 50 caracteres. Nombre visible, no acredita identidad |
| `version` | texto | sí | `MAYOR.MENOR.PARCHE`, con sufijo opcional: `1.2.0`, `1.2.0-beta.1` |
| `date` | texto | sí | Fecha real `AAAA-MM-DD` |
| `size_bytes` | entero ≥ 0 | no | Orientativo. El catálogo usa siempre el tamaño real del `.zip` |
| `type` | texto | sí | `nuevo-apartado` (añade una pantalla) o `modificador` (cambia algo existente) |
| `entry` | texto | sí | Ruta relativa, dentro del `.zip`, del archivo que inicia el plugin |
| `permissions` | lista de textos | sí | Valores de la tabla siguiente, sin repetir. `[]` si no necesita ninguno |
| `summary` | texto | sí | 1 a 140 caracteres. Se muestra en el catálogo |
| `description` | texto | sí | 1 a 2000 caracteres |
| `min_contract` | entero ≥ 1 | no | Versión mínima del contrato de la app. Por defecto `1`, la actual |
| `actions` | lista | no | Hasta 8 acciones. Ver [Acciones](#acciones) |
| `automation` | objeto | no | Solo `modificador`, junto con el permiso `background`. Ver [Segundo plano](#segundo-plano) |

### Permisos

| Valor | Permite |
|---|---|
| `files.read` | Leer archivos que elija el usuario |
| `files.write` | Guardar archivos donde elija el usuario |
| `microphone` | Grabar audio |
| `camera` | Usar la cámara |
| `notifications` | Mostrar notificaciones |
| `clipboard` | Leer o escribir el portapapeles |
| `network` | Conectarse a Internet |
| `platform.read` | Leer materias y actividades, sin poder entregar |
| `ai` | Consultar a la IA vinculada por el usuario |
| `background` | Ejecutarse en segundo plano. Solo `modificador` |

Los nombres no dependen de Android: cada plataforma los traduce a los suyos.

> La app no instala plugins con código nativo (`.dex`, `.jar`, `.apk`, `.aar`, `.so`) y todavía no ofrece `camera`.

### Acciones

El usuario las lanza con un botón y su IA vinculada puede pedirlas. La app pide permiso cada vez que lo hace una IA, salvo que el usuario elija «Permitir siempre».

| Campo | Obligatorio | Regla |
|---|---|---|
| `name` | sí | `a-z`, `0-9` y `_`. Sumado al `id`, 62 caracteres como máximo. El `id` debe empezar por letra |
| `title` | sí | Texto del botón, 1 a 40 caracteres |
| `description` | sí | Qué hace y cuándo usarla, 1 a 500 caracteres. La lee la IA |
| `parameters` | no | JSON Schema de tipo `object`, hasta 4000 caracteres |
| `ui` | no | `false` para no mostrar botón. Úsalo si hay parámetros obligatorios |
| `ai` | no | `false` para no ofrecerla a la IA |

### Segundo plano

`"automation": { "action": "revisar", "every_hours": 12 }` ejecuta una acción sin parámetros cada 1 a 168 horas. Empieza apagada y la enciende el usuario. Android puede retrasarla.

## API para el plugin

El plugin es una página web aislada. Con `<script src="/aula.js"></script>` dispone de `aula`; con `<link rel="stylesheet" href="/aula.css">`, del tema activo (`--text`, `--muted`, `--card`, `--border`, `--accent`, `--on-accent`, `--error`, `--radius`, `--border-width`, y las clases `.card`, `.muted` y `.secondary`). No pongas un fondo opaco: el de la app se ve detrás.

Todas las funciones son asíncronas y lanzan un error con un mensaje para el usuario.

| Función | Permiso | Notas |
|---|---|---|
| `aula.action(nombre, función)` | | Implementa una acción. Debe llamarse al cargar la página |
| `aula.files.pick(mime)` | `files.read` | Devuelve `{id, name, size}` o `null`. Solo en pantalla. Hasta 25 MB |
| `aula.files.text(archivo)` | | Contenido de un archivo elegido, hasta 2 MB |
| `aula.files.create(nombre, texto)` | `files.write` | Crea un archivo temporal |
| `aula.files.save(archivo)` | `files.write` | El usuario elige dónde. Solo en pantalla |
| `aula.docx.toPdf(archivo)` | `files.read` | Devuelve el PDF como archivo |
| `aula.audio.start()`, `aula.audio.stop()` | `microphone` | Solo en pantalla. `stop` devuelve un M4A |
| `aula.storage.get(clave)`, `.set(clave, valor)` | | Hasta 1 MB. No uses `localStorage` |
| `aula.platform.activities()` | `platform.read` | `{id, course, name, instructions, due, state}`. `due` en milisegundos o `null`; `state`: `pendiente`, `atrasada` o `entregada` |
| `aula.platform.courses()` | `platform.read` | Nombres de las materias |
| `aula.ai.ask(texto)` | `ai` | Hasta 20 por ejecución. Puede gastar saldo del usuario |
| `aula.notify(título, texto)` | `notifications` | Cada aviso reemplaza al anterior del plugin |
| `aula.card(título, texto)` | | Tarjeta en Plataforma. Solo `modificador`. `aula.card(null)` la quita |
| `aula.clipboard.write(texto)` | `clipboard` | Solo en pantalla |

Ejemplos completos en [`plugins/`](plugins).

Un plugin que no carga en 15 segundos, lanza un error al cargar, no implementa una acción declarada o se bloquea queda desactivado. Si era una actualización recién instalada, vuelve la versión anterior.

## Contenido prohibido

- **Rutas privadas absolutas:** `/data/…`, `/storage/emulated/0/…`, `/storage/self/…`, `/sdcard/…`. Usa rutas relativas: `data/x.json`, no `/data/x.json`.
- **Credenciales:** claves privadas y tokens reconocibles de GitHub, AWS, Google, Slack u OpenAI/Anthropic.
- **Archivos ocultos o de claves:** todo lo que empiece por `.` (`.env`, `.git/`), `*keystore*`, `*.jks`, `*.p12`, `*.pfx`, `*.pem`, `*.key`, `id_rsa`, `id_ed25519`, `local.properties`, `google-services.json`, `__MACOSX/`.
- **Entradas peligrosas del `.zip`:** rutas absolutas o con `..`, barras invertidas, enlaces simbólicos, archivos cifrados y nombres repetidos (sin distinguir mayúsculas).

También se revisa el interior de los archivos comprimidos incluidos (`.jar`, `.apk`, `.zip`).

## Entrada en `catalog.json`

La genera el workflow; no se edita al publicar. Copia de `plugin.json` los campos `id`, `name`, `author`, `version`, `date`, `type`, `permissions`, `summary`, `description` y `min_contract` (`1` si falta), y añade:

| Campo | Contenido |
|---|---|
| `publisher` | `login` e `id` numérico de la cuenta de GitHub que envió el plugin. Solo esa cuenta puede actualizarlo |
| `size_bytes` | Tamaño real del `.zip` |
| `sha256` | Huella real del `.zip`, en hexadecimal y minúsculas |
| `contains_native_code` | `true` si el validador encuentra `.dex`, `.jar`, `.apk`, `.aar` o `.so`, por extensión o, en `.dex` y `.so`, también por contenido. No se declara en `plugin.json` |
| `download_url` | Descarga directa desde GitHub Releases |

La raíz contiene `schema_version` (entero), `updated_at` (UTC, ISO 8601) y `plugins` (una entrada por `id`, con la última versión publicada).

Ejemplo con los dos plugins predeterminados. El tamaño y las huellas son ficticios:

```json
[
  {
    "id": "docx-to-pdf-lite",
    "name": "Conversor DOCX a PDF",
    "author": "Kermeren3260",
    "publisher": {
      "login": "Kermeren3260",
      "id": 128950532
    },
    "version": "1.0.0",
    "date": "2026-12-22",
    "size_bytes": 0,
    "type": "nuevo-apartado",
    "download_url": "https://github.com/Kermeren3260/plugin-catalog/releases/download/docx-to-pdf-lite-v1.0.0-000000000000/docx-to-pdf-lite-1.0.0.zip",
    "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
    "permissions": [
      "files.read",
      "files.write"
    ],
    "contains_native_code": false,
    "summary": "Convierte documentos DOCX a PDF en el propio dispositivo."
  },
  {
    "id": "audio-recorder-lite",
    "name": "Grabador de Audio",
    "author": "Kermeren3260",
    "publisher": {
      "login": "Kermeren3260",
      "id": 128950532
    },
    "version": "1.0.0",
    "date": "2026-12-22",
    "size_bytes": 0,
    "type": "nuevo-apartado",
    "download_url": "https://github.com/Kermeren3260/plugin-catalog/releases/download/audio-recorder-lite-v1.0.0-000000000000/audio-recorder-lite-1.0.0.zip",
    "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
    "permissions": [
      "microphone",
      "files.write"
    ],
    "contains_native_code": false,
    "summary": "Graba audio y lo guarda en el dispositivo, sin conexión."
  }
]
```

## Comprobar antes de enviar

Con Python 3.10 o posterior, sin dependencias:

```sh
python scripts/plugin_tool.py check mi-plugin.zip
python scripts/plugin_tool.py pack plugins/docx-to-pdf-lite salida
```
