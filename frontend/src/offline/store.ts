// Stockage local du téléphone (IndexedDB) pour le hors connexion (lot S5). Une seule base, une table clé -> valeur ;
// chaque clé commence par l'identifiant de l'élève (« u:<id>: ») : sur un appareil partagé, les données de chacun
// restent séparées et s'effacent séparément.

const DB_NAME = "neorys-offline";
const STORE = "kv";
let opening: Promise<IDBDatabase> | null = null;

function open(): Promise<IDBDatabase> {
  if (!opening) {
    opening = new Promise((resolve, reject) => {
      if (typeof indexedDB === "undefined") return reject(new Error("IndexedDB indisponible"));
      const req = indexedDB.open(DB_NAME, 1);
      req.onupgradeneeded = () => req.result.createObjectStore(STORE);
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    opening.catch(() => (opening = null));
  }
  return opening;
}

function run<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest): Promise<T> {
  return open().then(
    (db) =>
      new Promise<T>((resolve, reject) => {
        const req = fn(db.transaction(STORE, mode).objectStore(STORE));
        req.onsuccess = () => resolve(req.result as T);
        req.onerror = () => reject(req.error);
      }),
  );
}

export const idb = {
  get: <T>(key: string) => run<T | undefined>("readonly", (s) => s.get(key)).catch(() => undefined),
  set: (key: string, value: unknown) => run<IDBValidKey>("readwrite", (s) => s.put(value, key)).then(() => undefined),
  del: (key: string) => run<undefined>("readwrite", (s) => s.delete(key)),
  /** Clés qui commencent par `prefix`. */
  keys: (prefix: string) =>
    run<IDBValidKey[]>("readonly", (s) => s.getAllKeys(IDBKeyRange.bound(prefix, prefix + "\uffff"))).then((k) => k.map(String)).catch(() => [] as string[]),
};

// ------------------------------------------------------------------ élève courant
const UID_KEY = "neorys.offline.uid";

/** L'élève connecté sur ce téléphone (null pour un enseignant : rien n'est gardé hors connexion pour lui). */
export const offlineUser = {
  get: () => localStorage.getItem(UID_KEY),
  set: (id: string | null) => (id ? localStorage.setItem(UID_KEY, id) : localStorage.removeItem(UID_KEY)),
};

export const userKey = (uid: string, ...parts: string[]) => ["u", uid, ...parts].join(":");

/** Efface tout ce que ce téléphone garde pour un élève : pages, chapitre téléchargé et, si `withQueue`, les
 * réponses pas encore envoyées. */
export async function clearUserData(uid: string, withQueue: boolean): Promise<void> {
  const keys = await idb.keys(userKey(uid, ""));
  const kept = [userKey(uid, "queue", ""), userKey(uid, "exam-attempt", "")]; // travaux pas encore envoyés
  await Promise.all(keys.filter((k) => withQueue || !kept.some((p) => k.startsWith(p))).map((k) => idb.del(k)));
}
