# Catálogo de plugins

Catálogo gratuito de plugins de la comunidad. La lista está en [`catalog.json`](catalog.json), se puede ver en la [web](https://kermeren3260.github.io/plugin-catalog/) y los `.zip` se descargan desde GitHub Releases, sin servidores propios.

## Publicar un plugin

1. Copia [`docs/templates/plugin.json`](docs/templates/plugin.json), edítalo según [`SCHEMA.md`](SCHEMA.md) y comprímelo con tus archivos. `plugin.json` va en la raíz del `.zip`.
2. Abre un issue con la plantilla **Enviar un plugin** y arrastra el `.zip`.
3. En unos minutos un bot comenta el resultado. Si hay errores, edita el issue con el `.zip` corregido.
4. Un mantenedor lo revisa y lo aprueba. El bot crea el Release, actualiza el catálogo y cierra el issue.

Para actualizar un plugin, repite el proceso con el mismo `id` **desde la misma cuenta de GitHub**.

## Usar el catálogo desde la app Android

```text
https://kermeren3260.github.io/plugin-catalog/catalog.json
```

1. Muestra al instante el último catálogo guardado en el dispositivo.
2. Refresca en segundo plano al abrir **Comunidad** y cada 12 horas, con `If-None-Match`.
3. Si la red falla o el JSON no es válido, conserva la caché.
4. Al instalar, comprueba tamaño y SHA-256 antes de abrir el `.zip`. Después, el plugin se carga solo en local.

Direcciones, código Kotlin, snapshot y rollback: [`docs/android.md`](docs/android.md).

## Mantenimiento

### Configuración del repositorio

- Las etiquetas `plugin-submission` y `approved` deben existir: activan el workflow.
- GitHub Pages publica la raíz de `main`. El workflow pide un despliegue nuevo tras cada publicación.
- Si proteges `main`, permite una excepción para GitHub Actions; si no, no podrá actualizar el catálogo.

### Aprobar un envío

La validación automática **no detecta código malicioso**. Descarga el `.zip`, revisa su contenido y sus permisos, y comprueba que el último comentario del bot es correcto y corresponde a ese SHA-256. Después pon la etiqueta `approved`. Puede hacerlo cualquiera con rol *triage* o superior.

### Retirar un plugin

Borra su entrada de `catalog.json` y su Release. Esto impide nuevas descargas, pero no lo elimina de los dispositivos donde ya está instalado.
