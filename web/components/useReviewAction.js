"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

const FAILED_MESSAGE = "The change was not saved. Please try again.";

async function sendReviewRequest(url, method, body) {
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
    return data.error ?? FAILED_MESSAGE;
  } catch {
    return FAILED_MESSAGE;
  }
}

export default function useReviewAction() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(url, method, body) {
    setBusy(true);
    const message = await sendReviewRequest(url, method, body);
    setBusy(false);
    setError(message);
    if (message === "") {
      router.refresh();
    }
    return message === "";
  }

  return { busy, error, run };
}
