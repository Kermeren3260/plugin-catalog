"""Valida y publica plugins del catálogo. Solo usa la biblioteca estándar.

  check <archivo.zip>   comprueba un paquete en local
  pack <carpeta> <destino>  crea <id>-<versión>.zip y lo comprueba
  validate              (Actions) valida el .zip de un issue y comenta el resultado
  publish               (Actions) publica un issue aprobado

Nunca ejecuta ni extrae a disco el contenido de los paquetes.
"""
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

CATALOG = Path("catalog.json")
TYPES = {"nuevo-apartado", "modificador"}
PERMISSIONS = {"files.read", "files.write", "microphone", "camera",
               "notifications", "clipboard", "network", "platform.read", "ai",
               "background"}
TEXT_LIMITS = {"name": 50, "author": 50, "summary": 140, "description": 2000}
REQUIRED = {"schema_version", "id", "version", "date", "type", "entry",
            "permissions", *TEXT_LIMITS}
OPTIONAL = {"size_bytes", "min_contract", "actions", "automation"}
ACTION_KEYS = {"name", "title", "description", "parameters", "ui", "ai"}
MAX_ACTIONS = 8
NATIVE = (".dex", ".jar", ".apk", ".aar", ".so")
NATIVE_MAGIC = (b"dex\n", b"\x7fELF")  # detecta .dex y .so renombrados
MAX_NESTING = 3

ATTACHMENT = re.compile(
    r"https://github\.com/user-attachments/files/\d+/[\w.\-%]+\.zip", re.A)
VERSION = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
                     r"(-[0-9A-Za-z]+([.-][0-9A-Za-z]+)*)?", re.A)
BAD_NAME = re.compile(
    r"^\.|keystore|\.(jks|p12|pfx|pem|key)$|^(id_rsa|id_ed25519|local\.properties"
    r"|google-services\.json|__macosx)$", re.I)
# Los prefijos inequívocos se buscan en cualquier posición (también en binarios);
# "/data/" solo como ruta absoluta, para no bloquear "./data/" ni URLs.
PRIVATE_PATH = re.compile(
    rb"/data/(?:data|user_de|local/tmp)/|/data/user/\d+/|/storage/emulated/\d"
    rb"|/storage/self/|/sdcard/|(?:(?<![\w.~/}\-])|(?<=file://))/data/")
SECRET = re.compile(
    rb"-----BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{36}"
    rb"|github_pat_[A-Za-z0-9_]{50}|(?:AKIA|ASIA)[0-9A-Z]{16}"
    rb"|AIza[0-9A-Za-z_\-]{35}|xox[abprs]-[0-9A-Za-z\-]{10}"
    rb"|(?<![\w\-])sk-[A-Za-z0-9_\-]{32}")

BOT = "github-actions[bot]"
MARK_OK = "<!-- plugin-validation ok sha256={} -->"
MARK_FAIL = "<!-- plugin-validation fail -->"


class PluginError(Exception):
    """Problema que se le puede explicar a quien envía el plugin."""


def quote(value):
    """Texto no confiable, apto para un comentario: sin menciones ni formato."""
    text = "".join(c if c.isprintable() and c != "`" else "?" for c in str(value))
    return f"`{text[:200] or ' '}`"


# --- Validación ---------------------------------------------------------------

def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PluginError(f"plugin.json repite el campo {quote(key)}")
        result[key] = value
    return result


def is_text(value, limit):
    return (isinstance(value, str) and bool(value.strip()) and len(value) <= limit
            and value.isprintable())


