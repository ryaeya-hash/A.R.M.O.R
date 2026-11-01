import { useEffect, useState } from "react";
import { fetchBlob } from "../api.js";
import { useAuth } from "../auth.jsx";

/** Plays a video that needs the login token to download (violation clips are private). */
export default function AuthVideo({ path, className = "" }) {
  const { token } = useAuth();
  const [src, setSrc] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let url = null;
    let cancelled = false;
    setSrc(null);
    setFailed(false);
    fetchBlob(path, token)
      .then((blob) => {
        if (cancelled) return;
        url = URL.createObjectURL(blob);
        setSrc(url);
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [path, token]);

  if (failed) return <div className={"bg-slate-100 text-slate-500 text-sm flex items-center justify-center p-6 " + className}>Clip not available</div>;
  return src ? (
    <video src={src} controls playsInline className={"bg-black " + className} />
  ) : (
    <div className={"bg-slate-200 animate-pulse " + className} />
  );
}
