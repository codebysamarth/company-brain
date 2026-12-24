function createMemoryStorage(): Storage {
  const store = new Map<string, string>();
  return {
    get length() {
      return store.size;
    },
    clear: () => store.clear(),
    getItem: (key: string) => store.get(key) ?? null,
    key: (index: number) => Array.from(store.keys())[index] ?? null,
    removeItem: (key: string) => {
      store.delete(key);
    },
    setItem: (key: string, value: string) => {
      store.set(key, String(value));
    },
  };
}

if (typeof globalThis.window === "undefined") {
  const localStorage = createMemoryStorage();
  const sessionStorage = createMemoryStorage();
  (globalThis as any).window = {
    localStorage,
    sessionStorage,
    innerWidth: 1280,
    addEventListener: () => {},
    removeEventListener: () => {},
    location: { href: "http://localhost:5173/" },
  };
  (globalThis as any).localStorage = localStorage;
  (globalThis as any).sessionStorage = sessionStorage;
}
