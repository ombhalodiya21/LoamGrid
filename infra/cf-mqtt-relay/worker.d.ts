// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

declare const worker: {
  fetch(
    request: Request,
    env: {
      MQTT_WEBHOOK_SECRET?: string;
      MQTT_HMAC_SECRET?: string;
      RENDER_API_BASE_URL?: string;
    },
  ): Promise<Response>;
};

export default worker;
