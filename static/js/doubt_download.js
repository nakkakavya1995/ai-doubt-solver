async function downloadCurrentDoubt() {
  const btn = document.getElementById("btnDownloadDoubt");
  const doubt = (typeof state !== "undefined" && state && state.currentDoubt)
    ? state.currentDoubt
    : (window.state && window.state.currentDoubt ? window.state.currentDoubt : null);
  const pathId = window.location.pathname.split("/").filter(Boolean).pop();
  const doubtId = (doubt && (doubt.id || doubt._id)) || (pathId && pathId !== "doubt" ? pathId : "");
  if (!doubtId) return;

  const originalLabel = btn ? btn.textContent : "⬇ Download PDF";
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Downloading...";
  }

  try {
    const res = await fetch(`/api/doubts/${encodeURIComponent(doubtId)}/download`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ doubt })
    });
    if (!res.ok) {
      throw new Error("Download failed");
    }
    const blob = await res.blob();
    const disposition = res.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename="?([^";]+)"?/i);
    const filename = match && match[1] ? match[1] : `doubt-${doubtId}.pdf`;
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  } catch (err) {
    if (typeof showToast === "function") {
      showToast("Failed to download PDF", "error");
    }
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = originalLabel;
    }
  }
}
