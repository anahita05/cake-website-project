import { create } from "zustand";
import { useAuthStore } from "./authStore";
import { getCart, addCartItem, updateCartItem, removeCartItem } from "../service/cart.service";
import { createOrder, type CreateOrderInput } from "../service/order.service";
import { toUiProduct } from "../service/productAdapter";

export interface CartItem {
  id: string;
  name: string;
  price: string;
  oldPrice: string;
  image: string;
  quantity: number;
}

interface CartStore {
  items: CartItem[];
  busy: boolean;
  addItem: (item: Omit<CartItem, "quantity">, count?: number) => Promise<boolean>;
  removeItem: (id: string) => Promise<boolean>;
  updateQuantity: (id: string, quantity: number) => Promise<boolean>;
  checkout: (input: CreateOrderInput) => Promise<boolean>;
  getTotalItems: () => number;
  getTotalPrice: () => number;
}

const key = "cake-shop-cart";
function guestItems(): CartItem[] {
  try {
    const items = JSON.parse(localStorage.getItem(key) ?? "null")?.state?.items;
    return Array.isArray(items) ? items.filter(i => typeof i?.id === "string" &&
      typeof i.price === "string" && Number.isInteger(i.quantity) && i.quantity > 0) : [];
  } catch {
    return [];
  }
}

function saveGuest(items: CartItem[]) {
  localStorage.setItem(key, JSON.stringify({ version: 2, state: { items } }));
}

async function fetchItems(signal: AbortSignal) {
  const cart = await getCart(signal);
  return cart.items.map(({ product, quantity }) => ({
    ...toUiProduct(product), quantity,
  }));
}

let session = new AbortController();
const owner = () => useAuthStore.getState().user?.id;

export const useCartStore = create<CartStore>((set, get) => {
  async function run(action: (signal: AbortSignal) => Promise<void>) {
    if (get().busy) return false;
    const { signal } = session;
    set({ busy: true });
    try {
      await action(signal);
      return !signal.aborted;
    } catch (error) {
      if (!signal.aborted) alert(error instanceof Error ? error.message : "Cart request failed.");
      return false;
    } finally {
      if (!signal.aborted) set({ busy: false });
    }
  }

  function change(local: () => CartItem[], remote: (signal: AbortSignal) => Promise<unknown>) {
    return run(async signal => {
      if (!owner()) {
        const items = local();
        saveGuest(items);
        set({ items });
        return;
      }
      await remote(signal);
      const items = await fetchItems(signal);
      if (!signal.aborted) set({ items });
    });
  }

  return {
    items: [],
    busy: true,
    addItem: (item, count = 1) => change(() => {
      const items = get().items;
      return items.some(i => i.id === item.id)
        ? items.map(i => i.id === item.id ? { ...i, quantity: Math.min(100, i.quantity + count) } : i)
        : [...items, { ...item, quantity: count }];
    }, signal => addCartItem({ product_id: item.id, quantity: count }, signal)),
    updateQuantity: (id, quantity) => change(
      () => get().items.map(i => i.id === id ? { ...i, quantity } : i),
      signal => updateCartItem(id, { quantity }, signal),
    ),
    removeItem: id => change(
      () => get().items.filter(i => i.id !== id),
      signal => removeCartItem(id, signal),
    ),
    checkout: input => run(async signal => {
      if (!owner() || !get().items.length) throw new Error("Your cart is empty.");
      const latest = await fetchItems(signal);
      if (signal.aborted) return;
      const current = get().items;
      if (latest.length !== current.length || latest.some(item =>
        !current.some(i => i.id === item.id && i.quantity === item.quantity && i.price === item.price)
      )) {
        set({ items: latest });
        throw new Error("Your cart changed. Please review it before ordering.");
      }
      await createOrder(input, signal);
      if (!signal.aborted) set({ items: [] });
    }),
    getTotalItems: () => get().items.reduce((sum, i) => sum + i.quantity, 0),
    getTotalPrice: () => get().items.reduce((sum, i) =>
      sum + (parseFloat(i.price.replace(/[^0-9.]/g, "")) || 0) * i.quantity, 0),
  };
});

async function syncSession() {
  session.abort();
  session = new AbortController();
  const { signal } = session;
  const guest = guestItems();
  if (!owner()) {
    useCartStore.setState({ items: guest, busy: false });
    return;
  }
  useCartStore.setState({ items: [], busy: true });
  try {
    // Drop each guest line only after its successful transfer.
    for (const [index, item] of guest.entries()) {
      try {
        await addCartItem({ product_id: item.id, quantity: item.quantity }, signal);
      } catch {
        if (signal.aborted) return;
        alert("Could not transfer " + item.name + ". It remains in the guest cart.");
        break;
      }
      if (signal.aborted) return;
      saveGuest(guest.slice(index + 1));
    }
    const items = await fetchItems(signal);
    if (!signal.aborted) useCartStore.setState({ items });
  } catch {
    if (!signal.aborted) alert("Could not load cart. Please refresh the page.");
  } finally {
    if (!signal.aborted) useCartStore.setState({ busy: false });
  }
}

useAuthStore.subscribe((next, prev) => {
  if (!next.isLoading && (prev.isLoading || next.user?.id !== prev.user?.id)) {
    void syncSession();
  }
});
if (!useAuthStore.getState().isLoading) void syncSession();
