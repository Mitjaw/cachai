/** Your recordings stay on your device. The server deletes audio right after
 * transcription and never serves it back, so playback in History comes from
 * IndexedDB in this browser (database "cachai", store "recordings"). */
const DB = "cachai";
const STORE = "recordings";

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE);
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
}

async function tx<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open();
  return new Promise((resolve, reject) => {
    const t = db.transaction(STORE, mode);
    const req = fn(t.objectStore(STORE));
    t.oncomplete = () => { db.close(); resolve(req.result); };
    t.onerror = () => { db.close(); reject(t.error); };
  });
}

export const saveRecording = (sessionId: number, blob: Blob) =>
  tx("readwrite", (s) => s.put(blob, sessionId)).catch(() => undefined);
export const getRecording = (sessionId: number) =>
  tx<Blob | undefined>("readonly", (s) => s.get(sessionId)).catch(() => undefined);
export const deleteRecording = (sessionId: number) =>
  tx("readwrite", (s) => s.delete(sessionId)).catch(() => undefined);
export function clearRecordings(): Promise<void> {
  return new Promise((resolve) => {
    const r = indexedDB.deleteDatabase(DB);
    r.onsuccess = r.onerror = r.onblocked = () => resolve();
  });
}