def action_errors(data):
    """Reglas de «actions» y «automation»."""
    errors = []
    actions = data.get("actions", [])
    if not isinstance(actions, list) or len(actions) > MAX_ACTIONS:
        return [f"`actions`: lista de hasta {MAX_ACTIONS} acciones"]
    names = []
    for a in actions:
        if not isinstance(a, dict) or not {"name", "title", "description"} <= a.keys() <= ACTION_KEYS:
            errors.append("`actions`: cada acción lleva name, title y description, y "
                          "opcionalmente parameters, ui y ai")
            continue
        names.append(a["name"])
        full = f"{str(data.get('id')).replace('-', '_')}__{a['name']}"
        if not (isinstance(a["name"], str) and re.fullmatch(r"[a-z][a-z0-9_]*", a["name"], re.A)
                and re.fullmatch(r"[a-z][a-z0-9_]{0,63}", full, re.A)):
            errors.append(f"acción {quote(a['name'])}: usa a-z, 0-9 y _; con el id no debe "
                          "pasar de 62 caracteres, y el id debe empezar por letra")
        if not is_text(a["title"], 40) or not is_text(a["description"], 500):
            errors.append(f"acción {quote(a['name'])}: title de 1 a 40 caracteres y "
                          "description de 1 a 500")
        schema = a.get("parameters", {"type": "object"})
        if (not isinstance(schema, dict) or schema.get("type") != "object"
                or len(json.dumps(schema, ensure_ascii=False)) > 4000):
            errors.append(f"acción {quote(a['name'])}: parameters debe ser un JSON Schema "
                          "de tipo object de hasta 4000 caracteres")
        if any(type(a.get(k, True)) is not bool for k in ("ui", "ai")):
            errors.append(f"acción {quote(a['name'])}: ui y ai son true o false")
    if len(set(map(str, names))) != len(names):
        errors.append("`actions`: nombres repetidos")

    background = "background" in (data.get("permissions") or [])
    if background and data.get("type") != "modificador":
        errors.append("`background`: solo para plugins de tipo `modificador`")
    if background != ("automation" in data):
        errors.append("`automation` y el permiso `background` van juntos")
    if "automation" in data:
        auto = data["automation"]
        if (not isinstance(auto, dict) or auto.keys() != {"action", "every_hours"}
                or auto["action"] not in names or type(auto["every_hours"]) is not int
                or not 1 <= auto["every_hours"] <= 168):
            errors.append("`automation`: action debe ser una acción declarada y "
                          "every_hours un entero de 1 a 168")
    return errors


def check_manifest(raw, files):
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys)
    except PluginError as error:
        return None, [str(error)]
    except (ValueError, RecursionError) as error:
        return None, [f"plugin.json no es JSON válido en UTF-8: {quote(error)}"]
    if not isinstance(data, dict):
        return None, ["plugin.json debe ser un objeto JSON"]

    errors = [f"falta el campo {quote(k)}" for k in sorted(REQUIRED - data.keys())]
    errors += [f"campo desconocido {quote(k)}"
               for k in sorted(data.keys() - REQUIRED - OPTIONAL)]

    def rule(key, valid, message):
        if key in data and not valid(data[key]):
            errors.append(f"{quote(key)}: {message}")

    def is_date(value):
        try:
            return date.fromisoformat(value).isoformat() == value
        except (TypeError, ValueError):
            return False

    rule("schema_version", lambda v: type(v) is int and v == 1, "debe ser 1")
    rule("id", lambda v: isinstance(v, str) and 3 <= len(v) <= 50
         and re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", v) and not v.startswith("ia-"),
         "3 a 50 caracteres: a-z, 0-9 y guiones simples; «ia-» está reservado")
    rule("min_contract", lambda v: type(v) is int and v >= 1, "debe ser un entero >= 1")
    rule("version", lambda v: isinstance(v, str) and len(v) <= 40
         and VERSION.fullmatch(v), "usa MAYOR.MENOR.PARCHE, por ejemplo 1.0.0")
    rule("date", is_date, "usa una fecha real AAAA-MM-DD")
    rule("size_bytes", lambda v: type(v) is int and v >= 0, "debe ser un entero >= 0")
    rule("type", lambda v: isinstance(v, str) and v in TYPES,
         "debe ser " + " o ".join(sorted(TYPES)))
    rule("entry", lambda v: isinstance(v, str) and v in files and v != "plugin.json",
         "debe ser la ruta de un archivo incluido en el .zip")
    rule("permissions", lambda v: isinstance(v, list)
         and all(isinstance(p, str) and p in PERMISSIONS for p in v)
         and len(set(v)) == len(v),
         "lista sin repetir de: " + ", ".join(sorted(PERMISSIONS)))
    for key, limit in TEXT_LIMITS.items():
        rule(key, lambda v, limit=limit, key=key: isinstance(v, str)
             and v.strip() and len(v) <= limit
             and all(c.isprintable() or (key == "description" and c in "\n\t")
                     for c in v),
             f"texto de 1 a {limit} caracteres, sin caracteres de control")
    return data, errors + action_errors(data)


