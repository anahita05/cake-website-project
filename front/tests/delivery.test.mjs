import test from "node:test";
import assert from "node:assert/strict";
import { JSDOM } from "jsdom";
import { createServer } from "vite";
import { act, createElement } from "react";

test("checkout fills profile fields without replacing recipient edits", async (t) => {
  const dom = new JSDOM("<main></main>", { url: "http://localhost/cart" });
  const { window } = dom;
  Object.assign(globalThis, {
    window,
    document: window.document,
    HTMLElement: window.HTMLElement,
    IS_REACT_ACT_ENVIRONMENT: true,
  });
  const vite = await createServer({
    configFile: false,
    esbuild: { jsx: "automatic" },
    ssr: { resolve: { externalConditions: ["module-sync", "import"] } },
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true },
  });
  t.after(() => vite.close());
  const { createRoot } = await import("react-dom/client");
  const { MemoryRouter } = await import("react-router-dom");
  const { default: Delivery } = await vite.ssrLoadModule(
    "/src/components/shopping-box/DeliveryDetails.tsx",
  );
  const { useAuthStore: auth } = await vite.ssrLoadModule(
    "/src/store/authStore.ts",
  );
  const { useCartStore: cart } = await vite.ssrLoadModule(
    "/src/store/cartStore.ts",
  );
  t.mock.method(globalThis, "fetch", async () => Response.json({ items: [] }));
  const checkout = t.mock.fn(async () => false);
  cart.setState({ checkout, busy: false });
  const root = createRoot(document.querySelector("main"));
  t.after(async () => {
    await act(() => root.unmount());
    window.close();
  });
  const mount = (key) =>
    act(() =>
      root.render(
        createElement(MemoryRouter, { key }, createElement(Delivery)),
      ),
    );
  const field = (name) => document.forms[0].elements.namedItem(name);
  const type = (name, value) =>
    act(() => {
      const input = field(name);
      Object.getOwnPropertyDescriptor(
        window.HTMLInputElement.prototype,
        "value",
      ).set.call(input, value);
      input.dispatchEvent(new window.Event("input", { bubbles: true }));
    });
  const profile = {
    id: "1",
    first_name: " Anna ",
    last_name: " Smith ",
    phone_number: "09123456789",
  };
  const load = (changes) =>
    act(async () => {
      auth.getState().setUser({ ...profile, ...changes });
    });
  await mount(1);
  assert.equal(field("fullName").value, "");
  assert.equal(field("phone").value, "");
  await type("fullName", "Other Recipient");
  await type("city", "Tehran");
  await type("address", "Example Street");
  await act(() =>
    [...document.querySelectorAll("button")]
      .find((b) => b.textContent.includes("Card on Delivery"))
      .click(),
  );
  await load();
  assert.equal(field("fullName").value, "Other Recipient");
  assert.equal(field("phone").value, profile.phone_number);
  await type("phone", "invalid");
  const submit = () =>
    act(async () => {
      document.forms[0].requestSubmit();
    });
  await submit();
  assert.equal(checkout.mock.callCount(), 0);
  await type("phone", "09999999999");
  await load({ last_name: "Jones", phone_number: "09111111111" });
  await submit();
  assert.deepEqual(checkout.mock.calls[0].arguments[0], {
    full_name: "Other Recipient",
    phone_number: "09999999999",
    city: "Tehran",
    delivery_address: "Example Street",
    payment_method: "card",
    notes: "",
  });
  await mount(2);
  assert.equal(field("fullName").value, "Anna Jones");
  assert.equal(field("phone").value, "09111111111");
  await load({ first_name: "", phone_number: null });
  assert.equal(field("fullName").value, "Smith");
  assert.equal(field("phone").value, "");
  await type("phone", "09222222222");
  await act(() => auth.getState().clearUser());
  assert.equal(field("fullName").value, "");
  assert.equal(field("phone").value, "");
});
