export const API = import.meta.env.VITE_API_URL || "http://localhost:8000";

export async function request(path, { method = "GET", body, token, form } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload;
  if (form) {
    payload = form; // FormData or URLSearchParams: the browser sets the content type
  } else if (body) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let res;
  try {
    res = await fetch(API + path, { method, headers, body: payload, cache: "no-store" });
  } catch {
    throw new Error("Cannot reach the server. Is the backend running on " + API + "?");
  }

  const data = await res.json().catch(() => null);
  if (!res.ok) {
    let msg = "Something went wrong";
    if (data?.detail) {
      msg = typeof data.detail === "string"
        ? data.detail
        : data.detail.map((d) => d.msg).join(", ");
    }
    throw new Error(msg);
  }
  return data;
}

export async function fetchBlob(path, token) {
  const res = await fetch(API + path, { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" });
  if (!res.ok) throw new Error("Could not load the file.");
  return res.blob();
}

/** Opens a ticket PDF in a new tab (to print) or downloads it. */
export async function openPdf(ticketId, token, { download = false, code = "ticket" } = {}) {
  const win = download ? null : window.open("", "_blank");
  try {
    const blob = await fetchBlob(`/tickets/${ticketId}/pdf`, token);
    const url = URL.createObjectURL(blob);
    if (download) {
      const a = document.createElement("a");
      a.href = url;
      a.download = `${code}.pdf`;
      a.click();
    } else if (win) {
      win.location.href = url;
    }
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (e) {
    if (win) win.close();
    throw e;
  }
}
