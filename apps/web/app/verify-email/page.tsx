"use client";

import { useEffect, useState } from "react";
import { ApiError, api } from "../../lib/api";

export default function VerifyEmailPage() {
  const [state, setState] = useState<"working" | "ok" | "error">("working");
  const [detail, setDetail] = useState("");

  useEffect(() => {
    (async () => {
      const token = new URLSearchParams(window.location.search).get("token");
      if (!token) {
        setState("error");
        setDetail("Missing verification token in the link.");
        return;
      }
      try {
        await api("/auth/verify-email", { method: "POST", body: { token }, auth: false });
        setState("ok");
      } catch (e) {
        setState("error");
        setDetail(e instanceof ApiError ? e.detail : "Verification failed");
      }
    })();
  }, []);

  return (
    <main className="mx-auto max-w-sm px-6 py-24 text-center">
      {state === "working" && <p className="text-sm text-muted">Verifying…</p>}
      {state === "ok" && (
        <>
          <h1 className="text-2xl font-bold text-success">Email verified</h1>
          <p className="mt-2 text-sm text-muted">You can log in now.</p>
          <a
            href="/login"
            className="mt-4 inline-block rounded-md bg-primary px-4 py-2 text-sm font-medium text-white"
          >
            Go to login
          </a>
        </>
      )}
      {state === "error" && (
        <>
          <h1 className="text-2xl font-bold text-danger">Verification failed</h1>
          <p className="mt-2 text-sm text-muted">{detail}</p>
        </>
      )}
    </main>
  );
}
