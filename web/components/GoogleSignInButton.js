"use client";

import { useState } from "react";
import { authClient } from "@/lib/auth-client.js";
import ui from "./ui.module.css";

export default function GoogleSignInButton({ returnPath }) {
  const [isRedirecting, setIsRedirecting] = useState(false);
  const [errorMessage, setErrorMessage] = useState(null);

  async function signInWithGoogle() {
    setIsRedirecting(true);
    setErrorMessage(null);
    const { error } = await authClient.signIn.social({
      provider: "google",
      callbackURL: returnPath,
      errorCallbackURL: `/sign-in?error=google&next=${encodeURIComponent(returnPath)}`,
    });
    if (error) {
      setErrorMessage("Could not start Google sign-in. Please try again.");
      setIsRedirecting(false);
    }
  }

  return (
    <div>
      <button
        type="button"
        className={ui.button}
        onClick={signInWithGoogle}
        disabled={isRedirecting}
      >
        {isRedirecting ? "Opening Google…" : "Sign in with Google"}
      </button>
      {errorMessage && (
        <p role="alert" className={ui.error}>
          {errorMessage}
        </p>
      )}
    </div>
  );
}