def scan_archive(archive, errors, native, prefix="", depth=0):
    """Revisa nombres y contenido. Devuelve (archivos, plugin.json en bruto)."""
    files, manifest, seen = set(), None, set()
    for info in archive.infolist():
        name = info.orig_filename
        label = quote(prefix + name)
        parts = name.rstrip("/").split("/")
        if ("\\" in name or "\0" in name or re.match(r"[A-Za-z]:", name)
                or any(p in ("", ".", "..") for p in parts)):
            errors.append(f"{label}: ruta no segura")
            continue
        if stat.S_ISLNK(info.external_attr >> 16):
            errors.append(f"{label}: no se admiten enlaces simbólicos")
            continue
        if name.rstrip("/").lower() in seen:
            errors.append(f"{label}: nombre repetido")
            continue
        seen.add(name.rstrip("/").lower())
        if any(BAD_NAME.search(p) for p in parts):
            errors.append(f"{label}: archivo oculto o prohibido")
            continue
        if info.is_dir():
            continue
        if info.flag_bits & 0x1:
            errors.append(f"{label}: no se admiten archivos cifrados")
            continue

        data = archive.read(info)  # también comprueba el CRC
        files.add(name)
        if name == "plugin.json":
            manifest = data
        if name.lower().endswith(NATIVE) or data.startswith(NATIVE_MAGIC):
            native.append(prefix + name)
        if PRIVATE_PATH.search(data):
            errors.append(f"{label}: contiene una ruta privada del dispositivo")
        if SECRET.search(data):
            errors.append(f"{label}: contiene una clave o token")
        if zipfile.is_zipfile(io.BytesIO(data)):
            if depth >= MAX_NESTING:
                errors.append(f"{label}: demasiados archivos comprimidos anidados")
            else:
                with zipfile.ZipFile(io.BytesIO(data)) as inner:
                    scan_archive(inner, errors, native, f"{prefix}{name}!/", depth + 1)
    return files, manifest


def check_zip(path):
    """Devuelve un informe; el paquete es válido si report["errors"] está vacío."""
    raw = Path(path).read_bytes()
    report = {"size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
              "manifest": None, "native": [], "errors": []}
    errors = report["errors"]
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            files, manifest = scan_archive(archive, errors, report["native"])
    except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError,
            RuntimeError, EOFError, ValueError, OSError, zipfile.zlib.error) as error:
        errors.append(f"el .zip está dañado o no es compatible: {quote(error)}")
        return report
    if manifest is None:
        errors.append("falta plugin.json en la raíz del .zip")
    else:
        report["manifest"], found = check_manifest(manifest, files)
        errors += found
    return report


# --- Catálogo -----------------------------------------------------------------

def check_owner(catalog, plugin_id, publisher):
    for entry in catalog["plugins"]:
        if entry["id"] == plugin_id and entry["publisher"]["id"] != publisher["id"]:
            raise PluginError(f"el id {quote(plugin_id)} pertenece a otra cuenta; "
                              "elige otro id")


def load_catalog():
    return json.loads(CATALOG.read_text("utf-8"))


