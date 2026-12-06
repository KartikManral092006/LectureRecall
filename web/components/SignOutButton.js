"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { authClient } from "@/lib/auth-client.js";
import ui from "./ui.module.css";

const SIGN_OUT_FAILED_MESSAGE = "Sign-out did not finish. Please try again.";

async function signOutSucceeded() {
  try {
    const { error } = await authClient.signOut();
    return !error;
  } catch {
    return false;
  }
}

export default function SignOutButton() {
  const router = useRouter();
  const [isSigningOut, setIsSigningOut] = useState(false);
  const [failed, setFailed] = useState(false);

  async function signOut() {
    setIsSigningOut(true);
    setFailed(false);
    if (await signOutSucceeded()) {
      router.push("/");
      router.refresh();
      return;
    }
    setFailed(true);
    setIsSigningOut(false);
  }

  return (
    <>
      <button
        type="button"
        className={ui.secondaryButton}
        onClick={signOut}
        disabled={isSigningOut}
      >
        {isSigningOut ? "Signing out…" : "Sign out"}
      </button>
      {failed && (
        <span role="alert" className={ui.error}>
          {SIGN_OUT_FAILED_MESSAGE}
        </span>
      )}
    </>
  );
}
