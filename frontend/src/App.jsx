import { useEffect, useMemo, useState } from "react";
import {
  analyzeSample,
  analyzeUpload,
  checkHealth,
  fetchAuditById,
  fetchAudits,
  fetchSamples,
  updateAuditStatus,
} from "./api";
import { formatINR, simulatePolicyTotals } from "./utils/simulator";
import "./App.css";

function getScoreClass(score) {
  if (score >= 75) return "score-badge score-high";
  if (score >= 45) return "score-badge score-mid";
  return "score-badge score-low";
}

function getStatusPillClass(status) {
  if (status === "Resolved") return "pill pill-emerald";
  if (status === "Disputed") return "pill pill-amber";
  return "pill pill-indigo";
}

export default function App() {
  const [apiOnline, setApiOnline] = useState(false);
  const [samples, setSamples] = useState([]);
  const [audits, setAudits] = useState([]);
  const [activeAudit, setActiveAudit] = useState(null);

  const [inputMode, setInputMode] = useState("samples");
  const [billFile, setBillFile] = useState(null);
  const [policyFile, setPolicyFile] = useState(null);
  const [uploadRoomCap, setUploadRoomCap] = useState("5000");
  const [uploadCopay, setUploadCopay] = useState("0");
  const [uploadRider, setUploadRider] = useState(false);

  const [loading, setLoading] = useState(false);
  const [loadingLabel, setLoadingLabel] = useState("");
  const [error, setError] = useState("");

  const [expandedFlags, setExpandedFlags] = useState({});
  const [simState, setSimState] = useState({
    roomRentCap: 5000,
    copayPercent: 0,
    hasConsumablesRider: false,
  });

  const [showEmailModal, setShowEmailModal] = useState(false);
  const [emailDraft, setEmailDraft] = useState("");
  const [copied, setCopied] = useState(false);
  const [showHistory, setShowHistory] = useState(false);

  useEffect(() => {
    async function bootstrap() {
      try {
        await checkHealth();
        setApiOnline(true);
      } catch {
        setApiOnline(false);
      }

      try {
        const [sampleList, historyList] = await Promise.all([
          fetchSamples(),
          fetchAudits(),
        ]);
        setSamples(sampleList);
        setAudits(historyList);
      } catch (err) {
        setError(`Could not load initial data from API: ${err.message}`);
      }
    }
    bootstrap();
  }, []);

  function hydrateAudit(audit) {
    setActiveAudit(audit);
    setEmailDraft(audit.dispute_email || "");
    setExpandedFlags({ 0: true });
    setSimState({
      roomRentCap: Number(audit.policy?.room_rent_cap ?? 5000),
      copayPercent: Number(audit.policy?.copay_percent ?? 0),
      hasConsumablesRider: Boolean(audit.policy?.has_consumables_rider),
    });
  }

  async function refreshHistory() {
    try {
      const list = await fetchAudits();
      setAudits(list);
    } catch {
      // keep existing history
    }
  }

  async function handleRunSample(sample) {
    setError("");
    setLoading(true);
    setLoadingLabel(
      `Auditing "${sample.title}" - running IRDAI rules, BM25 policy RAG, and Ollama reasoning...`
    );
    try {
      const result = await analyzeSample({ sampleId: sample.id });
      hydrateAudit(result);
      await refreshHistory();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
      setLoadingLabel("");
    }
  }

  async function handleUploadSubmit(e) {
    e.preventDefault();
    if (!billFile) {
      setError("Please select a hospital bill PDF before running the audit.");
      return;
    }
    setError("");
    setLoading(true);
    setLoadingLabel(
      `Extracting "${billFile.name}" via pdfplumber + Ollama, then running IRDAI & policy RAG audit...`
    );
    try {
      const result = await analyzeUpload({
        billPdf: billFile,
        policyPdf: policyFile,
        roomRentCap: uploadRoomCap,
        copayPercent: uploadCopay,
        hasConsumablesRider: uploadRider,
      });
      hydrateAudit(result);
      await refreshHistory();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
      setLoadingLabel("");
    }
  }

  async function handleStatusChange(newStatus) {
    if (!activeAudit?.id) return;
    try {
      const updated = await updateAuditStatus(activeAudit.id, newStatus);
      setActiveAudit(updated);
      await refreshHistory();
    } catch (err) {
      setError(`Failed to update status: ${err.message}`);
    }
  }

  async function handleSelectHistory(auditId) {
    setError("");
    try {
      const fullAudit = await fetchAuditById(auditId);
      hydrateAudit(fullAudit);
      setShowHistory(false);
    } catch (err) {
      setError(err.message);
    }
  }

  function toggleFlag(idx) {
    setExpandedFlags((prev) => ({ ...prev, [idx]: !prev[idx] }));
  }

  function resetSimulator() {
    if (!activeAudit) return;
    setSimState({
      roomRentCap: Number(activeAudit.policy?.room_rent_cap ?? 5000),
      copayPercent: Number(activeAudit.policy?.copay_percent ?? 0),
      hasConsumablesRider: Boolean(activeAudit.policy?.has_consumables_rider),
    });
  }

  async function handleCopyEmail() {
    try {
      await navigator.clipboard.writeText(emailDraft);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Clipboard copy blocked by browser. Select the text and press Ctrl+C.");
    }
  }

  const simulated = useMemo(
    () => simulatePolicyTotals(activeAudit, simState),
    [activeAudit, simState]
  );

  const isSimModified = useMemo(() => {
    if (!activeAudit) return false;
    return (
      Number(simState.roomRentCap) !== Number(activeAudit.policy?.room_rent_cap ?? 5000) ||
      Number(simState.copayPercent) !== Number(activeAudit.policy?.copay_percent ?? 0) ||
      Boolean(simState.hasConsumablesRider) !== Boolean(activeAudit.policy?.has_consumables_rider)
    );
  }, [activeAudit, simState]);

  return (
    <div className="app-shell">
      <header className="top-nav">
        <div className="brand-group">
          <div className="brand-mark">CS</div>
          <div>
            <div className="brand-title">ClaimShield</div>
            <div className="brand-subtitle">
              AI Hospital Bill &amp; IRDAI Policy Auditor (India)
            </div>
          </div>
        </div>

        <div className="nav-actions">
          <div className={`health-pill ${apiOnline ? "health-online" : "health-offline"}`}>
            <span className="health-dot" />
            {apiOnline ? "API Online" : "API Offline"}
          </div>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => setShowHistory(true)}
          >
            Audit History ({audits.length})
          </button>
        </div>
      </header>

      <main className="main-content">
        <section className="intake-panel">
          <div className="intake-header">
            <div>
              <h1>Audit Indian Hospital Bills Before Claim Submission</h1>
              <p>
                Detects billing math errors, duplicate diagnostics, IRDAI Lists I-IV non-payable
                overheads, and proportionate room-rent deductions with policy clause citations.
              </p>
            </div>
            <div className="mode-tabs">
              <button
                type="button"
                className={`mode-tab ${inputMode === "samples" ? "mode-tab-active" : ""}`}
                onClick={() => setInputMode("samples")}
              >
                1-Click Sample Bills
              </button>
              <button
                type="button"
                className={`mode-tab ${inputMode === "upload" ? "mode-tab-active" : ""}`}
                onClick={() => setInputMode("upload")}
              >
                Upload Custom PDF
              </button>
            </div>
          </div>

          {inputMode === "samples" ? (
            <div className="sample-grid">
              {samples.map((sample) => (
                <div key={sample.id} className="sample-card">
                  <div>
                    <div className="sample-card-top">
                      <div>
                        <div className="sample-title">{sample.title}</div>
                        <div className="sample-hospital">{sample.hospital_name}</div>
                      </div>
                      <div className="sample-amount">{formatINR(sample.billed_total)}</div>
                    </div>
                  </div>
                  <div className="sample-meta">
                    <span className="meta-chip">{sample.policy.insurer_name}</span>
                    <span className="meta-chip">
                      Room Cap: {formatINR(sample.policy.room_rent_cap)}/day
                    </span>
                    <span className="meta-chip">Co-pay: {sample.policy.copay_percent}%</span>
                    <span className="meta-chip">
                      Rider: {sample.policy.has_consumables_rider ? "Active" : "None"}
                    </span>
                  </div>
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={loading}
                    onClick={() => handleRunSample(sample)}
                  >
                    Run Full AI Audit
                  </button>
                </div>
              ))}
            </div>
          ) : (
            <form className="upload-form" onSubmit={handleUploadSubmit}>
              <div className="upload-grid">
                <div className="field-group">
                  <label className="field-label" htmlFor="bill-pdf">
                    Hospital Bill PDF (Required)
                  </label>
                  <input
                    id="bill-pdf"
                    type="file"
                    accept=".pdf"
                    className="file-input"
                    onChange={(e) => setBillFile(e.target.files?.[0] || null)}
                  />
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="policy-pdf">
                    Insurance Policy PDF (Optional for RAG)
                  </label>
                  <input
                    id="policy-pdf"
                    type="file"
                    accept=".pdf"
                    className="file-input"
                    onChange={(e) => setPolicyFile(e.target.files?.[0] || null)}
                  />
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="room-cap">
                    Daily Room Rent Cap (INR)
                  </label>
                  <input
                    id="room-cap"
                    type="number"
                    min="0"
                    step="500"
                    className="text-input"
                    value={uploadRoomCap}
                    onChange={(e) => setUploadRoomCap(e.target.value)}
                  />
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="copay-pct">
                    Co-payment (%)
                  </label>
                  <input
                    id="copay-pct"
                    type="number"
                    min="0"
                    max="100"
                    className="text-input"
                    value={uploadCopay}
                    onChange={(e) => setUploadCopay(e.target.value)}
                  />
                </div>
                <label className="checkbox-row" htmlFor="upload-rider">
                  <input
                    id="upload-rider"
                    type="checkbox"
                    checked={uploadRider}
                    onChange={(e) => setUploadRider(e.target.checked)}
                  />
                  Consumables Cover Rider Active (IRDAI List I)
                </label>
              </div>
              <div>
                <button type="submit" className="btn btn-primary" disabled={loading}>
                  Extract &amp; Audit Uploaded PDF
                </button>
              </div>
            </form>
          )}
        </section>

        {error && <div className="error-banner">{error}</div>}

        {loading && (
          <div className="loading-banner">
            <div className="spinner" />
            <div>
              <div className="loading-title">Audit in progress...</div>
              <div className="loading-sub">{loadingLabel}</div>
            </div>
          </div>
        )}

        {activeAudit && simulated && (
          <div className="audit-workspace">
            <section className="audit-header-card">
              <div className="audit-header-top">
                <div>
                  <div className="audit-hospital-name">{activeAudit.hospital_name}</div>
                  <div className="audit-badges">
                    <span className="pill pill-cyan">
                      {activeAudit.policy?.insurer_name || "Policy"} -{" "}
                      {activeAudit.policy?.policy_name || "Standard"}
                    </span>
                    <span className="pill pill-indigo">
                      AI Engine: {activeAudit.ai_model_used || "ollama"}
                    </span>
                    <span className={getStatusPillClass(activeAudit.status)}>
                      Status: {activeAudit.status || "Draft"}
                    </span>
                  </div>
                </div>

                <div className="audit-header-controls">
                  <div className={getScoreClass(activeAudit.summary.readiness_score)}>
                    Claim Readiness: {activeAudit.summary.readiness_score}/100
                  </div>
                  <select
                    aria-label="Audit Status"
                    className="select-input"
                    value={activeAudit.status || "Draft"}
                    onChange={(e) => handleStatusChange(e.target.value)}
                  >
                    <option value="Draft">Draft</option>
                    <option value="Disputed">Disputed</option>
                    <option value="Resolved">Resolved</option>
                  </select>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => setShowEmailModal(true)}
                  >
                    Draft Dispute Email
                  </button>
                </div>
              </div>

              <div className="exec-summary">{activeAudit.executive_summary}</div>
            </section>

            <section className="kpi-grid">
              <div className="kpi-card">
                <span className="kpi-label">Total Billed</span>
                <span className="kpi-value">{formatINR(simulated.billedTotal)}</span>
                <span className="kpi-sub">
                  {activeAudit.line_items?.length || 0} itemized rows scanned
                </span>
              </div>

              <div className="kpi-card kpi-emerald">
                <span className="kpi-label">Disputable With Hospital</span>
                <span className="kpi-value">{formatINR(simulated.disputableTotal)}</span>
                <span className="kpi-sub">
                  Math errors, duplicates &amp; IRDAI Lists II-IV overheads
                </span>
              </div>

              <div className="kpi-card kpi-crimson">
                <span className="kpi-label">Est. Out-of-Pocket</span>
                <span className="kpi-value">{formatINR(simulated.outOfPocket)}</span>
                <span className="kpi-sub">
                  Room cut {formatINR(simulated.roomImpact)} | Non-payables{" "}
                  {formatINR(simulated.nonPayableOop)} | Co-pay {formatINR(simulated.copayAmount)}
                </span>
              </div>

              <div className="kpi-card kpi-cyan">
                <span className="kpi-label">Est. Insurer Payout</span>
                <span className="kpi-value">{formatINR(simulated.insurerPayout)}</span>
                <span className="kpi-sub">
                  {isSimModified ? "Live simulated payout" : "Baseline policy payout"}
                </span>
              </div>
            </section>

            <section className="section-card">
              <div className="section-header">
                <div>
                  <h2 className="section-title">What-If Policy Simulator</h2>
                  <p className="section-subtitle">
                    Adjust room-rent cap, co-pay, or consumables rider to test Indian proportionate
                    deduction impact instantly.
                  </p>
                </div>
                {isSimModified && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={resetSimulator}
                  >
                    Reset to Policy Defaults
                  </button>
                )}
              </div>

              <div className="sim-grid">
                <div className="sim-control">
                  <div className="sim-label-row">
                    <span>Daily Room Rent Cap</span>
                    <span>
                      {simState.roomRentCap === 0
                        ? "No Cap"
                        : `${formatINR(simState.roomRentCap)}/day`}
                    </span>
                  </div>
                  <input
                    type="range"
                    min="0"
                    max="12000"
                    step="500"
                    className="sim-range"
                    value={simState.roomRentCap}
                    onChange={(e) =>
                      setSimState((s) => ({ ...s, roomRentCap: Number(e.target.value) }))
                    }
                  />
                </div>

                <div className="sim-control">
                  <div className="sim-label-row">
                    <span>Policy Co-payment</span>
                    <span>{simState.copayPercent}%</span>
                  </div>
                  <input
                    type="range"
                    min="0"
                    max="30"
                    step="5"
                    className="sim-range"
                    value={simState.copayPercent}
                    onChange={(e) =>
                      setSimState((s) => ({ ...s, copayPercent: Number(e.target.value) }))
                    }
                  />
                </div>

                <div className="sim-control">
                  <label className="checkbox-row" htmlFor="sim-rider">
                    <input
                      id="sim-rider"
                      type="checkbox"
                      checked={simState.hasConsumablesRider}
                      onChange={(e) =>
                        setSimState((s) => ({
                          ...s,
                          hasConsumablesRider: e.target.checked,
                        }))
                      }
                    />
                    Enable Consumables Cover Rider (List I)
                  </label>
                </div>
              </div>

              <div
                className={
                  simulated.oopDelta > 0
                    ? "sim-callout sim-callout-save"
                    : simulated.oopDelta < 0
                    ? "sim-callout sim-callout-warn"
                    : "sim-callout sim-callout-neutral"
                }
              >
                <span>
                  {simulated.oopDelta > 0
                    ? `This policy setup saves you ${formatINR(simulated.oopDelta)} in out-of-pocket costs compared to baseline.`
                    : simulated.oopDelta < 0
                    ? `This policy setup increases your out-of-pocket exposure by ${formatINR(Math.abs(simulated.oopDelta))}.`
                    : "Adjust any slider or toggle above to simulate savings against your current policy."}
                </span>
                {simulated.roomBreached && (
                  <span>
                    Active Proportionate Cut: {(simulated.proportionateRatio * 100).toFixed(1)}% (
                    {formatINR(simulated.proportionateCut)} on surgeon/doctor/OT)
                  </span>
                )}
              </div>
            </section>

            <section className="section-card">
              <div className="section-header">
                <div>
                  <h2 className="section-title">
                    Audit Findings &amp; Policy Citations ({activeAudit.flags?.length || 0})
                  </h2>
                  <p className="section-subtitle">
                    Click any flagged row to inspect the retrieved policy clause (BM25 RAG) and AI
                    action tip.
                  </p>
                </div>
              </div>

              {activeAudit.rider_covered_items?.length > 0 && (
                <div className="rider-banner">
                  <strong>Consumables Rider Protected:</strong>{" "}
                  {activeAudit.rider_covered_items
                    .map((item) => `${item.description} (${formatINR(item.amount)})`)
                    .join(", ")}
                </div>
              )}

              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Charge / Issue</th>
                      <th>Flag Type</th>
                      <th>Actionability</th>
                      <th>Amount</th>
                      <th>Details</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(activeAudit.flags || []).map((flag, idx) => {
                      const isOpen = Boolean(expandedFlags[idx]);
                      return (
                        <FragmentRow
                          key={`${flag.description}-${idx}`}
                          flag={flag}
                          isOpen={isOpen}
                          onToggle={() => toggleFlag(idx)}
                        />
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>

            <div className="two-col-grid">
              <section className="section-card">
                <div>
                  <h2 className="section-title">Itemized Bill Breakdown</h2>
                  <p className="section-subtitle">
                    Normalized line items verified by deterministic math checks.
                  </p>
                </div>
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Date</th>
                        <th>Description</th>
                        <th>Category</th>
                        <th>Qty x Rate</th>
                        <th>Billed</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(activeAudit.line_items || []).map((item, idx) => (
                        <tr key={`${item.description}-${idx}`}>
                          <td>{item.date}</td>
                          <td>{item.description}</td>
                          <td>
                            <span className="meta-chip">{item.category}</span>
                          </td>
                          <td>
                            {item.quantity} x {formatINR(item.unit_price)}
                          </td>
                          <td className="amount-cell">{formatINR(item.total_price)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              <section className="section-card">
                <div>
                  <h2 className="section-title">Plain-English Medical &amp; Policy Decoder</h2>
                  <p className="section-subtitle">
                    Key billing and insurance terms explained by AI (Groq / local Ollama).
                  </p>
                </div>
                <div className="jargon-list">
                  {(activeAudit.medical_jargon || []).map((entry, idx) => (
                    <div key={`${entry.term}-${idx}`} className="jargon-item">
                      <div className="jargon-term">{entry.term}</div>
                      <div className="jargon-desc">{entry.plain_english}</div>
                    </div>
                  ))}
                </div>
              </section>
            </div>
          </div>
        )}
      </main>

      {showEmailModal && activeAudit && (
        <div className="backdrop" onClick={() => setShowEmailModal(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="section-header">
              <div>
                <h2 className="section-title">Hospital Billing / TPA Dispute Letter</h2>
                <p className="section-subtitle">
                  Edit patient placeholders below, then copy or mark this audit as Disputed.
                </p>
              </div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setShowEmailModal(false)}
              >
                Close
              </button>
            </div>

            <textarea
              className="email-textarea"
              value={emailDraft}
              onChange={(e) => setEmailDraft(e.target.value)}
            />

            <div className="modal-footer">
              <button
                type="button"
                className="btn btn-danger-outline"
                onClick={async () => {
                  await handleStatusChange("Disputed");
                  setShowEmailModal(false);
                }}
              >
                Mark Audit as Disputed
              </button>
              <button type="button" className="btn btn-primary" onClick={handleCopyEmail}>
                {copied ? "Copied to Clipboard!" : "Copy Dispute Email"}
              </button>
            </div>
          </div>
        </div>
      )}

      {showHistory && (
        <div className="drawer-backdrop" onClick={() => setShowHistory(false)}>
          <div className="drawer-panel" onClick={(e) => e.stopPropagation()}>
            <div className="section-header">
              <h2 className="section-title">Saved Audit History</h2>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setShowHistory(false)}
              >
                Close
              </button>
            </div>

            {audits.length === 0 ? (
              <div className="empty-state">
                No audits saved yet. Run a sample bill or upload a PDF to create your first audit.
              </div>
            ) : (
              <div className="history-list">
                {audits.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className="history-item"
                    onClick={() => handleSelectHistory(item.id)}
                  >
                    <div className="history-top">
                      <span className="history-hospital">{item.hospital_name}</span>
                      <span className={getStatusPillClass(item.status)}>
                        {item.status || "Draft"}
                      </span>
                    </div>
                    <div className="history-meta">
                      <span>Billed: {formatINR(item.summary?.billed_total)}</span>
                      <span>Disputable: {formatINR(item.summary?.disputable_with_hospital)}</span>
                    </div>
                    <div className="history-meta">
                      <span>Score: {item.summary?.readiness_score}/100</span>
                      <span>
                        {item.created_at
                          ? new Date(item.created_at).toLocaleString("en-IN")
                          : ""}
                      </span>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function FragmentRow({ flag, isOpen, onToggle }) {
  return (
    <>
      <tr className="flag-row" onClick={onToggle}>
        <td>
          <strong>{flag.description}</strong>
        </td>
        <td>
          <span className="pill pill-indigo">{flag.flag_type.replaceAll("_", " ")}</span>
        </td>
        <td>
          {flag.disputable_with_hospital ? (
            <span className="pill pill-emerald">Dispute With Hospital</span>
          ) : (
            <span className="pill pill-crimson">Policy Deduction</span>
          )}
        </td>
        <td className="amount-cell">{formatINR(flag.amount)}</td>
        <td>{isOpen ? "Hide" : "Inspect"}</td>
      </tr>
      {isOpen && (
        <tr className="flag-expanded-row">
          <td colSpan={5}>
            <div className="flag-detail-grid">
              <div className="detail-box">
                <div className="detail-box-label">Deterministic Rule Finding</div>
                <p>{flag.reason}</p>
              </div>
              <div className="detail-box">
                <div className="detail-box-label">Retrieved Policy Clause (BM25 RAG)</div>
                <p>{flag.cited_clause || "IRDAI Standard Non-Payable Guidelines"}</p>
              </div>
              <div className="detail-box">
                <div className="detail-box-label">AI Action Tip</div>
                <p>{flag.action_tip}</p>
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}


