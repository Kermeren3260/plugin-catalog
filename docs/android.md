# Integración en Android

> La app no carga código nativo y ejecuta los plugins en un WebView aislado. El código de abajo es la referencia mínima de descarga e instalación.

## Direcciones

| Uso | Dirección |
|---|---|
| Catálogo | `https://kermeren3260.github.io/plugin-catalog/catalog.json` |
| Catálogo de reserva | `https://raw.githubusercontent.com/Kermeren3260/plugin-catalog/main/catalog.json` |
| Web | `https://kermeren3260.github.io/plugin-catalog/` |
| Enviar un plugin | `https://github.com/Kermeren3260/plugin-catalog/issues/new?template=submit-plugin.yml` |
| Prefijo de toda descarga | `https://github.com/Kermeren3260/plugin-catalog/releases/download/` |

Todo es `GET` por HTTPS, sin claves ni inicio de sesión. **No incluyas ningún token de GitHub en la app.** Las descargas redirigen a otro dominio de GitHub: deja que el cliente HTTP siga las redirecciones y no fijes ese dominio.

| Respuesta | Qué hacer |
|---|---|
| `200` | Validar, guardar y guardar el `ETag` |
| `304` | Conservar la caché |
| Otra, o sin red | Probar la reserva; si también falla, conservar la caché |

Los cambios pueden tardar unos 10 minutos en verse por la caché de GitHub.

## Configuración

`AndroidManifest.xml`:

```xml
<uses-permission android:name="android.permission.INTERNET" />
```

Dependencias (usa las versiones actuales): `com.squareup.okhttp3:okhttp`, `org.jetbrains.kotlinx:kotlinx-serialization-json` con su plugin de Gradle y `androidx.work:work-runtime-ktx`.

## Catálogo: caché local y refresco

```kotlin
const val REPO = "Kermeren3260/plugin-catalog"
val CATALOG_URLS = listOf(
    "https://kermeren3260.github.io/plugin-catalog/catalog.json",
    "https://raw.githubusercontent.com/$REPO/main/catalog.json",
)
const val DOWNLOAD_PREFIX = "https://github.com/$REPO/releases/download/"

@Serializable
data class Catalog(
    @SerialName("schema_version") val schemaVersion: Int,
    @SerialName("updated_at") val updatedAt: String,
    val plugins: List<PluginEntry>,
)

@Serializable
data class Publisher(val login: String, val id: Long)

@Serializable
data class PluginEntry(
    val id: String,
    val name: String,
    val author: String,
    val publisher: Publisher,
    val version: String,
    val date: String,
    @SerialName("size_bytes") val sizeBytes: Long,
    val type: String,
    @SerialName("download_url") val downloadUrl: String,
    val sha256: String,
    val permissions: List<String>,
    @SerialName("contains_native_code") val containsNativeCode: Boolean,
    val summary: String,
)

val catalogJson = Json { ignoreUnknownKeys = true }

class CatalogRepository(context: Context, private val http: OkHttpClient) {
    private val file = AtomicFile(File(context.filesDir, "catalog.json"))
    private val prefs = context.getSharedPreferences("catalog", Context.MODE_PRIVATE)

    /** Muestra esto primero. Devuelve null si aún no hay caché válida. */
    suspend fun cached(): Catalog? = withContext(Dispatchers.IO) {
        runCatching { parse(file.readFully().decodeToString()) }.getOrNull()
    }

    /** Llama después, en segundo plano. Si falla, la caché queda intacta. */
    suspend fun refresh(): Catalog = withContext(Dispatchers.IO) {
        val current = cached()
        var failure: Exception? = null
        for (url in CATALOG_URLS) {
            try {
                return@withContext fetch(url, current)
            } catch (e: IOException) {
                failure = e
            } catch (e: IllegalArgumentException) { // JSON o esquema no válido
                failure = e
            }
        }
        throw IOException("No se pudo actualizar el catálogo", failure)
    }

    private fun fetch(url: String, current: Catalog?): Catalog {
        val request = Request.Builder().url(url).apply {
            val etag = prefs.getString("etag", null)
            // El ETag solo sirve para la dirección que lo generó.
            if (current != null && etag != null && prefs.getString("url", null) == url) {
                header("If-None-Match", etag)
            }
        }.build()
        http.newCall(request).execute().use { response ->
            if (response.code == 304 && current != null) return current
            if (!response.isSuccessful) throw IOException("HTTP ${response.code}")
            val text = response.body!!.string()
            val catalog = parse(text)
            val out = file.startWrite()
            try {
                out.write(text.toByteArray())
                file.finishWrite(out)
            } catch (e: IOException) {
                file.failWrite(out)
                throw e
            }
            prefs.edit().putString("url", url)
                .putString("etag", response.header("ETag")).apply()
            return catalog
        }
    }

    private fun parse(text: String) = catalogJson.decodeFromString<Catalog>(text)
        .also { require(it.schemaVersion == 1) { "schema_version no compatible" } }
}

class CatalogWorker(context: Context, params: WorkerParameters) :
    CoroutineWorker(context, params) {
    override suspend fun doWork() = try {
        CatalogRepository(applicationContext, OkHttpClient()).refresh()
        Result.success()
    } catch (e: IOException) {
        Result.retry()
    }
}

fun scheduleCatalogRefresh(context: Context) {
    val work = PeriodicWorkRequestBuilder<CatalogWorker>(12, TimeUnit.HOURS)
        .setConstraints(Constraints(requiredNetworkType = NetworkType.CONNECTED))
        .build()
    WorkManager.getInstance(context).enqueueUniquePeriodicWork(
        "catalog-refresh", ExistingPeriodicWorkPolicy.KEEP, work)
}
```

