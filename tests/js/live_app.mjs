// The page shown right now. V1.2.1: the router gives every page an #app element of its own, so a test must not keep the first one.
export const app = new Proxy({}, {
  get(_, key) {
    const node = document.getElementById("app");
    const value = Reflect.get(node, key, node);
    return typeof value === "function" ? value.bind(node) : value;
  },
  set(_, key, value) { document.getElementById("app")[key] = value; return true; },
});
