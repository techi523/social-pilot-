"use client";

import { useEffect, useState } from "react";
import { isLoggedIn } from "../lib/api";

export function AuthButtons() {
  const [loggedIn, setLoggedIn] = useState(false);
  useEffect(() => {
    setLoggedIn(isLoggedIn());
  }, []);

  const primary =
    "rounded-md bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800";
  const secondary =
    "rounded-md border border-slate-300 px-5 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-100";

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
