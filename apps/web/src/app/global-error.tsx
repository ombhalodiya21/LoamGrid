// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import Link from "next/link";
import { AlertTriangle, ArrowLeft, RefreshCw } from "lucide-react";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en" style={{ colorScheme: "light only" }}>
      <body
        style={{
          margin: 0,
          minHeight: "100vh",
          backgroundColor: "#F7F8F5",
          color: "#141C16",
          fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif',
        }}
      >
        <main
          style={{
            margin: "0 auto",
            maxWidth: "40rem",
            minHeight: "100vh",
            display: "flex",
            flexDirection: "column",
            justifyContent: "center",
            padding: "3rem 1.25rem",
          }}
        >
          <section
            style={{
              borderRadius: "12px",
              border: "1px solid #E2E5DD",
              backgroundColor: "#FFFFFF",
              padding: "1.5rem",
            }}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: "0.5rem",
                color: "#9F2B1C",
                fontWeight: 600,
                fontSize: "1rem",
              }}
            >
              <AlertTriangle size={18} strokeWidth={1.75} aria-hidden="true" />
              <span>LoamGrid encountered an application error</span>
            </div>

            <p
              style={{
                marginTop: "0.75rem",
                fontSize: "0.875rem",
                lineHeight: 1.6,
                color: "#4A554E",
              }}
            >
              Retry loading the workspace or return to the diagnostics home page. Stored farm
              records remain unaffected.
            </p>

            {error.digest ? (
              <p
                style={{
                  marginTop: "0.75rem",
                  borderRadius: "8px",
                  border: "1px solid #E2E5DD",
                  backgroundColor: "#F7F8F5",
                  padding: "0.5rem 0.75rem",
                  fontSize: "0.75rem",
                  fontFamily: "ui-monospace, monospace",
                  color: "#5F6B63",
                  wordBreak: "break-all",
                }}
              >
                Error reference: {error.digest}
              </p>
            ) : null}

            <div
              style={{
                marginTop: "1.25rem",
                display: "flex",
                flexWrap: "wrap",
                gap: "0.625rem",
              }}
            >
              <button
                type="button"
                onClick={() => reset()}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "0.5rem",
                  height: "2.25rem",
                  padding: "0 1rem",
                  borderRadius: "8px",
                  border: "none",
                  backgroundColor: "#155734",
                  color: "#FFFFFF",
                  fontSize: "0.875rem",
                  fontWeight: 500,
                  cursor: "pointer",
                }}
              >
                <RefreshCw size={15} strokeWidth={1.75} aria-hidden="true" />
                <span>Try again</span>
              </button>

              <Link
                href="/"
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "0.5rem",
                  height: "2.25rem",
                  padding: "0 1rem",
                  borderRadius: "8px",
                  border: "1px solid #CDD4C7",
                  backgroundColor: "#FFFFFF",
                  color: "#141C16",
                  fontSize: "0.875rem",
                  fontWeight: 500,
                  textDecoration: "none",
                }}
              >
                <ArrowLeft size={15} strokeWidth={1.75} aria-hidden="true" />
                <span>Back to LoamGrid</span>
              </Link>
            </div>
          </section>
        </main>
      </body>
    </html>
  );
}