def upsert(catalog, entry):
    check_owner(catalog, entry["id"], entry["publisher"])
    others = [p for p in catalog["plugins"] if p["id"] != entry["id"]]
    catalog["plugins"] = sorted([*others, entry], key=lambda p: p["id"])
    catalog["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"
    CATALOG.write_text(text, "utf-8", newline="\n")


# --- GitHub -------------------------------------------------------------------

def run(*args, data=None, check=True):
    return subprocess.run(args, input=data, check=check, text=True,
                          encoding="utf-8", stdout=subprocess.PIPE)


class Issue:
    def __init__(self, event):
        self.repo = event["repository"]["full_name"]
        self.branch = event["repository"]["default_branch"]
        self.number = event["issue"]["number"]
        self.body = event["issue"]["body"] or ""
        user = event["issue"]["user"]
        self.publisher = {"login": user["login"], "id": user["id"]}
        self.api = f"repos/{self.repo}/issues/{self.number}"

    def comment(self, body):
        run("gh", "api", f"{self.api}/comments", "--input", "-",
            data=json.dumps({"body": body}))

    def close(self):
        run("gh", "api", "-X", "PATCH", self.api, "-f", "state=closed")

    def remove_approval(self):
        run("gh", "api", "-X", "DELETE", f"{self.api}/labels/approved", check=False)

    def validated_sha(self):
        """sha256 de la última validación, o None si falló o no existe."""
        lines = run("gh", "api", "--paginate", f"{self.api}/comments", "--jq",
                    f'.[] | select(.user.login == "{BOT}") | .body | @json').stdout
        sha = None
        for line in lines.splitlines():
            body = json.loads(line)
            if body.startswith(MARK_FAIL):
                sha = None
            elif match := re.match(MARK_OK.format("([0-9a-f]{64})"), body):
                sha = match[1]
        return sha

    def download(self, folder):
        urls = set(ATTACHMENT.findall(self.body))
        if len(urls) != 1:
            raise PluginError("adjunta exactamente un .zip arrastrándolo al formulario "
                              f"(encontrados: {len(urls)})")
        path = Path(folder, "plugin.zip")
        try:
            with urllib.request.urlopen(urls.pop(), timeout=60) as response:
                path.write_bytes(response.read())
        except OSError as error:
            raise PluginError(f"no se pudo descargar el .zip: {quote(error)}") from error
        return path


def error_list(errors):
    shown = "\n".join(f"- {e}" for e in errors[:50])
    extra = len(errors) - 50
    return shown + (f"\n- … y {extra} más" if extra > 0 else "")


def validate(issue):
    with tempfile.TemporaryDirectory() as folder:
        try:
            report = check_zip(issue.download(folder))
            if not report["errors"]:
                check_owner(load_catalog(), report["manifest"]["id"], issue.publisher)
            errors = report["errors"]
        except PluginError as error:
            errors = [str(error)]
    if errors:
        issue.comment(f"{MARK_FAIL}\n**El plugin no pasa la validación:**\n\n"
                      f"{error_list(errors)}\n\nEdita este issue con un `.zip` "
                      "corregido y se validará de nuevo.")
        return False
    m = report["manifest"]
    native = ", ".join(map(quote, report["native"][:20])) or "ninguno"
    if len(report["native"]) > 20:
        native += f" y {len(report['native']) - 20} más"
    issue.comment(
        f"{MARK_OK.format(report['sha256'])}\n**Validación correcta.** "
        "Pendiente de revisión por un mantenedor.\n\n"
        f"- Plugin: {quote(m['id'])} {quote(m['version'])}, tipo {quote(m['type'])}\n"
        f"- Tamaño: {report['size_bytes']} bytes\n"
        f"- SHA-256: `{report['sha256']}`\n"
        f"- Permisos: {', '.join(map(quote, m['permissions'])) or 'ninguno'}\n"
        f"- Código nativo: {native}\n\n"
        "Mantenedores: descargad y revisad el `.zip` antes de poner la etiqueta "
        "`approved`.")
    return True


def push_catalog(issue, entry):
    """Reintenta sobre la última versión de la rama si otra publicación se adelanta."""
    run("git", "config", "user.name", BOT)
    run("git", "config", "user.email",
        "41898282+github-actions[bot]@users.noreply.github.com")
    for _ in range(5):
        run("git", "fetch", "origin", issue.branch)
        run("git", "reset", "--hard", "FETCH_HEAD")
        upsert(load_catalog(), entry)
        run("git", "add", str(CATALOG))
        run("git", "commit", "-m",
            f"Publica {entry['id']} {entry['version']} (#{issue.number})")
        if run("git", "push", "origin", f"HEAD:{issue.branch}",
               check=False).returncode == 0:
            return
    raise PluginError("no se pudo actualizar catalog.json; revisa si la rama está "
                      "protegida y vuelve a aprobar el issue")


def publish(issue):
    expected = issue.validated_sha()
    if not expected:
        raise PluginError("no hay una validación correcta vigente")
    with tempfile.TemporaryDirectory() as folder:
        path = issue.download(folder)
        report = check_zip(path)
        if report["errors"]:
            raise PluginError("el .zip ya no pasa la validación")
        if report["sha256"] != expected:
            raise PluginError("el .zip cambió después de validarse")
        m = report["manifest"]
        check_owner(load_catalog(), m["id"], issue.publisher)

        # La huella en la etiqueta evita reemplazar descargas ya publicadas.
        tag = f"{m['id']}-v{m['version']}-{report['sha256'][:12]}"
        asset = path.rename(path.with_name(f"{m['id']}-{m['version']}.zip"))
        repo = ("--repo", issue.repo)
        if run("gh", "release", "view", tag, *repo, check=False).returncode == 0:
            run("gh", "release", "upload", tag, str(asset), "--clobber", *repo)
        else:
            run("gh", "release", "create", tag, str(asset), *repo,
                "--target", issue.branch, "--title", f"{m['id']} {m['version']}",
                "--notes", f"SHA-256: `{report['sha256']}`\n\nEnvío: #{issue.number}")

    keys = ("id", "name", "author", "version", "date", "type", "permissions", "summary",
            "description")
    entry = {k: m[k] for k in keys} | {
        "min_contract": m.get("min_contract", 1),
        "publisher": issue.publisher,
        "size_bytes": report["size_bytes"],
        "sha256": report["sha256"],
        "contains_native_code": bool(report["native"]),
        "download_url": f"https://github.com/{issue.repo}/releases/download/"
                        f"{tag}/{asset.name}",
    }
    order = ("id", "name", "author", "publisher", "version", "date", "size_bytes",
             "type", "download_url", "sha256", "permissions", "contains_native_code",
             "summary", "description", "min_contract")
    push_catalog(issue, {k: entry[k] for k in order})
    issue.comment(f"**Publicado:** {entry['download_url']}")
    issue.close()
    return True


def pack(folder, target):
    """El mismo contenido da siempre el mismo .zip (fechas fijas y orden alfabético)."""
    folder = Path(folder)
    m = json.loads((folder / "plugin.json").read_text("utf-8"))
    path = Path(target, f"{m['id']}-{m['version']}.zip")
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for file in sorted(p for p in folder.rglob("*") if p.is_file()):
            info = zipfile.ZipInfo(file.relative_to(folder).as_posix())
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, file.read_bytes())
    return path


def main(argv):
    if len(argv) == 3 and argv[0] == "pack":
        argv = ["check", str(pack(*argv[1:]))]
        print(argv[1])
    if len(argv) == 2 and argv[0] == "check":
        report = check_zip(argv[1])
        print(error_list(report["errors"]) or
              f"Válido\nsize_bytes: {report['size_bytes']}\nsha256: {report['sha256']}")
        return not report["errors"]
    if argv not in (["validate"], ["publish"]):
        sys.exit(__doc__)
    issue = Issue(json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text("utf-8")))
    if argv == ["validate"]:
        return validate(issue)
    try:
        return publish(issue)
    except Exception as error:
        reason = (str(error) if isinstance(error, PluginError)
                  else "error interno; consulta el registro de Actions")
        issue.remove_approval()
        issue.comment(f"**No se ha publicado:** {reason}.")
        raise


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1:]) else 1)
