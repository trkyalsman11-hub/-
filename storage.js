// Stands in for the services the page has inside Claude. Everything stays in this browser (IndexedDB).
(() => {
  const open = new Promise((ok, no) => {
    const q = indexedDB.open('saedan-docs', 1);
    q.onupgradeneeded = () => ['licenses', 'assets', 'kv'].forEach(s => q.result.createObjectStore(s));
    q.onsuccess = () => ok(q.result);
    q.onerror = () => no(q.error);
  });
  const tx = async (store, mode, fn) => {
    const d = await open;
    return new Promise((ok, no) => {
      const t = d.transaction(store, mode), r = fn(t.objectStore(store));
      t.oncomplete = () => ok(r && r.result);
      t.onerror = t.onabort = () => no(t.error);
    });
  };
  const all = async store => {
    const [keys, vals] = await Promise.all([tx(store, 'readonly', s => s.getAllKeys()), tx(store, 'readonly', s => s.getAll())]);
    return keys.map((k, i) => [k, vals[i]]);
  };
  navigator.storage?.persist?.();
  const urls = {}, watchers = new Set(), channel = 'BroadcastChannel' in window ? new BroadcastChannel('saedan-docs') : null;
  const link = (id, blob) => { if (!urls[id]) urls[id] = URL.createObjectURL(blob); };
  const notify = async () => {
    for (const [id, a] of await all('assets')) link(id, a.blob);
    const docs = (await all('licenses')).map(([id, r]) => ({ id, data: () => r }));
    watchers.forEach(w => w({ docs }));
  };
  const changed = async () => { await notify(); channel && channel.postMessage(1); };
  if (channel) channel.onmessage = notify;

  const services = {
    db: {
      collection: () => ({ onSnapshot(f, bad) { watchers.add(f); notify().catch(bad || (() => {})); return () => watchers.delete(f); } }),
      doc: path => {
        const id = path.split('/')[1];
        return {
          set: async r => { await tx('licenses', 'readwrite', s => s.put(r, id)); navigator.storage?.persist?.(); await changed(); },
          delete: async () => { await tx('licenses', 'readwrite', s => s.delete(id)); await changed(); },
        };
      },
    },
    assets: {
      upload: async blob => { const id = crypto.randomUUID(); await tx('assets', 'readwrite', s => s.put({ blob, name: blob.name || '' }, id)); link(id, blob); return { id }; },
      delete: id => tx('assets', 'readwrite', s => s.delete(id)),
    },
    downloads: {
      save: async ({ filename, data }) => {
        const a = document.createElement('a');
        a.href = URL.createObjectURL(data instanceof Blob ? data : new Blob([data]));
        a.download = filename; document.body.append(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 60000);
        return { status: 'saved' };
      },
    },
  };
  window.claude = { use: async name => services[name] || null };
  window.LOCAL = {
    url: id => urls[id] || '#',
    get: k => tx('kv', 'readonly', s => s.get(k)),
    put: (k, v) => tx('kv', 'readwrite', s => s.put(v, k)),
    all,
    async restore(records, files) {
      for (const [id, a] of files) { await tx('assets', 'readwrite', s => s.put(a, id)); link(id, a.blob); }
      for (const [id, r] of records) await tx('licenses', 'readwrite', s => s.put(r, id));
      await changed();
    },
  };
})();
