// Sign-in. With VITE_SUPABASE_URL set, Supabase Auth sends a magic link (or GitHub OAuth).
// Without it, the local dev sign-in asks the API for a token (API needs AUTH_DEV_LOGIN=1).
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "./api";

const SUPABASE_URL = import.meta.env.VITE_SUPABASE_URL;
const SUPABASE_KEY = import.meta.env.VITE_SUPABASE_ANON_KEY;
export const DEV_SIGN_IN = !(SUPABASE_URL && SUPABASE_KEY);

// The Supabase client is only downloaded when Supabase is configured.
let client = null;
function getSupabase() {
  client ??= import("@supabase/supabase-js").then(({ createClient }) =>
    createClient(SUPABASE_URL, SUPABASE_KEY),
  );
  return client;
}

const KEY = "activelabel.devToken";
const AuthContext = createContext(null);

function readDevToken() {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => (DEV_SIGN_IN ? readDevToken() : null));
  const [ready, setReady] = useState(DEV_SIGN_IN);
  const [me, setMe] = useState(null);

  useEffect(() => {
    if (!DEV_SIGN_IN) {
      let sub = null;
      let live = true;
      getSupabase().then((supabase) => {
        if (!live) return;
        supabase.auth.getSession().then(({ data }) => {
          setToken(data.session?.access_token ?? null);
          setReady(true);
        });
        // Supabase broadcasts sign-in/out to every open tab.
        sub = supabase.auth.onAuthStateChange((_e, session) => setToken(session?.access_token ?? null)).data;
      });
      return () => {
        live = false;
        sub?.subscription.unsubscribe();
      };
    }
    // Dev sign-in: another tab signing out (or in) changes localStorage; follow it.
    const onStorage = (e) => {
      if (e.key === KEY) setToken(e.newValue);
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  useEffect(() => {
    let live = true;
    if (!token) {
      setMe(null);
      return;
    }
    api(token, "/me")
      .then((m) => live && setMe(m))
      .catch(() => {
        if (!live) return;
        setMe(null);
        setToken(null);
        try {
          localStorage.removeItem(KEY);
        } catch {
          /* ignore */
        }
      });
    return () => {
      live = false;
    };
  }, [token]);

  const signInDev = useCallback(async (email) => {
    const { access_token } = await api(null, "/dev/login", { method: "POST", body: { email } });
    try {
      localStorage.setItem(KEY, access_token);
    } catch {
      /* private mode: session lasts until reload */
    }
    setToken(access_token);
  }, []);

  const sendMagicLink = useCallback(async (email) => {
    const supabase = await getSupabase();
    const { error } = await supabase.auth.signInWithOtp({
      email,
      options: { emailRedirectTo: window.location.origin + "/label" },
    });
    if (error) throw error;
  }, []);

  const signInGitHub = useCallback(async () => {
    const supabase = await getSupabase();
    await supabase.auth.signInWithOAuth({
      provider: "github",
      options: { redirectTo: window.location.origin + "/label" },
    });
  }, []);

  const signOut = useCallback(async () => {
    if (!DEV_SIGN_IN) await (await getSupabase()).auth.signOut();
    try {
      localStorage.removeItem(KEY);
    } catch {
      /* ignore */
    }
    setToken(null);
  }, []);

  const value = useMemo(
    () => ({ token, me, ready: ready && (!token || me !== null), signInDev, sendMagicLink, signInGitHub, signOut }),
    [token, me, ready, signInDev, sendMagicLink, signInGitHub, signOut],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
