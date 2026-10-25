import { useEffect, useState } from "react";
import { fetchBlob } from "../api.js";
import { useAuth } from "../auth.jsx";

/** Shows a photo that needs the login token to download. */
export default function AuthImage({ path, className = "", alt = "", version = 0 }) {
  const { token } = useAuth();
  const [src, setSrc] = useState(null);

  useEffect(() => {
    let url = null;
    let cancelled = false;
    setSrc(null);
    fetchBlob(path, token)
      .then((blob) => {
        if (cancelled) return;
        url = URL.createObjectURL(blob);
        setSrc(url);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [path, token, version]);

  return src ? (
    <img src={src} alt={alt} className={className} />
  ) : (
    <div className={"bg-slate-200 " + className} aria-label="Loading photo" />
  );
}
