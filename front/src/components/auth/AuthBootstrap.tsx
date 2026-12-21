import { useEffect } from "react";
import { getCurrentUser } from "../../service/auth.service";
import { useAuthStore } from "../../store/authStore";

export default function AuthBootstrap() {
  const setUser = useAuthStore((s) => s.setUser);
  const clearUser = useAuthStore((s) => s.clearUser);

  useEffect(() => {
    const controller = new AbortController();
    (async () => {
      try {
        const user = await getCurrentUser(controller.signal);
        if (!controller.signal.aborted) setUser(user);
      } catch {
        if (!controller.signal.aborted) clearUser();
      }
    })();
    return () => controller.abort();
  }, [setUser, clearUser]);

  return null;
}
