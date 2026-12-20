// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { cookies } from "next/headers";
import { getRequestConfig } from "next-intl/server";

const DEFAULT_LOCALE = "en" as const;
const SUPPORTED_LOCALES = new Set<string>(["en"]);

export default getRequestConfig(async () => {
  let locale: string = DEFAULT_LOCALE;
  try {
    const cookieStore = await cookies();
    const rawLocale = cookieStore.get("loamgrid_locale")?.value?.trim().toLowerCase();
    if (rawLocale && SUPPORTED_LOCALES.has(rawLocale)) {
      locale = rawLocale;
    }
  } catch {
    locale = DEFAULT_LOCALE;
  }

  return {
    locale,
    messages: (await import(`../../messages/${locale}.json`)).default,
  };
});
