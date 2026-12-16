const API_BASE = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

async function handleResponse(res) {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) {
        detail = typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail);
      }
    } catch {
      // ignore JSON parse errors
    }
    throw new Error(detail);
  }
  return res.json();
}

export async function checkHealth() {
  const res = await fetch(`${API_BASE}/api/health`);
  return handleResponse(res);
}

export async function fetchSamples() {
  const res = await fetch(`${API_BASE}/api/samples`);
  return handleResponse(res);
}

export async function fetchAudits() {
  const res = await fetch(`${API_BASE}/api/audits`);
  return handleResponse(res);
}

export async function fetchAuditById(auditId) {
  const res = await fetch(`${API_BASE}/api/audits/${auditId}`);
  return handleResponse(res);
}

export async function analyzeSample({ sampleId, roomRentCap, copayPercent, hasConsumablesRider }) {
  const form = new FormData();
  form.append("sample_id", sampleId);
  if (roomRentCap !== undefined && roomRentCap !== "" && roomRentCap !== null) {
    form.append("room_rent_cap", String(roomRentCap));
  }
  if (copayPercent !== undefined && copayPercent !== "" && copayPercent !== null) {
    form.append("copay_percent", String(copayPercent));
  }
  if (hasConsumablesRider !== undefined && hasConsumablesRider !== null) {
    form.append("has_consumables_rider", String(hasConsumablesRider));
  }
  const res = await fetch(`${API_BASE}/api/audits/analyze`, {
    method: "POST",
    body: form,
  });
  return handleResponse(res);
}

export async function analyzeUpload({ billPdf, policyPdf, roomRentCap, copayPercent, hasConsumablesRider }) {
  const form = new FormData();
  form.append("bill_pdf", billPdf);
  if (policyPdf) {
    form.append("policy_pdf", policyPdf);
  }
  if (roomRentCap !== "" && roomRentCap !== null && roomRentCap !== undefined) {
    form.append("room_rent_cap", String(roomRentCap));
  }
  if (copayPercent !== "" && copayPercent !== null && copayPercent !== undefined) {
    form.append("copay_percent", String(copayPercent));
  }
  form.append("has_consumables_rider", String(Boolean(hasConsumablesRider)));

  const res = await fetch(`${API_BASE}/api/audits/analyze`, {
    method: "POST",
    body: form,
  });
  return handleResponse(res);
}

export async function updateAuditStatus(auditId, status) {
  const res = await fetch(`${API_BASE}/api/audits/${auditId}/status`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
  return handleResponse(res);
}