En la pantalla **Comunidad**:

```kotlin
viewModelScope.launch {
    repository.cached()?.let { state.value = it }
    runCatching { repository.refresh() }.onSuccess { state.value = it }
}
```

## Instalación, snapshot y rollback

Antes de llamar a `install`, muestra `permissions` y pide confirmación. Si `containsNativeCode` es `true`, avisa de que el plugin tendrá los mismos permisos que la app.

```kotlin
class PluginInstaller(context: Context, private val http: OkHttpClient) {
    private val root = File(context.filesDir, "plugins").apply { mkdirs() }
    private val cache = context.cacheDir

    suspend fun install(entry: PluginEntry): File = withContext(Dispatchers.IO) {
        require(ID.matches(entry.id)) // se usa como nombre de carpeta
        require(entry.downloadUrl.startsWith(DOWNLOAD_PREFIX))
        val zip = File.createTempFile("plugin", ".zip", cache)
        val staging = File(root, ".staging-${entry.id}")
        try {
            download(entry, zip)
            staging.deleteRecursively()
            extract(zip, staging)
            verifyManifest(entry, staging)
            activate(entry.id, staging)
        } finally {
            zip.delete()
            staging.deleteRecursively()
        }
    }

    /** Llama si el plugin falla al iniciarse. false: no había versión anterior. */
    fun rollback(id: String): Boolean {
        require(ID.matches(id))
        val snapshot = File(root, ".snapshot-$id")
        File(root, id).deleteRecursively()
        return snapshot.exists() && snapshot.renameTo(File(root, id))
    }

    private fun download(entry: PluginEntry, zip: File) {
        val digest = MessageDigest.getInstance("SHA-256")
        val request = Request.Builder().url(entry.downloadUrl).build()
        http.newCall(request).execute().use { response ->
            if (!response.isSuccessful) throw IOException("HTTP ${response.code}")
            zip.outputStream().use { out ->
                val total = copy(response.body!!.byteStream(), entry.sizeBytes) { buffer, n ->
                    digest.update(buffer, 0, n)
                    out.write(buffer, 0, n)
                }
                if (total != entry.sizeBytes) throw IOException("Tamaño incorrecto")
            }
        }
        val actual = digest.digest().joinToString("") { "%02x".format(it) }
        if (actual != entry.sha256) throw IOException("SHA-256 incorrecto")
    }

    private fun extract(zip: File, target: File) {
        val base = target.canonicalPath + File.separator
        var remaining = MAX_EXTRACTED
        ZipFile(zip).use { archive ->
            if (archive.size() > MAX_FILES) throw IOException("Demasiados archivos")
            for (item in archive.entries()) {
                val file = File(target, item.name)
                if (!(file.canonicalPath + File.separator).startsWith(base)) {
                    throw IOException("Ruta no segura")
                }
                if (item.isDirectory) { file.mkdirs(); continue }
                file.parentFile!!.mkdirs()
                file.outputStream().use { out ->
                    remaining -= copy(archive.getInputStream(item), remaining) { buffer, n ->
                        out.write(buffer, 0, n)
                    }
                }
                file.setReadOnly() // necesario para cargar código nativo
            }
        }
    }

    private fun verifyManifest(entry: PluginEntry, folder: File) {
        val manifest = Json.parseToJsonElement(File(folder, "plugin.json").readText()).jsonObject
        val permissions = manifest.getValue("permissions").jsonArray.map { it.jsonPrimitive.content }
        if (manifest.getValue("id").jsonPrimitive.content != entry.id ||
            manifest.getValue("version").jsonPrimitive.content != entry.version ||
            permissions != entry.permissions
        ) throw IOException("plugin.json no coincide con el catálogo")
    }

    private fun activate(id: String, staging: File): File {
        val target = File(root, id)
        val snapshot = File(root, ".snapshot-$id")
        if (target.exists()) {
            snapshot.deleteRecursively()
            if (!target.renameTo(snapshot)) throw IOException("No se pudo crear el snapshot")
        }
        if (!staging.renameTo(target)) {
            snapshot.renameTo(target)
            throw IOException("No se pudo activar el plugin")
        }
        return target
    }

    private inline fun copy(input: InputStream, limit: Long, write: (ByteArray, Int) -> Unit): Long {
        val buffer = ByteArray(64 * 1024)
        var total = 0L
        input.use {
            while (true) {
                val n = it.read(buffer)
                if (n < 0) return total
                total += n
                if (total > limit) throw IOException("Tamaño excedido")
                write(buffer, n)
            }
        }
    }

    private companion object {
        val ID = Regex("[a-z0-9]+(-[a-z0-9]+)*")
        const val MAX_EXTRACTED = 100L * 1024 * 1024
        const val MAX_FILES = 2000
    }
}
```

Guarda con cada plugin instalado su `version` y su `sha256`. Hay actualización cuando el `sha256` del catálogo es distinto, porque un autor puede volver a publicar la misma versión.

Una vez instalado, carga el archivo `entry` de `plugin.json` desde `filesDir/plugins/<id>/`, sin red.
