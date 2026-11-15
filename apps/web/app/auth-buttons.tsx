"use client";

import { useEffect, useState } from "react";
import { isLoggedIn } from "../lib/api";

export function AuthButtons() {
  const [loggedIn, setLoggedIn] = useState(false);
  useEffect(() => {
    setLoggedIn(isLoggedIn());
  }, []);

  const primary =
    "rounded-md bg-primary px-5 py-2.5 text-sm font-medium text-white hover:bg-primary-strong";
  const secondary =
    "rounded-md border border-line px-5 py-2.5 text-sm font-medium text-muted hover:bg-surface2";

  return (
    <div className="mt-8 flex gap-3">
      {loggedIn ? (
        <>
          <a href="/workspace" className={primary}>
            Open dashboard
          </a>
          <a href="/login" className={secondary}>
            Switch account
          </a>
        </>
      ) : (
        <>
          <a href="/login" className={primary}>
            Log in
          </a>
          <a href="/register" className={secondary}>
            Create account
          </a>
        </>
      )}
    </div>
  );
}
