"use client";

import { useEffect, useRef, useState } from "react";

export default function useFocusTarget() {
  const targetRef = useRef(null);
  const [focusRequested, setFocusRequested] = useState(false);

  useEffect(() => {
    if (focusRequested && targetRef.current) {
      targetRef.current.focus();
      setFocusRequested(false);
    }
  }, [focusRequested]);

  function requestFocus() {
    setFocusRequested(true);
  }

  return [targetRef, requestFocus];
}
