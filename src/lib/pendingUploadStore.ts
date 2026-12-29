export interface PendingUploadRecord {
  assetId: string;
  sessionId: string;
  ownerId: string;
  segmentId: string;
  contentType: string;
  partSizeBytes: number;
  blob: Blob;
  createdAt: number;
  expiresAt: number;
}

const DATABASE_NAME = "voicestudio-upload-recovery";
const STORE_NAME = "pending-uploads";
const DATABASE_VERSION = 1;
export const PENDING_UPLOAD_TTL_MS = 24 * 60 * 60 * 1000;

function openDatabase(): Promise<IDBDatabase> {
  if (typeof indexedDB === "undefined") {
    return Promise.reject(new Error("This browser does not support temporary upload recovery storage."));
  }
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DATABASE_NAME, DATABASE_VERSION);
    request.onupgradeneeded = () => {
      const database = request.result;
      if (!database.objectStoreNames.contains(STORE_NAME)) {
        database.createObjectStore(STORE_NAME, { keyPath: "assetId" });
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error("Could not open local upload recovery storage."));
    request.onblocked = () => reject(new Error("Local upload recovery storage is busy in another tab."));
  });
}

function withStore<T>(
  mode: IDBTransactionMode,
  operation: (store: IDBObjectStore, resolve: (value: T) => void, reject: (reason?: unknown) => void) => void,
): Promise<T> {
  return openDatabase().then((database) => new Promise<T>((resolve, reject) => {
    const transaction = database.transaction(STORE_NAME, mode);
    let result: T | undefined;
    let resultReady = false;
    const setResult = (value: T) => {
      result = value;
      resultReady = true;
    };
    operation(transaction.objectStore(STORE_NAME), setResult, reject);
    transaction.oncomplete = () => {
      database.close();
      if (resultReady) resolve(result as T);
      else reject(new Error("Local upload recovery transaction completed without a result."));
    };
    transaction.onerror = () => {
      database.close();
      reject(transaction.error ?? new Error("Local upload recovery storage failed."));
    };
    transaction.onabort = () => {
      database.close();
      reject(transaction.error ?? new Error("Local upload recovery storage was interrupted."));
    };
  }));
}

export function savePendingUpload(record: PendingUploadRecord): Promise<void> {
  return withStore("readwrite", (store, resolve, reject) => {
    const request = store.put(record);
    request.onsuccess = () => resolve();
    request.onerror = () => reject(request.error ?? new Error("Could not save the temporary audio recovery copy."));
  });
}

export async function listPendingUploads(ownerId: string, now = Date.now()): Promise<PendingUploadRecord[]> {
  const records = await withStore<PendingUploadRecord[]>("readwrite", (store, resolve, reject) => {
    const request = store.getAll();
    request.onsuccess = () => resolve(request.result as PendingUploadRecord[]);
    request.onerror = () => reject(request.error ?? new Error("Could not read pending upload recovery records."));
  });
  const owned: PendingUploadRecord[] = [];
  for (const record of records) {
    if (record.expiresAt <= now) {
      await deletePendingUpload(record.assetId);
    } else if (record.ownerId === ownerId) {
      owned.push(record);
    }
  }
  return owned.sort((a, b) => a.createdAt - b.createdAt);
}

export function deletePendingUpload(assetId: string): Promise<void> {
  return withStore("readwrite", (store, resolve, reject) => {
    const request = store.delete(assetId);
    request.onsuccess = () => resolve();
    request.onerror = () => reject(request.error ?? new Error("Could not remove the temporary audio recovery copy."));
  });
}

export async function clearPendingUploads(ownerId?: string): Promise<void> {
  const records = await withStore<PendingUploadRecord[]>("readonly", (store, resolve, reject) => {
    const request = store.getAll();
    request.onsuccess = () => resolve(request.result as PendingUploadRecord[]);
    request.onerror = () => reject(request.error ?? new Error("Could not inspect local upload recovery records."));
  });
  for (const record of records) {
    if (!ownerId || record.ownerId === ownerId) await deletePendingUpload(record.assetId);
  }
}
