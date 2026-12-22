const status = document.getElementById("status");
const list = document.getElementById("plugins");

function add(parent, tag, text, className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  parent.append(node);
  return node;
}

fetch("catalog.json")
  .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
  .then(({ plugins }) => {
    status.textContent = plugins.length ? `Plugins: ${plugins.length}` : "Todavía no hay plugins publicados.";
    for (const p of plugins) {
      const item = add(list, "li", "");
      add(item, "h2", p.name);
      add(item, "p", p.summary);
      add(item, "p", `${p.author} · v${p.version} · ${p.date} · ${Math.ceil(p.size_bytes / 1024)} KB`, "meta");
      add(item, "p", `Permisos: ${p.permissions.join(", ") || "ninguno"}`, "meta");
      if (p.contains_native_code) add(item, "p", "Contiene código nativo: tendrá los mismos permisos que la app.");
      add(item, "a", "Descargar .zip").href = p.download_url;
    }
  })
  .catch((e) => { status.textContent = `No se pudo cargar el catálogo (${e.message}).`; });
