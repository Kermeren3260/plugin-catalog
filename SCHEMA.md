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

Los nombres no dependen de Android: cada plataforma los traduce a los suyos.

> El código nativo (`.dex`, `.jar`, `.apk`, `.aar`, `.so`) está admitido, pero se ejecuta con todos los permisos de la app. Para él, `permissions` es una declaración, no una barrera.

## Contenido prohibido

- **Rutas privadas absolutas:** `/data/…`, `/storage/emulated/0/…`, `/storage/self/…`, `/sdcard/…`. Usa rutas relativas: `data/x.json`, no `/data/x.json`.
- **Credenciales:** claves privadas y tokens reconocibles de GitHub, AWS, Google, Slack u OpenAI/Anthropic.
- **Archivos ocultos o de claves:** todo lo que empiece por `.` (`.env`, `.git/`), `*keystore*`, `*.jks`, `*.p12`, `*.pfx`, `*.pem`, `*.key`, `id_rsa`, `id_ed25519`, `local.properties`, `google-services.json`, `__MACOSX/`.
- **Entradas peligrosas del `.zip`:** rutas absolutas o con `..`, barras invertidas, enlaces simbólicos, archivos cifrados y nombres repetidos (sin distinguir mayúsculas).

También se revisa el interior de los archivos comprimidos incluidos (`.jar`, `.apk`, `.zip`).

## Entrada en `catalog.json`

La genera el workflow; no se edita al publicar. Copia de `plugin.json` los campos `id`, `name`, `author`, `version`, `date`, `type`, `permissions` y `summary`, y añade:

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
```
