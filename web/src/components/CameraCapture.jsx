import { useEffect, useRef, useState } from "react";
import { request } from "../api.js";

const CHECK_EVERY_MS = 1200;

function canvasToBlob(canvas, quality) {
  return new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
}

/**
 * Live camera photo with quality hints. The person cannot attach a file:
 * they must take the picture here. The server checks every frame (face, distance,
 * blur, light) and the Capture button only works when the picture is good.
 * onCapture(file) is called with the photo, or with null when they retake.
 */
export default function CameraCapture({ onCapture }) {
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const [mode, setMode] = useState("idle"); // idle | live | done
  const [ok, setOk] = useState(false);
  const [issues, setIssues] = useState([]);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);

  function stopCamera() {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
  }
  useEffect(() => stopCamera, []);

  async function startCamera() {
    setError("");
    setPreview(null);
    setOk(false);
    setIssues([]);
    onCapture(null);
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      return setError("This browser cannot open the camera. Use Chrome or Edge, on http://localhost or an https:// address.");
    }
    try {
      streamRef.current = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      });
      setMode("live");
    } catch (e) {
      setError(
        e && e.name === "NotAllowedError"
          ? "Camera permission is blocked. Click the camera icon in the address bar, choose Allow, then try again."
          : "Could not open the camera. Check that no other app is using it."
      );
    }
  }

  // show the stream in the <video> once it is on screen
  useEffect(() => {
    if (mode === "live" && videoRef.current && streamRef.current) {
      videoRef.current.srcObject = streamRef.current;
      videoRef.current.play().catch(() => {});
    }
  }, [mode]);

  function grabFrame(maxWidth, quality) {
    const v = videoRef.current;
    if (!v || !v.videoWidth) return Promise.resolve(null);
    const scale = Math.min(1, maxWidth / v.videoWidth);
    const c = document.createElement("canvas");
    c.width = Math.round(v.videoWidth * scale);
    c.height = Math.round(v.videoHeight * scale);
    c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
    return canvasToBlob(c, quality);
  }

  async function checkBlob(blob) {
    const form = new FormData();
    form.append("photo", blob, "frame.jpg");
    return request("/auth/photo-check", { method: "POST", form });
  }

  // while the camera is live, check a small frame about once a second
  useEffect(() => {
    if (mode !== "live") return undefined;
    let stopped = false;
    let running = false;
    const timer = setInterval(async () => {
      if (running || stopped) return;
      running = true;
      try {
        const blob = await grabFrame(480, 0.7);
        if (blob) {
          const res = await checkBlob(blob);
          if (!stopped) {
            setOk(!!res.ok);
            setIssues(res.issues || []);
          }
        }
      } catch (e) {
        if (!stopped) { setOk(false); setIssues(["Could not check the picture. Is the backend running?"]); }
      } finally {
        running = false;
      }
    }, CHECK_EVERY_MS);
    return () => { stopped = true; clearInterval(timer); };
  }, [mode]);

  async function capture() {
    setBusy(true);
    try {
      const blob = await grabFrame(1280, 0.92);
      if (!blob) throw new Error("The camera is not ready yet.");
      const res = await checkBlob(blob);
      if (!res.ok) {
        setOk(false);
        setIssues(res.issues || []);
        return;
      }
      const file = new File([blob], "photo.jpg", { type: "image/jpeg" });
      setPreview(URL.createObjectURL(blob));
      stopCamera();
      setMode("done");
      onCapture(file);
    } catch (e) {
      setIssues([e.message || "Could not take the photo. Try again."]);
    } finally {
      setBusy(false);
    }
  }

  const ovalColour = ok ? "border-green-500" : "border-amber";

  return (
    <div className="mb-4">
      <span className="block text-sm font-medium text-slate-700 mb-1">Current photo (taken with the camera)</span>
      <p className="text-xs text-slate-600 mb-2">
        Take a recent, clear photo of yourself. The CCTV demo compares video faces with this registration photo.
        A reliable match is required for a demo challan; an unclear or mismatched face goes to TC review and does not
        receive a challan from face matching alone. Keep your photo up to date so staff can verify your identity.
      </p>
      {error && <p className="text-sm text-red-600 mb-2">{error}</p>}

      {mode === "idle" && (
        <button type="button" onClick={startCamera}
          className="w-full rounded-md border-2 border-dashed border-slate-300 py-6 text-navy font-semibold hover:bg-slate-50">
          Open camera and take photo
        </button>
      )}

      {mode === "live" && (
        <div>
          <div className="relative w-full aspect-[4/3] rounded-lg overflow-hidden bg-black">
            <video ref={videoRef} playsInline muted className="w-full h-full object-cover" style={{ transform: "scaleX(-1)" }} />
            <div className={"absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 border-4 rounded-[50%] pointer-events-none " + ovalColour}
              style={{ width: "46%", height: "84%", boxShadow: "0 0 0 9999px rgba(0,0,0,0.35)" }} />
          </div>
          <ul className="mt-2 text-sm min-h-[2.5rem]">
            {ok ? (
              <li className="text-green-700 font-medium">Looks good. Hold still and press Capture.</li>
            ) : issues.length ? (
              issues.map((m) => <li key={m} className="text-amber-700">• {m}</li>)
            ) : (
              <li className="text-slate-500">Checking your picture...</li>
            )}
          </ul>
          <div className="flex gap-2 mt-2">
            <button type="button" onClick={capture} disabled={!ok || busy}
              className="flex-1 rounded-md bg-navy text-white font-semibold py-2.5 hover:bg-navy-light disabled:opacity-40 disabled:cursor-not-allowed">
              {busy ? "Checking..." : "Capture"}
            </button>
            <button type="button" onClick={() => { stopCamera(); setMode("idle"); }}
              className="rounded-md border border-slate-300 px-4 text-slate-600">
              Cancel
            </button>
          </div>
        </div>
      )}

      {mode === "done" && preview && (
        <div className="flex items-center gap-4">
          <img src={preview} alt="Your photo" className="w-28 h-28 object-cover rounded-full border-2 border-amber" />
          <div>
            <p className="text-sm text-green-700 font-medium">Photo taken.</p>
            <button type="button" onClick={startCamera} className="text-sm text-navy font-semibold underline">Retake</button>
          </div>
        </div>
      )}
    </div>
  );
}
