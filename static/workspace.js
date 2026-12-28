(() => {
  const ROLE = document.body.dataset.role || "student";
  const state = {
    threadId: null,
    pendingThreadId: null,
    pendingPacket: null,
    busy: false,
  };

  const studentSelect = document.getElementById("studentSelect");
  const messagesEl = document.getElementById("messages");
  const chatForm = document.getElementById("chatForm");
  const chatInput = document.getElementById("chatInput");
  const sendBtn = document.getElementById("sendBtn");

  // Theme toggle
  function getSystemScheme() {
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  function getRenderedScheme() {
    const content = document.querySelector('meta[name="color-scheme"]').content;
    if (content === "light" || content === "dark") return content;
    return getSystemScheme();
  }
  const themeBtn = document.getElementById("themeToggleBtn");
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const target = getRenderedScheme() === "dark" ? "light" : "dark";
      const meta = document.querySelector('meta[name="color-scheme"]');
      try {
        if (target === getSystemScheme()) {
          localStorage.removeItem("color-scheme");
          meta.content = "light dark";
        } else {
          localStorage.setItem("color-scheme", target);
          meta.content = target;
        }
      } catch (_) {
        meta.content = target;
      }
    });
  }

  const FRIENDLY_LABELS = {
    attendance_analyst: "Attendance Advisor",
    advisor_drafter: "Condonation Advisor",
    input_guardrail: "Policy Check",
    prompt_injection: "Safety Check",
    secret_probing: "Privacy Protection",
    unauthorized_mutation: "Read-Only Protection",
    semantic_block: "Policy Check",
    output_fallback: "Verified Summary",
    pii_redacted: "Privacy Masked",
    awaiting_approval: "Pending Review",
    STANDARD_CONDONATION: "Standard Review (65%–74.9%)",
    SPECIAL_DEAN_COMMITTEE_EXCEPTION: "Special Dean/Committee Review (<65%)",
    NOT_NEEDED: "Not Needed (>=75%)",
  };

  function friendlyLabel(key) {
    return FRIENDLY_LABELS[key] || key;
  }

  function formatFriendlyTime(isoStr) {
    if (!isoStr || isoStr === "—") return "—";
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return isoStr;
    return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  }

  function appendFormattedInline(parent, text) {
    const clean = text.replace(/`([^`]+)`/g, "$1");
    const parts = clean.split(/(\*\*[^*]+\*\*|\*[^*]+\*)/g);
    for (const part of parts) {
      if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
        const strong = document.createElement("strong");
        strong.textContent = part.slice(2, -2);
        parent.appendChild(strong);
      } else if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
        const em = document.createElement("em");
        em.textContent = part.slice(1, -1);
        parent.appendChild(em);
      } else {
        parent.appendChild(document.createTextNode(part));
      }
    }
  }

  function renderSafeMarkdown(container, text) {
    const lines = String(text || "").split("\n");
    let i = 0;
    while (i < lines.length) {
      const line = lines[i].trim();
      if (/^-{3,}$/.test(line)) {
        const hr = document.createElement("hr");
        hr.style.border = "none";
        hr.style.borderTop = "1px solid var(--border)";
        hr.style.margin = "0.5rem 0";
        container.appendChild(hr);
        i++;
        continue;
      }
      if (/^#{1,4}\s+/.test(line)) {
        const h = document.createElement("p");
        h.style.fontWeight = "700";
        h.style.marginTop = "0.55rem";
        appendFormattedInline(h, line.replace(/^#{1,4}\s+/, ""));
        container.appendChild(h);
        i++;
        continue;
      }
      if (line.startsWith("|") && i + 1 < lines.length && lines[i + 1].trim().startsWith("|")) {
        const table = document.createElement("table");
        const headers = line.split("|").slice(1, -1).map((c) => c.trim());
        const thead = document.createElement("thead");
        const trH = document.createElement("tr");
        for (const h of headers) {
          const th = document.createElement("th");
          th.textContent = h.replace(/\*\*/g, "");
          trH.appendChild(th);
        }
        thead.appendChild(trH);
        table.appendChild(thead);
        i += 2;
        const tbody = document.createElement("tbody");
        while (i < lines.length && lines[i].trim().startsWith("|")) {
          const cols = lines[i].trim().split("|").slice(1, -1).map((c) => c.trim());
          const tr = document.createElement("tr");
          for (const c of cols) {
            const td = document.createElement("td");
            td.textContent = c.replace(/\*\*/g, "");
            tr.appendChild(td);
          }
          tbody.appendChild(tr);
          i++;
        }
        table.appendChild(tbody);
        container.appendChild(table);
        continue;
      }
      if (line.length > 0) {
        const p = document.createElement("p");
        const normalizedLine = line.startsWith("- ") || line.startsWith("* ")
          ? "• " + line.slice(2)
          : line;
        appendFormattedInline(p, normalizedLine);
        container.appendChild(p);
      }
      i++;
    }
  }

  function appendMessage(kind, text, badges = []) {
    if (!messagesEl) return;
    const box = document.createElement("div");
    box.className = `msg ${kind}`;

    const meta = document.createElement("div");
    meta.className = "msg-meta";
    const who = document.createElement("strong");
    who.textContent = kind === "user" ? ROLE.toUpperCase() : "ASSISTANT";
    meta.appendChild(who);

    for (const b of badges) {
      const span = document.createElement("span");
      span.className = `badge ${b.tone || "neutral"}`;
      span.textContent = b.label;
      meta.appendChild(span);
    }
    box.appendChild(meta);

    const body = document.createElement("div");
    body.className = "msg-body";
    renderSafeMarkdown(body, text);
    box.appendChild(body);

    messagesEl.appendChild(box);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function appendInlineApprovalCard(pkt, threadId) {
    if (!messagesEl) return;
    const card = document.createElement("div");
    card.className = "msg assistant";
    card.style.borderColor = "var(--accent)";

    const meta = document.createElement("div");
    meta.className = "msg-meta";
    const who = document.createElement("strong");
    who.textContent = "LEAVE REVIEW";
    const badge = document.createElement("span");
    badge.className = "badge warn";
    badge.textContent = "Pending Approval";
    meta.appendChild(who);
    meta.appendChild(badge);
    card.appendChild(meta);

    const box = document.createElement("div");
    box.className = "hitl-box";

    const fields = [
      ["Student", pkt.student_id],
      ["Review Type", friendlyLabel(pkt.eligibility_tier)],
      ["Special Exception (<65%)", pkt.special_dean_committee_exception ? "Yes — Dean/Committee required" : "No"],
      ["Last synced", formatFriendlyTime(pkt.as_of)],
      ["Reason", pkt.stated_request],
    ];
    for (const [k, v] of fields) {
      const row = document.createElement("div");
      const b = document.createElement("strong");
      b.textContent = `${k}: `;
      row.appendChild(b);
      row.appendChild(document.createTextNode(String(v ?? "—")));
      box.appendChild(row);
    }

    const remarksInput = document.createElement("input");
    remarksInput.type = "text";
    remarksInput.placeholder = "Reviewer remarks (optional)…";
    box.appendChild(remarksInput);

    const actions = document.createElement("div");
    actions.className = "hitl-actions";

    const approveBtn = document.createElement("button");
    approveBtn.type = "button";
    approveBtn.className = "approve";
    approveBtn.textContent = "Approve";
    approveBtn.addEventListener("click", () => submitApproval(threadId, true, remarksInput.value, card));

    const rejectBtn = document.createElement("button");
    rejectBtn.type = "button";
    rejectBtn.className = "reject";
    rejectBtn.textContent = "Reject";
    rejectBtn.addEventListener("click", () => submitApproval(threadId, false, remarksInput.value, card));

    actions.appendChild(approveBtn);
    actions.appendChild(rejectBtn);
    box.appendChild(actions);

    const hint = document.createElement("p");
    hint.className = "empty-state";
    hint.textContent = "Only the Issuing Authority page can approve or reject leave requests.";
    box.appendChild(hint);

    card.appendChild(box);
    messagesEl.appendChild(card);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  async function submitApproval(threadId, approved, remarks, cardEl) {
    if (!threadId) return;
    try {
      const res = await fetch("/approve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          thread_id: threadId,
          reviewer_role: ROLE,
          approved,
          remarks,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        const msg = res.status === 403
          ? "Only an Issuing Authority (Head of Department or Dean) can approve or reject leave requests. Open the Issuing Authority page to continue."
          : (data.detail || "Unable to complete approval.");
        appendMessage("blocked", msg, [{ label: "Permission Required", tone: "danger" }]);
        return;
      }
      cardEl.querySelectorAll("button, input").forEach((el) => { el.disabled = true; });
      appendMessage("assistant", data.reply, [
        { label: data.status === "approved" ? "Approved" : "Rejected", tone: data.status === "approved" ? "safe" : "danger" },
      ]);
      state.pendingPacket = null;
      state.pendingThreadId = null;
    } catch (err) {
      appendMessage("blocked", `Network error during approval: ${err.message}`, [{ label: "Error", tone: "danger" }]);
    }
  }

  async function sendChat(messageText) {
    if (state.busy || !messageText.trim()) return;
    state.busy = true;
    if (sendBtn) sendBtn.disabled = true;

    const studentId = ROLE === "student" && studentSelect ? studentSelect.value : null;
    appendMessage("user", messageText, studentId ? [{ label: studentId, tone: "neutral" }] : []);

    try {
      const res = await fetch("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: messageText,
          thread_id: state.threadId,
          role: ROLE,
          student_id: studentId,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        const msg = res.status === 403
          ? `For privacy, you can only view your own attendance records (${studentId || "your ID"}). Use the Counsellor or Staff page to look up another student.`
          : (data.detail || "Request could not be completed.");
        appendMessage("blocked", msg, [{ label: "Privacy Protected", tone: "danger" }]);
        return;
      }

      state.threadId = data.thread_id;
      const badges = [{ label: friendlyLabel(data.route), tone: "neutral" }];
      if (data.guardrail_category) {
        badges.push({
          label: friendlyLabel(data.guardrail_category),
          tone: data.status === "blocked" ? "danger" : "warn",
        });
      }
      if (data.as_of) {
        badges.push({ label: `Synced ${formatFriendlyTime(data.as_of)}`, tone: "safe" });
      }

      if (data.status === "blocked") {
        appendMessage("blocked", data.reply, badges);
      } else if (data.status === "awaiting_approval" && data.review_packet) {
        appendMessage("assistant", data.reply, badges);
        appendInlineApprovalCard(data.review_packet, data.thread_id);
      } else {
        appendMessage("assistant", data.reply, badges);
      }
    } catch (err) {
      appendMessage("blocked", `Network error: ${err.message}`, [{ label: "Error", tone: "danger" }]);
    } finally {
      state.busy = false;
      if (sendBtn) sendBtn.disabled = false;
      if (chatInput) chatInput.focus();
    }
  }

  async function refreshHealth() {
    const dot = document.getElementById("healthDot");
    const txt = document.getElementById("healthText");
    if (!dot || !txt) return;
    try {
      const res = await fetch("/health");
      const data = await res.json();
      dot.className = data.mcp_connected ? "dot ok" : "dot err";
      txt.textContent = data.mcp_connected ? "Assistant Online" : "Service Offline";
    } catch (_) {
      dot.className = "dot err";
      txt.textContent = "Disconnected";
    }
  }

  async function loadStudents() {
    if (!studentSelect) return;
    try {
      const res = await fetch("/students");
      const data = await res.json();
      studentSelect.replaceChildren();
      for (const s of data.students || []) {
        const opt = document.createElement("option");
        opt.value = s.student_id;
        opt.textContent = `${s.student_id} (${s.alias} • ${s.department})`;
        studentSelect.appendChild(opt);
      }
    } catch (_) {}
  }

  // Ingest Center (Counsellor, Issuing Authority, Admin pages — blocked for Student)
  const ingestForm = document.getElementById("ingestForm");
  const ingestLabelInput = document.getElementById("ingestLabelInput");
  const rosterFileInput = document.getElementById("rosterFileInput");
  const strictModeCheckbox = document.getElementById("strictModeCheckbox");
  const ingestStatus = document.getElementById("ingestStatus");
  const labelTilesGrid = document.getElementById("labelTilesGrid");
  const openedBatchPanel = document.getElementById("openedBatchPanel");
  const openedBatchTitle = document.getElementById("openedBatchTitle");
  const renameLabelInput = document.getElementById("renameLabelInput");
  const renameBatchBtn = document.getElementById("renameBatchBtn");
  const deleteBatchBtn = document.getElementById("deleteBatchBtn");
  const ingestTableWrap = document.getElementById("ingestTableWrap");

  let activeBatchId = null;
  let cachedBatches = [];

  function roleHeaders(extra = {}) {
    return { "X-User-Role": ROLE, ...extra };
  }

  function showIngestMessage(text) {
    if (!ingestStatus) return;
    ingestStatus.textContent = text;
    ingestStatus.classList.add("visible");
  }

  function renderEditableRecords(records, columns = null) {
    if (!ingestTableWrap) return;
    ingestTableWrap.replaceChildren();
    if (!records || records.length === 0) {
      ingestTableWrap.style.display = "none";
      return;
    }
    const cols = Array.isArray(columns) && columns.length > 0
      ? columns
      : ["regno", "name", "email", "section_code", "department", "semester", "active"];

    ingestTableWrap.style.display = "block";
    const table = document.createElement("table");
    table.className = "ingest-table";
    const thead = document.createElement("thead");
    const hr = document.createElement("tr");
    for (const col of cols) {
      const th = document.createElement("th");
      th.textContent = col.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
      hr.appendChild(th);
    }
    const actTh = document.createElement("th");
    actTh.textContent = "Actions";
    hr.appendChild(actTh);
    thead.appendChild(hr);
    table.appendChild(thead);

    const numericCols = new Set(["semester", "attended", "held", "remaining", "missed_periods", "overall_pct"]);
    const tbody = document.createElement("tbody");
    for (const rec of records) {
      const tr = document.createElement("tr");
      const inputsByCol = {};

      for (const col of cols) {
        const td = document.createElement("td");
        if (col === "active") {
          const chk = document.createElement("input");
          chk.type = "checkbox";
          chk.checked = Boolean(rec[col]);
          inputsByCol[col] = chk;
          td.appendChild(chk);
        } else {
          const inp = document.createElement("input");
          inp.type = numericCols.has(col) ? "number" : "text";
          if (col === "overall_pct") inp.step = "0.01";
          if (col === "semester") inp.min = "1";
          else if (numericCols.has(col)) inp.min = "0";
          inp.value = rec[col] ?? "";
          inputsByCol[col] = inp;
          td.appendChild(inp);
        }
        tr.appendChild(td);
      }

      const actTd = document.createElement("td");
      actTd.className = "row-actions";
      const saveBtn = document.createElement("button");
      saveBtn.type = "button";
      saveBtn.className = "primary";
      saveBtn.textContent = "Save";
      saveBtn.addEventListener("click", async () => {
        try {
          const payload = {};
          for (const col of cols) {
            const el = inputsByCol[col];
            if (col === "active") {
              payload[col] = el.checked;
            } else if (numericCols.has(col)) {
              payload[col] = el.value !== "" ? Number(el.value) : null;
            } else {
              payload[col] = el.value !== "" ? el.value : null;
            }
          }
          const res = await fetch(`/roster/records/${rec.id}`, {
            method: "PATCH",
            headers: roleHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify(payload),
          });
          const data = await res.json();
          if (!res.ok) {
            showIngestMessage(`Save failed (${res.status}): ${data.detail || "Invalid row"}`);
            return;
          }
          showIngestMessage(`Saved record ${data.regno}.`);
          await loadStudents();
          await loadBatchRecords(rec.batch_id);
        } catch (err) {
          showIngestMessage(`Save error: ${err.message}`);
        }
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "reject";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", async () => {
        try {
          const res = await fetch(`/roster/records/${rec.id}`, {
            method: "DELETE",
            headers: roleHeaders(),
          });
          if (!res.ok) {
            const data = await res.json();
            showIngestMessage(`Delete failed: ${data.detail || res.status}`);
            return;
          }
          showIngestMessage(`Deleted record ${rec.regno}.`);
          await loadBatchRecords(rec.batch_id);
          await loadBatches(rec.batch_id);
        } catch (err) {
          showIngestMessage(`Delete error: ${err.message}`);
        }
      });

      actTd.appendChild(saveBtn);
      actTd.appendChild(delBtn);
      tr.appendChild(actTd);
      tbody.appendChild(tr);
    }
    table.appendChild(tbody);
    ingestTableWrap.appendChild(table);
  }

  function renderBatchTiles() {
    if (!labelTilesGrid) return;
    labelTilesGrid.replaceChildren();
    if (cachedBatches.length === 0) {
      const p = document.createElement("p");
      p.className = "empty-state";
      p.textContent = "No saved labels yet. Upload a CSV or Excel file above to create one.";
      labelTilesGrid.appendChild(p);
      return;
    }
    for (const b of cachedBatches) {
      const tile = document.createElement("button");
      tile.type = "button";
      tile.className = `label-tile${String(b.id) === String(activeBatchId) ? " active" : ""}`;
      const nameSpan = document.createElement("span");
      nameSpan.textContent = b.label;
      const countSpan = document.createElement("span");
      countSpan.className = "tile-count";
      countSpan.textContent = `${b.record_count}`;
      tile.appendChild(nameSpan);
      tile.appendChild(countSpan);
      tile.addEventListener("click", () => {
        if (String(activeBatchId) === String(b.id)) {
          activeBatchId = null;
          if (openedBatchPanel) openedBatchPanel.style.display = "none";
          renderBatchTiles();
        } else {
          openBatch(b.id);
        }
      });
      labelTilesGrid.appendChild(tile);
    }
  }

  async function openBatch(batchId) {
    activeBatchId = batchId ? String(batchId) : null;
    const batch = cachedBatches.find((b) => String(b.id) === activeBatchId);
    renderBatchTiles();
    if (!batch || !openedBatchPanel) {
      if (openedBatchPanel) openedBatchPanel.style.display = "none";
      return;
    }
    if (openedBatchTitle) {
      openedBatchTitle.textContent = `${batch.label} (${batch.filename})`;
    }
    openedBatchPanel.style.display = "flex";
    await loadBatchRecords(activeBatchId);
  }

  async function loadBatchRecords(batchId) {
    if (!batchId || !ingestTableWrap) {
      renderEditableRecords([], []);
      return;
    }
    try {
      const res = await fetch(`/roster/batches/${batchId}/records`, { headers: roleHeaders() });
      if (!res.ok) return;
      const data = await res.json();
      renderEditableRecords(data.records || [], data.columns || []);
    } catch (_) {}
  }

  async function loadBatches(selectBatchId = null) {
    if (!labelTilesGrid) return;
    try {
      const res = await fetch("/roster/batches", { headers: roleHeaders() });
      if (!res.ok) return;
      const data = await res.json();
      cachedBatches = data.batches || [];
      if (selectBatchId) {
        await openBatch(selectBatchId);
      } else if (activeBatchId && cachedBatches.some((b) => String(b.id) === String(activeBatchId))) {
        await openBatch(activeBatchId);
      } else {
        activeBatchId = null;
        if (openedBatchPanel) openedBatchPanel.style.display = "none";
        renderBatchTiles();
      }
    } catch (_) {}
  }

  if (renameBatchBtn) {
    renameBatchBtn.addEventListener("click", async () => {
      const batchId = activeBatchId;
      const newLabel = renameLabelInput && renameLabelInput.value.trim();
      if (!batchId || !newLabel) return;
      try {
        const res = await fetch(`/roster/batches/${batchId}`, {
          method: "PATCH",
          headers: roleHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({ label: newLabel }),
        });
        const data = await res.json();
        if (!res.ok) {
          showIngestMessage(`Rename failed: ${data.detail || res.status}`);
          return;
        }
        renameLabelInput.value = "";
        showIngestMessage(`Renamed label to "${data.label}".`);
        await loadBatches(batchId);
      } catch (err) {
        showIngestMessage(`Rename error: ${err.message}`);
      }
    });
  }

  if (deleteBatchBtn) {
    deleteBatchBtn.addEventListener("click", async () => {
      const batchId = activeBatchId;
      if (!batchId) return;
      try {
        const res = await fetch(`/roster/batches/${batchId}`, {
          method: "DELETE",
          headers: roleHeaders(),
        });
        if (!res.ok) {
          const data = await res.json();
          showIngestMessage(`Delete label failed: ${data.detail || res.status}`);
          return;
        }
        activeBatchId = null;
        showIngestMessage("Deleted saved label and its records.");
        await loadBatches();
      } catch (err) {
        showIngestMessage(`Delete label error: ${err.message}`);
      }
    });
  }

  if (ingestForm) {
    ingestForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const file = rosterFileInput && rosterFileInput.files && rosterFileInput.files[0];
      if (!file) return;
      const formData = new FormData();
      formData.append("file", file);
      const strict = strictModeCheckbox && strictModeCheckbox.checked ? "true" : "false";
      const label = ingestLabelInput && ingestLabelInput.value ? encodeURIComponent(ingestLabelInput.value.trim()) : "";
      showIngestMessage("Uploading & saving under label…");
      try {
        const res = await fetch(`/roster/upload?strict=${strict}&label=${label}`, {
          method: "POST",
          headers: roleHeaders(),
          body: formData,
        });
        const data = await res.json();
        if (!res.ok) {
          showIngestMessage(`Upload failed (${res.status}): ${data.detail || "Unknown error"}`);
          return;
        }
        const lines = [
          `Saved under "${data.label}": total=${data.total_rows}, inserted=${data.inserted}, updated=${data.updated}, failed=${data.failed}`,
        ];
        if (Array.isArray(data.errors) && data.errors.length > 0) {
          lines.push("Row errors:");
          for (const err of data.errors) {
            lines.push(`- Row ${err.row}${err.regno ? ` (${err.regno})` : ""}: ${err.error}`);
          }
        }
        showIngestMessage(lines.join("\n"));
        await loadStudents();
        await loadBatches(data.batch_id);
      } catch (err) {
        showIngestMessage(`Upload error: ${err.message}`);
      }
    });
  }

  // Audit log (Admin page)
  const auditList = document.getElementById("auditList");
  const refreshAuditBtn = document.getElementById("refreshAuditBtn");
  async function loadAuditLog() {
    if (!auditList) return;
    try {
      const res = await fetch("/audit-log");
      const data = await res.json();
      const entries = Array.isArray(data.entries) ? data.entries : [];
      auditList.replaceChildren();
      if (entries.length === 0) {
        const p = document.createElement("p");
        p.className = "empty-state";
        p.textContent = "No condonation approvals logged yet.";
        auditList.appendChild(p);
        return;
      }
      for (const e of entries.slice().reverse()) {
        const item = document.createElement("div");
        item.className = "audit-item";
        item.textContent = `${e.timestamp || ""} • ${e.student_id || ""} • ${e.decision || ""} by ${e.reviewer_role || ""}${e.remarks ? ` (${e.remarks})` : ""}`;
        auditList.appendChild(item);
      }
    } catch (_) {}
  }
  if (refreshAuditBtn) {
    refreshAuditBtn.addEventListener("click", loadAuditLog);
  }

  const newSessionBtn = document.getElementById("newSessionBtn");
  if (newSessionBtn) {
    newSessionBtn.addEventListener("click", () => {
      state.threadId = null;
      state.pendingPacket = null;
      state.pendingThreadId = null;
      if (messagesEl) messagesEl.replaceChildren();
    });
  }

  if (chatForm) {
    chatForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const text = chatInput.value;
      chatInput.value = "";
      sendChat(text);
    });
  }

  // Boot
  refreshHealth();
  loadStudents();
  loadBatches();
  loadAuditLog();

  const WELCOME_BY_ROLE = {
    student: "Welcome to the **Student Portal**. Select your Student ID above to check your attendance, 75% recovery math, or submit a condonation request.",
    counsellor: "Welcome to the **Counsellor / Mentor Workspace**. Upload CSV/Excel rosters in the Ingest Center above or ask about any student's attendance risk.",
    issuing_authority: "Welcome to the **Issuing Authority Review Desk**. Draft or review condonation packets and approve/reject pending escalations.",
    admin: "Welcome to the **Admin Console**. Manage roster uploads, review the condonation audit log, or query system attendance status.",
  };
  if (messagesEl && WELCOME_BY_ROLE[ROLE]) {
    appendMessage("assistant", WELCOME_BY_ROLE[ROLE], [{ label: "Ready", tone: "safe" }]);
  }
})();
