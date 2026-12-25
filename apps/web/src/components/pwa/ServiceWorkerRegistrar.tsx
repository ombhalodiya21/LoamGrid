// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { registerLoamGridServiceWorker } from "@/lib/pwa/sw-register";

export function ServiceWorkerRegistrar() {
  React.useEffect(() => {
    void registerLoamGridServiceWorker();
  }, []);

  return null;
}
