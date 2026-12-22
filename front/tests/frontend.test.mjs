import { test, after } from "node:test";
import assert from "node:assert/strict";
import { createServer } from "vite";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";

const vite = await createServer({
  ssr: { resolve: { externalConditions: ["module-sync", "import"] } },
  configFile: false, esbuild: { jsx: "automatic" },
  server: { middlewareMode: true, hmr: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const load = path => vite.ssrLoadModule("/src/" + path);
const { useCartStore: cart } = await load("store/cartStore.ts");
const { useAuthStore: auth } = await load("store/authStore.ts");

test("signup renders all registered fields", async () => {
  const { default: Signup } = await load("pages/SignupPage.tsx");
  const html = renderToStaticMarkup(createElement(MemoryRouter, null, createElement(Signup)));
  for (const name of ["fullName", "email", "password", "confirmPassword", "agreeToTerms"]) {
    assert.ok(html.includes('name="' + name + '"'), name);
  }
});

test("guest transfer, server quantities, checkout failures and logout", async t => {
  const product = { id: "cake", name: "Cake", price: "12.50" };
  let saved, quantity = 0, attempts = 0;
  const messages = [];
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: {
    getItem: () => saved, setItem: (_, value) => { saved = value; },
  } });
  globalThis.alert = message => messages.push(message);
  const input = { full_name: "Test User", phone_number: "09123456789",
    city: "Tehran", payment_method: "cash", delivery_address: "Example street" };
  t.mock.method(globalThis, "fetch", async (url, init) => {
    const path = new URL(url, "http://localhost").pathname;
    const body = init.body && JSON.parse(init.body);
    assert.equal(init.credentials, "include");
    switch (init.method + " " + path) {
      case "GET /api/cart/":
        return Response.json({ items: quantity ? [{ id: 99, product, quantity }] : [] });
      case "POST /api/cart/items/":
        assert.equal(body.product_id, product.id);
        quantity += body.quantity;
        break;
      case "PATCH /api/cart/items/cake/": quantity = body.quantity; break;
      case "DELETE /api/cart/items/cake/": quantity = 0; break;
      case "POST /api/orders/create/":
        assert.deepEqual(body, input);
        if (++attempts === 1) return Response.json({ error: "Try again" }, { status: 400 });
        quantity = 0;
        break;
      default: assert.fail(path);
    }
    return Response.json({});
  });
  const state = cart.getState;
  auth.getState().clearUser();
  await state().addItem(product, 2);
  assert.equal(quantity, 0);
  auth.getState().setUser({ id: "customer" });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(quantity, 2);
  assert.deepEqual(JSON.parse(saved).state.items, []);
  await state().updateQuantity("cake", 3);
  assert.equal(state().getTotalPrice(), 37.5);
  await state().removeItem("cake");
  assert.equal(state().items.length, 0);
  await state().addItem(product);
  quantity = 2;
  assert.equal(await state().checkout(input), false);
  assert.equal(attempts, 0);
  assert.equal(await state().checkout(input), false);
  assert.equal(messages.at(-1), "Try again");
  assert.equal(state().getTotalItems(), 2);
  const placing = state().checkout(input);
  assert.equal(await state().checkout(input), false);
  assert.equal(await placing, true);
  assert.equal(state().items.length, 0);
  await state().addItem(product);
  auth.getState().clearUser();
  assert.equal(state().items.length, 0);
});

test("Google login and cancellation send authenticated POSTs", async t => {
  const { googleLogin } = await load("service/auth.service.ts");
  const { cancelOrder } = await load("service/order.service.ts");
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(init.credentials, "include");
    assert.equal(init.method, "POST");
    calls.push([new URL(url, "http://localhost").pathname, init.body]);
    return Response.json({});
  });
  await googleLogin({ credential: "test" });
  await cancelOrder(42);
  assert.deepEqual(calls, [
    ["/api/auth/google/", JSON.stringify({ credential: "test" })],
    ["/api/orders/42/cancel/", undefined],
  ]);
});

test("both Place Order buttons submit the delivery form", async () => {
  const { default: Cart } = await load("pages/CartPage.tsx");
  const html = renderToStaticMarkup(createElement(MemoryRouter, null, createElement(Cart)));
  assert.match(html, /<form id="delivery"/);
  assert.match(html, /<button form="delivery" type="submit"/);
  assert.equal(html.match(/type="submit"/g)?.length, 2);
});

test("cakes paginate by ten, preserve page URLs and hide single-page controls", async () => {
  const { default: Grid } = await load("components/products/ProductGrid.tsx");
  const render = (count, page) => {
    const products = Array.from({ length: count }, (_, id) => ({
      id: String(id), name: "Cake " + id, image: "/cake.jpg", reviews: { count: 0 },
    }));
    return renderToStaticMarkup(createElement(MemoryRouter, {
      initialEntries: ["/cakes?page=" + page],
    }, createElement(Grid, { products })));
  };
  const first = render(20, 1);
  assert.equal(first.match(/Add to Cart/g).length, 10);
  assert.match(first, /href="\/cakes\?page=2"/);
  const second = render(20, 2);
  assert.equal(second.match(/Add to Cart/g).length, 10);
  assert.doesNotMatch(second, /alt="Cake 0"/);
  assert.match(second, /alt="Cake 19"/);
  assert.equal(render(11, 2).match(/Add to Cart/g).length, 1);
  assert.doesNotMatch(render(10, 1), /Product pages/);
  assert.match(render(20, 99), /alt="Cake 0"/);
});
