import { useEffect, useRef, useState } from "react";
import { googleLogin } from "../../service/auth.service";
import type { User } from "../../types/auth";

declare global {
  interface Window {
    google?: {
      accounts?: {
        id?: {
          initialize: (options: {
            client_id: string;
            callback: (response: { credential?: string }) => void;
          }) => void;
          renderButton: (parent: HTMLElement, options: Record<string, unknown>) => void;
        };
      };
    };
  }
}

type Props = {
  onSuccess: (user: User) => void;
  onError: (message: string) => void;
};

const GOOGLE_CLIENT_ID =
  (import.meta as unknown as { env?: Record<string, string | undefined> }).env
    ?.VITE_GOOGLE_CLIENT_ID ?? "";

export default function GoogleSignInButton({ onSuccess, onError }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [ready, setReady] = useState(false);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!GOOGLE_CLIENT_ID) return;

    const existing = document.querySelector('script[data-google-gsi="true"]') as HTMLScriptElement | null;
    const init = () => {
      if (!window.google?.accounts?.id || !containerRef.current) return;
      window.google.accounts.id.initialize({
        client_id: GOOGLE_CLIENT_ID,
        callback: async ({ credential }) => {
          if (!credential) {
            onError("Google sign-in failed. No credential received.");
            return;
          }
          setLoading(true);
          try {
            const user = await googleLogin({ credential });
            onSuccess(user);
          } catch (err) {
            onError(err instanceof Error ? err.message : "Google sign-in failed.");
          } finally {
            setLoading(false);
          }
        },
      });
      containerRef.current.innerHTML = "";
      window.google.accounts.id.renderButton(containerRef.current, {
        theme: "outline",
        size: "large",
        shape: "pill",
        width: 360,
        text: "continue_with",
      });
      setReady(true);
    };

    if (window.google?.accounts?.id) {
      init();
      return;
    }
    const script = existing ?? document.createElement("script");
    const fail = () => {
      script.remove();
      setReady(true);
      onError("Could not load Google sign-in.");
    };
    script.addEventListener("load", init, { once: true });
    script.addEventListener("error", fail, { once: true });
    if (!existing) {
      script.src = "https://accounts.google.com/gsi/client";
      script.async = true;
      script.dataset.googleGsi = "true";
      document.head.appendChild(script);
    }
    return () => {
      script.removeEventListener("load", init);
      script.removeEventListener("error", fail);
    };
  }, [onError, onSuccess]);

  if (!GOOGLE_CLIENT_ID) {
    return (
      <button
        type="button"
        disabled
        className="w-full h-10 rounded-xl text-sm font-medium border border-neutral-200 text-neutral-400 bg-neutral-50 cursor-not-allowed"
        title="Set VITE_GOOGLE_CLIENT_ID to enable Google sign-in"
      >
        Google sign-in (set VITE_GOOGLE_CLIENT_ID)
      </button>
    );
  }

  return (
    <div className="w-full">
      <div ref={containerRef} className="w-full flex justify-center min-h-10" />
      {loading && <p className="text-xs text-neutral-500 mt-2 text-center">Signing in with Google...</p>}
      {!ready && !loading && <p className="text-xs text-neutral-400 mt-2 text-center">Loading Google sign-in...</p>}
    </div>
  );
}
