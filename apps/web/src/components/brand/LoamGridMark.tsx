// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { useId } from "react";

export interface LoamGridMarkProps {
  size?: number;
  variant?: "default" | "compact";
  className?: string;
}

export function LoamGridMark({
  size = 32,
  variant,
  className,
}: LoamGridMarkProps) {
  const uid = useId().replace(/:/g, "");
  const resolvedVariant = variant ?? (size <= 20 ? "compact" : "default");

  if (resolvedVariant === "compact") {
    const clipId = `lg-fav-${uid}`;
    return (
      <svg
        xmlns="http://www.w3.org/2000/svg"
        viewBox="0 0 32 32"
        width={size}
        height={size}
        role="img"
        aria-label="LoamGrid parcel mark"
        className={className}
      >
        <defs>
          <clipPath id={clipId}>
            <rect x="2" y="2" width="28" height="28" rx="6.5" />
          </clipPath>
        </defs>
        <g clipPath={`url(#${clipId})`}>
          <polygon points="1,1 15.4,1 20.1,11.4 15.4,15.8 1,9.7" fill="#155734" />
          <polygon points="17.6,1 31,1 31,8.7 22.1,10.8" fill="#1DB954" />
          <polygon points="22.2,12.8 31,10.8 31,22.2 17.5,16.6" fill="#0F4227" />
          <polygon points="1,11.9 31,24.4 31,31 1,31" fill="#155734" />
        </g>
      </svg>
    );
  }

  const markClipId = `lg-mark-${uid}`;
  const southClipId = `lg-south-${uid}`;

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 64 64"
      width={size}
      height={size}
      role="img"
      aria-label="LoamGrid parcel mark"
      className={className}
    >
      <defs>
        <clipPath id={markClipId}>
          <rect x="4" y="4" width="56" height="56" rx="13" />
        </clipPath>
        <clipPath id={southClipId}>
          <polygon points="2,23.4 62,48.4 62,62 2,62" />
        </clipPath>
      </defs>
      <g clipPath={`url(#${markClipId})`}>
        <polygon points="2,2 31.2,2 40.6,23.2 31.2,32 2,19.8" fill="#155734" />
        <polygon points="34.8,2 62,2 62,17.8 43.8,22.1" fill="#1DB954" />
        <polygon points="44,25.3 62,21.2 62,44.8 34.6,33.4" fill="#0F4227" />
        <g clipPath={`url(#${southClipId})`}>
          <polygon points="2,23.4 62,48.4 62,62 2,62" fill="#155734" />
          <path
            d="M 2 31 Q 28 43 56 61"
            fill="none"
            stroke="#0F4227"
            strokeWidth="2.2"
            strokeLinecap="round"
          />
          <path
            d="M 2 40 Q 22 50 42 61"
            fill="none"
            stroke="#0F4227"
            strokeWidth="2.2"
            strokeLinecap="round"
          />
          <path
            d="M 2 49 Q 15 55 27 61"
            fill="none"
            stroke="#0F4227"
            strokeWidth="2.2"
            strokeLinecap="round"
          />
        </g>
      </g>
    </svg>
  );
}
