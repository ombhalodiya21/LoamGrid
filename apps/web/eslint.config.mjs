import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  globalIgnores([".next/**", ".open-next/**", ".wrangler/**", "out/**", "build/**", "test-results/**", "playwright-report/**", "next-env.d.ts", "public/maplibre-gl-worker.mjs"]),
]);

export default eslintConfig;
