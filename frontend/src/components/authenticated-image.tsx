"use client";

import { useEffect, useState } from "react";

import { apiUrl, downloadUrl } from "@/lib/api";
import { getStoredToken } from "@/lib/auth";

/**
 * Render a protected binary asset (generated images, files).
 *
 * With auth enabled the file endpoint requires a bearer token that an
 * ``<img src>`` cannot send, so the bytes are fetched once and exposed as an
 * object URL. With auth disabled the plain URL is used directly.
 */
export function AuthenticatedImage({
  path,
  alt,
  className,
}: {
  path: string;
  alt: string;
  className?: string;
}) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setSrc(downloadUrl(path));
      return;
    }
    let active = true;
    let objectUrl: string | null = null;
    setFailed(false);
    fetch(apiUrl(path), { cache: "no-store", headers: { Authorization: `Bearer ${token}` } })
      .then((response) => {
        if (!response.ok) throw new Error(String(response.status));
        return response.blob();
      })
      .then((blob) => {
        objectUrl = URL.createObjectURL(blob);
        if (active) setSrc(objectUrl);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [path]);

  if (failed) {
    return (
      <div className={`auth-image-placeholder ${className ?? ""}`.trim()} role="img" aria-label={alt}>
        تصویر در دسترس نیست
      </div>
    );
  }
  if (!src) {
    return <div className={`auth-image-placeholder ${className ?? ""}`.trim()} aria-hidden="true" />;
  }
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={src} alt={alt} className={className} />;
}
