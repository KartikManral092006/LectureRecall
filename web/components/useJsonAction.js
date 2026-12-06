"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

async function sendJson(url, method, body, failureMessage) {
  try {
    const response = await fetch(url, {
      method,
      headers: { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (response.ok) {
      return "";
    }
    const data = await response.json().catch(() => ({}));
    return data.error ?? failureMessage;
  } catch {
    return failureMessage;
  }
}

export default function useJsonAction(failureMessage) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(url, method, body) {
    setBusy(true);
    const message = await sendJson(url, method, body, failureMessage);
    setBusy(false);
    setError(message);
    if (message === "") {
      router.refresh();
    }
    return message === "";
  }

  return { busy, error, run };
}
