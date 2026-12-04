const state = { dashboard: null, suppliers: [], transactions: [], route: "overview", search: "", band: "", modal: null, user: null };
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
const initials = (name) => String(name || "?").split(/\s+/).slice(0, 2).map((part) => part[0] || "").join("").toUpperCase();
const money = (value) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(Number(value || 0));
const shortDate = (value) => value ? new Date(`${value.slice(0, 10)}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "2-digit" }) : "—";
const timeAgo = (value) => {
  const mins = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 60000));
  if (mins < 2) return "Just now";
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours} hr ago`;
  return `${Math.floor(hours / 24)} day${hours >= 48 ? "s" : ""} ago`;
};
const scoreClass = (score) => score >= 80 ? "strong" : score >= 60 ? "watch" : "high";
const chip = (status) => `<span class="status-chip status-${escapeHtml(status)}">${escapeHtml(String(status).replaceAll("_", " "))}</span>`;

async function api(url, options = {}) {
  const response = await fetch(url, { ...options, headers: { "Content-Type": "application/json", ...(options.headers || {}) } });
  let payload;
  try { payload = await response.json(); } catch { throw new Error("The server returned an unreadable response."); }
  if (!response.ok) {
    const error = new Error(payload.error || `Request failed (${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return payload;
}

function showAuth(mode = "register", error = "") {
  $("#app-shell").classList.add("hidden");
  $("#auth-screen").classList.remove("hidden");
  $("#register-form").classList.toggle("hidden", mode !== "register");
  $("#login-form").classList.toggle("hidden", mode !== "login");
  $$(".auth-switch-button").forEach((button) => {
    const active = button.dataset.authMode === mode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  $("#auth-title").textContent = mode === "register" ? "Welcome to Vendorly" : "Welcome back";
  $("#auth-error").textContent = error;
  $("#auth-error").classList.toggle("hidden", !error);
}

function applyTheme(theme) {
  const isDark = theme === "dark";
  document.documentElement.dataset.theme = isDark ? "dark" : "light";
  const toggle = $("#theme-toggle");
  toggle.textContent = isDark ? "☀" : "☾";
  toggle.setAttribute("aria-label", `Switch to ${isDark ? "light" : "dark"} mode`);
  toggle.title = `Switch to ${isDark ? "light" : "dark"} mode`;
  localStorage.setItem("vendorly-theme", isDark ? "dark" : "light");
}

function showWorkspace() {
  $("#auth-screen").classList.add("hidden");
  $("#app-shell").classList.remove("hidden");
  const name = state.user.name;
  const avatar = initials(name);
  $("#profile-name").textContent = name;
  $("#profile-role").textContent = state.user.role === "buyer" ? "Buyer account" : "Supplier account";
  $("#profile-avatar").textContent = avatar;
  $("#top-avatar").textContent = avatar;
  $("#greeting-name").textContent = name.split(/\s+/)[0];
}

function toast(message, error = false) {
  const node = document.createElement("div");
  node.className = `toast${error ? " error" : ""}`;
  node.textContent = message;
  $("#toast-region").append(node);
  setTimeout(() => node.remove(), 3600);
}

function showView(route) {
  state.route = route;
  $$(".view").forEach((view) => view.classList.toggle("active", view.id === `view-${route}`));
  $$(".nav-link").forEach((link) => link.classList.toggle("active", link.dataset.route === route));
  $("#breadcrumb-current").textContent = ({ overview: "Overview", suppliers: "Supplier registry", transactions: "Transactions", documents: "Documents", network: "Risk network" })[route] || "Overview";
  $("#sidebar").classList.remove("open");
  if (route === "suppliers") renderSuppliers();
  if (route === "transactions") renderTransactions();
  if (route === "documents") renderDocuments();
  if (route === "network") renderNetwork();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function scoreMarkup(score) {
  const value = Number(score || 0), kind = scoreClass(value);
  return `<span class="score-cell"><span class="score-track"><span class="score-fill ${kind}" style="width:${value}%"></span></span>${value}</span>`;
}

function supplierIdentity(item, clickable = true) {
  const name = escapeHtml(item.name);
  return `<div class="supplier-identity"><span class="supplier-logo">${escapeHtml(initials(item.name))}</span><span><span class="supplier-name">${clickable ? `<button class="supplier-link" data-action="supplier-detail" data-id="${escapeHtml(item.id)}">${name}</button>` : name}</span><span class="supplier-meta">${escapeHtml(item.id)} · ${escapeHtml(item.category)}</span></span></div>`;
}

function renderOverview() {
  if (!state.dashboard) return;
  const { metrics, suppliers, activity, transactions } = state.dashboard;
  $("#supplier-nav-count").textContent = metrics.suppliers;
  $("#metric-grid").innerHTML = [
    { label: "Total suppliers", value: metrics.suppliers, icon: "◉", foot: "Across your procurement network", tone: "" },
    { label: "Strong trust", value: metrics.strong, icon: "✓", foot: "Score of 80 or above", tone: "" },
    { label: "Needs attention", value: metrics.watch + metrics.high_risk, icon: "⚑", foot: `${metrics.high_risk} high risk · ${metrics.watch} on watch`, tone: "amber" },
    { label: "Shared signals", value: metrics.shared_identity_signals, icon: "⌘", foot: "Relationships to review", tone: metrics.shared_identity_signals ? "red" : "" },
  ].map((item) => `<article class="metric-card"><div class="metric-top">${item.label}<span class="metric-icon ${item.tone}">${item.icon}</span></div><div class="metric-value">${item.value}</div><div class="metric-foot">${item.foot}</div></article>`).join("");
  const visible = suppliers.slice(0, 5);
  $("#supplier-table-body").innerHTML = visible.map((item) => {
    const assessment = item.assessment;
    return `<tr><td>${supplierIdentity(item)}</td><td>${scoreMarkup(assessment.trust_score)}</td><td><span class="quality-value">${assessment.quality_score}</span></td><td><span class="risk-chip risk-${assessment.risk_band}">${assessment.risk_band === "strong" ? "Strong" : assessment.risk_band === "watch" ? "Watch" : "High risk"}</span></td><td><button class="row-action" data-action="supplier-detail" data-id="${escapeHtml(item.id)}" aria-label="View ${escapeHtml(item.name)}">›</button></td></tr>`;
  }).join("");
  $("#supplier-table-caption").textContent = `Showing ${visible.length} of ${suppliers.length} suppliers`;
  $("#activity-list").innerHTML = activity.slice(0, 5).map((item) => {
    const icon = item.kind === "document" ? "▤" : item.kind === "assessment" ? "↗" : item.kind === "transaction" ? "⇄" : "＋";
    return `<div class="activity-item"><span class="activity-mark ${item.kind === "document" ? "warning" : ""}">${icon}</span><span><strong>${escapeHtml(item.message)}</strong><small>${escapeHtml(item.supplier_name || "Workspace")} · ${timeAgo(item.created_at)}</small></span></div>`;
  }).join("") || `<div class="empty-state">No recent activity.</div>`;
  $("#health-chart").innerHTML = [
    ["Strong", metrics.strong, "strong"], ["Watch", metrics.watch, "watch"], ["High risk", metrics.high_risk, "high"],
  ].map(([label, count, kind]) => `<div class="chart-row"><span>${label}</span><span class="chart-track"><span class="chart-bar ${kind}" style="width:${metrics.suppliers ? Math.max(count ? 5 : 0, count / metrics.suppliers * 100) : 0}%"></span></span><span class="chart-count">${count}</span></div>`).join("");
  $("#latest-transactions").innerHTML = transactions.slice(0, 4).map((item) => `<div class="mini-transaction"><strong>${escapeHtml(item.purchase_order)}</strong><span>${escapeHtml(item.supplier_name)}</span>${chip(item.quality)}<span class="amount">${money(item.amount)}</span></div>`).join("") || `<div class="empty-state">No transactions recorded.</div>`;
}

function currentFilteredSuppliers() {
  const term = state.search.trim().toLowerCase();
  return state.suppliers.filter((item) => {
    const matchesText = !term || [item.name, item.id, item.category, item.location, item.director].some((value) => String(value || "").toLowerCase().includes(term));
    const matchesBand = !state.band || item.assessment.risk_band === state.band;
    return matchesText && matchesBand;
  });
}

function renderSuppliers() {
  const list = currentFilteredSuppliers();
  $("#registry-table-body").innerHTML = list.map((item) => `<tr><td>${supplierIdentity(item)}</td><td>${escapeHtml(item.category)}</td><td>${escapeHtml(item.location)}</td><td>${scoreMarkup(item.assessment.trust_score)} <span class="risk-chip risk-${item.assessment.risk_band}">${item.assessment.risk_band === "strong" ? "Strong" : item.assessment.risk_band === "watch" ? "Watch" : "High risk"}</span></td><td><span class="quality-value">${item.assessment.quality_score}</span></td><td>${item.orders}</td><td>${item.last_assessed ? timeAgo(item.last_assessed) : "Not assessed"}</td><td><button class="row-action" data-action="supplier-detail" data-id="${escapeHtml(item.id)}" aria-label="View ${escapeHtml(item.name)}">›</button></td></tr>`).join("");
  $("#supplier-empty").classList.toggle("hidden", list.length > 0);
}

function renderTransactions() {
  const list = state.transactions;
  const accepted = list.filter((item) => item.quality === "accepted").length;
  const rejected = list.filter((item) => item.quality === "rejected" || item.quality === "disputed").length;
  const total = list.reduce((sum, item) => sum + Number(item.amount), 0);
  $("#transaction-metrics").innerHTML = [
    ["Transactions logged", list.length, "Across all supplier relationships"],
    ["Accepted orders", accepted, `${list.length ? Math.round(accepted / list.length * 100) : 0}% of recorded orders`],
    ["Recorded order value", money(total), "Local demo currency (INR)"],
  ].map(([label, value, foot]) => `<article class="metric-card"><div class="metric-top">${label}</div><div class="metric-value">${value}</div><div class="metric-foot">${foot}</div></article>`).join("");
  $("#transactions-table-body").innerHTML = list.map((item) => `<tr><td><strong>${escapeHtml(item.purchase_order)}</strong></td><td><button class="supplier-link" data-action="supplier-detail" data-id="${escapeHtml(item.supplier_id)}">${escapeHtml(item.supplier_name)}</button></td><td>${escapeHtml(item.material)}</td><td>${shortDate(item.ordered_at)}</td><td>${shortDate(item.due_at)}${item.delivered_at ? `<div class="supplier-meta">Delivered ${shortDate(item.delivered_at)}</div>` : ""}</td><td>${chip(item.quality)}</td><td>${money(item.amount)}</td></tr>`).join("");
  $("#transactions-empty").classList.toggle("hidden", list.length > 0);
}

function allDocuments() {
  return state.suppliers.flatMap((supplier) => supplier.documents.map((document) => ({ ...document, supplier_name: supplier.name, supplier_id: supplier.id })));
}

function renderDocuments() {
  const docs = allDocuments();
  const recorded = docs.filter((doc) => doc.status === "recorded").length;
  const expired = docs.filter((doc) => doc.status === "expired").length;
  const needsReview = docs.length - recorded - expired;
  $("#document-metrics").innerHTML = [
    ["Documents recorded", docs.length, "Supplier-provided credentials"],
    ["Complete details", recorded, "Issuer, reference & expiry recorded"],
    ["Needs attention", expired + needsReview, `${expired} expired · ${needsReview} incomplete`],
  ].map(([label, value, foot]) => `<article class="metric-card"><div class="metric-top">${label}</div><div class="metric-value">${value}</div><div class="metric-foot">${foot}</div></article>`).join("");
  $("#documents-table-body").innerHTML = docs.map((doc) => `<tr><td><strong>${escapeHtml(doc.document_type)}</strong></td><td><button class="supplier-link" data-action="supplier-detail" data-id="${escapeHtml(doc.supplier_id)}">${escapeHtml(doc.supplier_name)}</button></td><td>${escapeHtml(doc.issuer || "Not recorded")}</td><td>${escapeHtml(doc.reference_number || "—")}</td><td>${shortDate(doc.expiry_date)}</td><td>${chip(doc.status)}</td><td>${doc.has_file ? `<a class="document-download" href="/api/documents/${encodeURIComponent(doc.id)}/download">↓ Download</a>` : `<span class="supplier-meta">No file</span>`}</td></tr>`).join("");
  $("#documents-empty").classList.toggle("hidden", docs.length > 0);
}

function renderNetwork() {
  const links = state.dashboard?.suppliers || [];
  const allLinks = new Map(links.map((item) => [item.id, item.assessment.links]));
  const unique = [];
  const seen = new Set();
  for (const supplier of links) {
    for (const link of allLinks.get(supplier.id) || []) {
      const key = [supplier.id, link.supplier_id].sort().join("|") + `|${link.signal}`;
      if (seen.has(key)) continue;
      seen.add(key);
      unique.push({ left: supplier, right: links.find((item) => item.id === link.supplier_id), signal: link.signal, value: link.value });
    }
  }
  $("#network-count").textContent = `${unique.length} CONNECTION${unique.length === 1 ? "" : "S"}`;
  $("#network-content").innerHTML = unique.length ? unique.map((item) => `<div class="network-group"><div class="network-group-header"><strong>Shared ${escapeHtml(item.signal)}</strong><span>Potential connection</span></div><div class="network-connection">${supplierIdentity(item.left)}<span class="network-match">↔</span>${supplierIdentity(item.right)}<span class="network-value">${escapeHtml(item.value)}</span></div></div>`).join("") : `<div class="no-network">No shared profile signals detected in the current demo dataset.</div>`;
}

async function reloadData() {
  const [dashboard, supplierData, transactionData] = await Promise.all([api("/api/dashboard"), api("/api/suppliers"), api("/api/transactions")]);
  state.dashboard = dashboard;
  state.suppliers = supplierData.suppliers;
  state.transactions = transactionData.transactions;
  renderOverview();
  if (state.route !== "overview") showView(state.route);
}

function openModal(title, eyebrow, html, wide = false) {
  $("#modal-title").textContent = title;
  $("#modal-eyebrow").textContent = eyebrow;
  $("#modal-content").innerHTML = html;
  $("#modal").classList.toggle("modal-wide", wide);
  $("#modal-backdrop").classList.remove("hidden");
  state.modal = title;
  setTimeout(() => $("#modal-content input, #modal-content select")?.focus(), 0);
}

function closeModal() {
  $("#modal-backdrop").classList.add("hidden");
  $("#modal").classList.remove("modal-wide");
  state.modal = null;
}

function showNotifications() {
  const activity = state.dashboard?.activity || [];
  const content = activity.length
    ? `<div class="notification-list">${activity.slice(0, 8).map((item) => `<article class="notification-item"><span class="notification-mark">${item.kind === "document" ? "▤" : item.kind === "assessment" ? "↗" : item.kind === "transaction" ? "⇄" : "＋"}</span><div><strong>${escapeHtml(item.message)}</strong><small>${escapeHtml(item.supplier_name || "Workspace")} · ${timeAgo(item.created_at)}</small></div></article>`).join("")}</div><button class="button button-secondary notification-history" data-action="open-transactions" type="button">View transaction history →</button>`
    : `<div class="notification-empty"><span>✓</span><strong>You're all caught up</strong><p>New supplier and transaction updates will appear here.</p></div>`;
  openModal("Recent activity", "WORKSPACE UPDATES", content);
}

function showProfile() {
  const user = state.user;
  if (!user) return;
  const reviewKey = `vendorly-review-${user.id}`;
  const savedRating = Number(localStorage.getItem(reviewKey));
  const review = Number.isInteger(savedRating) && savedRating >= 1 && savedRating <= 5
    ? { rating: savedRating, feedback: localStorage.getItem(`${reviewKey}-feedback`) || "" }
    : null;
  const stars = [1, 2, 3, 4, 5].map((rating) => `<label class="review-star"><input type="radio" name="rating" value="${rating}" aria-label="${rating} star${rating === 1 ? "" : "s"}" required${review?.rating === rating ? " checked" : ""}><span aria-hidden="true">★</span></label>`).join("");
  openModal("Your profile", "ACCOUNT DETAILS", `<div class="profile-summary"><div class="profile-avatar">${escapeHtml(initials(user.name))}</div><div><strong>${escapeHtml(user.name)}</strong><span>${escapeHtml(user.email)}</span><small>${user.role === "buyer" ? "Buyer account" : "Supplier account"}</small></div></div><form id="review-form" class="review-form"><div><h3>Enjoying Vendorly?</h3><p>Your feedback helps us make the workspace better.</p></div><fieldset class="review-rating"><legend>Rate your experience</legend><div class="review-stars">${stars}</div></fieldset><div class="form-field"><label for="review-feedback">Anything you'd like us to know? <span>(optional)</span></label><textarea id="review-feedback" name="feedback" maxlength="500" placeholder="Share a suggestion or what you like...">${escapeHtml(review?.feedback || "")}</textarea></div><button class="button button-primary review-submit" type="submit">${review ? "Update review" : "Send review"}</button>${review ? `<p class="review-saved">Thanks for sharing your ${review.rating}-star review.</p>` : ""}</form>`);
}

function formActions(cancelLabel = "Cancel", submitLabel = "Save") {
  return `<div class="modal-actions"><button type="button" class="button button-secondary" data-action="close-modal">${cancelLabel}</button><button type="submit" class="button button-primary">${submitLabel}</button></div>`;
}

function showSupplierForm() {
  openModal("Add supplier", "SUPPLIER REGISTRY", `<form id="supplier-form"><div class="form-grid">
    <div class="form-field"><label for="supplier-name">Company name *</label><input id="supplier-name" name="name" required maxlength="160" placeholder="e.g. Acme Materials Ltd"></div>
    <div class="form-field"><label for="supplier-category">Material category *</label><input id="supplier-category" name="category" required maxlength="160" placeholder="e.g. Industrial polymers"></div>
    <div class="form-field"><label for="supplier-location">Registered location *</label><input id="supplier-location" name="location" required maxlength="160" placeholder="City, country"></div>
    <div class="form-field"><label for="supplier-website">Website domain</label><input id="supplier-website" name="website" maxlength="200" placeholder="example.com"><span class="help-text">Domain only; this app does not fetch or verify it.</span></div>
    <div class="form-field"><label for="supplier-domain-age">Domain age (years)</label><input id="supplier-domain-age" name="domain_age" type="number" min="0" max="100" value="0"></div>
    <div class="form-field"><label for="supplier-registration">Registration number</label><input id="supplier-registration" name="registration_number" maxlength="100"></div>
    <div class="form-field"><label for="supplier-director">Director / principal</label><input id="supplier-director" name="director" maxlength="160"></div>
    <div class="form-field"><label for="supplier-email">Business email</label><input id="supplier-email" name="business_email" type="email" maxlength="160"></div>
    <div class="form-field full"><label for="supplier-address">Registered address</label><input id="supplier-address" name="registered_address" maxlength="240"></div>
    <div class="form-field full"><label for="supplier-account">Internal account fingerprint (optional)</label><input id="supplier-account" name="bank_fingerprint" maxlength="100" placeholder="Use a non-sensitive reference; never enter a bank account number"><span class="help-text">Use an internal token only. Do not enter financial account numbers.</span></div>
  </div>${formActions()}</form>`);
}

async function showSupplierDetail(id) {
  try {
    const item = await api(`/api/suppliers/${encodeURIComponent(id)}`);
    const assessment = item.assessment;
    const components = Object.entries(assessment.components).map(([label, score]) => `<div class="component-row"><span>${escapeHtml(label)}</span><span class="score-track"><span class="score-fill ${scoreClass(score)}" style="width:${score}%"></span></span><strong>${score}</strong></div>`).join("");
    const modelScores = assessment.model_scores ? Object.entries(assessment.model_scores).map(([name, score]) => `<div class="detail-pair"><small>${escapeHtml(name.replaceAll("_", " "))}</small><span><strong>${score}</strong>/100</span></div>`).join("") : "";
    const flags = assessment.risk_flags.length ? `<div class="risk-flags"><strong>Review signals · not conclusions</strong><ul>${assessment.risk_flags.map((flag) => `<li>${escapeHtml(flag)}</li>`).join("")}</ul></div>` : `<p class="help-text">No rule-based flags from the available demo fields. This is not a clean bill of health.</p>`;
    const docs = item.documents.length ? item.documents.map((doc) => `<div class="doc-list-row"><span><strong>${escapeHtml(doc.document_type)}</strong><small>${escapeHtml(doc.issuer || "Issuer not recorded")} · Expires ${shortDate(doc.expiry_date)}</small></span><span>${chip(doc.status)}${doc.has_file ? ` <a class="document-download" href="/api/documents/${encodeURIComponent(doc.id)}/download">↓</a>` : ""}</span></div>`).join("") : `<div class="empty-state">No credentials recorded.</div>`;
    const txns = item.transactions.length ? item.transactions.slice(0, 5).map((txn) => `<div class="doc-list-row"><span><strong>${escapeHtml(txn.purchase_order)} · ${escapeHtml(txn.material)}</strong><small>${shortDate(txn.ordered_at)} · ${money(txn.amount)}</small></span>${chip(txn.quality)}</div>`).join("") : `<div class="empty-state">No transactions recorded.</div>`;
    openModal(item.name, `${item.id} · ${item.location}`, `<div class="detail-top"><span class="supplier-logo">${escapeHtml(initials(item.name))}</span><div><h3>${escapeHtml(item.name)}</h3><p>${escapeHtml(item.category)} · ${escapeHtml(item.location)}</p></div><span class="risk-chip risk-${assessment.risk_band}">${assessment.risk_band === "strong" ? "Strong" : assessment.risk_band === "watch" ? "Watch" : "High risk"}</span></div>
      <div class="detail-scores"><div class="detail-score"><small>Trust score</small><strong>${assessment.trust_score}<small>/100</small></strong><span>3-model ensemble</span></div><div class="detail-score"><small>Quality indicator</small><strong>${assessment.quality_score}<small>%</small></strong><span>${item.orders} transaction records</span></div><div class="detail-score"><small>Flight-risk indicator</small><strong>${assessment.flight_risk}<small>%</small></strong><span>Estimate, not probability</span></div></div>
      <div class="detail-section"><h3>Model consensus · ${escapeHtml(assessment.model_consensus || "medium")}</h3><div class="detail-pairs">${modelScores}</div><p class="help-text">${escapeHtml(assessment.response || "")}</p></div>
      <div class="detail-section"><h3>Score components</h3>${components}${flags}<p class="help-text">${escapeHtml(assessment.disclaimer)}</p></div>
      <div class="detail-section"><h3>Supplier profile</h3><div class="detail-pairs">${[
        ["Business registration", item.registration_number], ["Business email", item.business_email], ["Director", item.director], ["Domain age", `${item.domain_age} years`], ["Registered address", item.registered_address], ["On-time delivery", `${Math.round(item.on_time_rate)}%`], ["Dispute rate", `${item.dispute_rate.toFixed(1)}%`], ["Sanctions screening", item.sanctions_status],
      ].map(([label, value]) => `<div class="detail-pair"><small>${escapeHtml(label)}</small><span>${escapeHtml(value || "Not recorded")}</span></div>`).join("")}</div></div>
      <div class="detail-section"><h3>Credentials <button class="text-button" data-action="add-document" data-id="${escapeHtml(item.id)}">＋ Add</button></h3><div class="doc-list">${docs}</div></div>
      <div class="detail-section"><h3>Transaction history <button class="text-button" data-action="add-transaction" data-id="${escapeHtml(item.id)}">＋ Record</button></h3><div class="doc-list">${txns}</div></div>
      <div class="modal-actions"><button class="button button-secondary" data-action="edit-supplier" data-id="${escapeHtml(item.id)}">Edit profile</button><button class="button button-secondary" data-action="add-transaction" data-id="${escapeHtml(item.id)}">Record transaction</button><button class="button button-primary" data-action="assess" data-id="${escapeHtml(item.id)}">↻ Refresh assessment</button></div>`, true);
  } catch (error) { toast(error.message, true); }
}

function showDocumentForm(supplierId = "") {
  const options = state.suppliers.map((item) => `<option value="${escapeHtml(item.id)}" ${item.id === supplierId ? "selected" : ""}>${escapeHtml(item.name)} (${escapeHtml(item.id)})</option>`).join("");
  openModal("Record credential", "DOCUMENT REGISTER", `<form id="document-form"><div class="form-grid">
    <div class="form-field full"><label for="document-supplier">Supplier *</label><select id="document-supplier" name="supplier_id" required>${options}</select></div>
    <div class="form-field"><label for="document-type">Document type *</label><input id="document-type" name="document_type" required maxlength="160" placeholder="e.g. ISO 9001 certificate"></div>
    <div class="form-field"><label for="document-issuer">Issuing organization</label><input id="document-issuer" name="issuer" maxlength="160"></div>
    <div class="form-field"><label for="document-reference">Certificate / reference number</label><input id="document-reference" name="reference_number" maxlength="120"></div>
    <div class="form-field"><label for="document-expiry">Expiry date</label><input id="document-expiry" name="expiry_date" type="date"></div>
    <div class="form-field full"><label for="document-file">Evidence file (PDF, PNG or JPG; max 5 MB)</label><input class="file-input" id="document-file" name="file" type="file" accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"><span class="help-text">Files are stored locally. No OCR or external issuing-authority verification is performed.</span></div>
  </div>${formActions()}</form>`);
}

function showTransactionForm(supplierId = "") {
  const options = state.suppliers.map((item) => `<option value="${escapeHtml(item.id)}" ${item.id === supplierId ? "selected" : ""}>${escapeHtml(item.name)} (${escapeHtml(item.id)})</option>`).join("");
  const today = new Date().toISOString().slice(0, 10);
  openModal("Record transaction", "BUYER-VERIFIED EVIDENCE", `<form id="transaction-form"><div class="form-grid">
    <div class="form-field full"><label for="transaction-supplier">Supplier *</label><select id="transaction-supplier" name="supplier_id" required>${options}</select></div>
    <div class="form-field"><label for="transaction-po">Purchase order *</label><input id="transaction-po" name="purchase_order" required maxlength="60" placeholder="PO-2026-001"></div>
    <div class="form-field"><label for="transaction-material">Material *</label><input id="transaction-material" name="material" required maxlength="160"></div>
    <div class="form-field"><label for="transaction-ordered">Order date *</label><input id="transaction-ordered" name="ordered_at" type="date" required value="${today}"></div>
    <div class="form-field"><label for="transaction-due">Due date *</label><input id="transaction-due" name="due_at" type="date" required value="${today}"></div>
    <div class="form-field"><label for="transaction-delivered">Delivery date</label><input id="transaction-delivered" name="delivered_at" type="date"></div>
    <div class="form-field"><label for="transaction-quality">Quality outcome *</label><select id="transaction-quality" name="quality"><option value="accepted">Accepted</option><option value="rejected">Rejected</option><option value="disputed">Disputed</option><option value="pending">Pending</option></select></div>
    <div class="form-field"><label for="transaction-amount">Order value (INR)</label><input id="transaction-amount" name="amount" type="number" min="0" step="0.01" value="0"></div>
    <div class="form-field full"><label for="transaction-notes">Inspection / delivery notes</label><textarea id="transaction-notes" name="notes" maxlength="500"></textarea></div>
  </div><p class="help-text">Only record transactions you are authorized to share. Transaction evidence improves demo indicators but is not independently audited.</p>${formActions()}</form>`);
}

function showEditSupplier(id) {
  const item = state.suppliers.find((supplier) => supplier.id === id);
  if (!item) return;
  openModal("Edit supplier profile", `${item.id} · SUPPLIER REGISTRY`, `<form id="edit-supplier-form" data-id="${escapeHtml(id)}"><div class="form-grid">
    ${[
      ["name", "Company name", item.name], ["category", "Material category", item.category], ["location", "Registered location", item.location], ["website", "Website domain", item.website], ["domain_age", "Domain age (years)", item.domain_age, "number"], ["registration_number", "Registration number", item.registration_number], ["director", "Director / principal", item.director], ["business_email", "Business email", item.business_email, "email"], ["registered_address", "Registered address", item.registered_address], ["bank_fingerprint", "Internal account fingerprint", item.bank_fingerprint],
    ].map(([name, label, value, type]) => `<div class="form-field ${name === "registered_address" || name === "bank_fingerprint" ? "full" : ""}"><label for="edit-${name}">${escapeHtml(label)}</label><input id="edit-${name}" name="${name}" type="${type || "text"}" value="${escapeHtml(value)}" ${name === "domain_age" ? 'min="0" max="100"' : ""} maxlength="240"></div>`).join("")}
    <div class="form-field full"><label for="edit-sanctions">Sanctions screening (manual field)</label><select id="edit-sanctions" name="sanctions_status">${["clear", "review", "match"].map((value) => `<option value="${value}" ${item.sanctions_status === value ? "selected" : ""}>${value}</option>`).join("")}</select><span class="help-text">This is a user-entered demo signal; no sanctions lists are queried.</span></div>
  </div>${formActions("Cancel", "Save changes")}</form>`);
}

function showAbout() {
  openModal("How scoring works", "TRANSPARENT DEMO ENSEMBLE", `<p class="help-text">The trust score combines three local machine-learning models: logistic regression (45%), Gaussian Naive Bayes (35%), and k-nearest neighbors (20%). It is then adjusted by explainable sanctions, domain, credential, and shared-identity signals.</p>
    <div class="detail-section"><h3>Three model ensemble</h3>${Object.entries({ "Logistic regression": "Learns a weighted trust probability from supplier features.", "Gaussian Naive Bayes": "Compares the supplier with strong, watch, and high-risk prototypes.", "K-nearest neighbors": "Finds the five closest suppliers in the local registry." }).map(([label, text]) => `<div class="detail-pair"><small>${escapeHtml(label)}</small><span>${escapeHtml(text)}</span></div>`).join("")}</div>
    <div class="detail-section"><h3>Score components</h3>${Object.entries({ "On-time delivery": 24, "Quality outcomes": 24, "Credential completeness": 16, "Dispute history": 14, "Transaction experience": 12, "Buyer count": 10 }).map(([label, value]) => `<div class="component-row"><span>${label}</span><span class="score-track"><span class="score-fill" style="width:${value * 4}%"></span></span><strong>${value}%</strong></div>`).join("")}</div>
    <div class="detail-section"><h3>Adjustments & limits</h3><p class="help-text">Manual sanctions-review/match flags, short domain history, expired credentials, and shared profile signals can lower the score. Sparse records can create misleading estimates; inspect model scores and source evidence before making procurement decisions.</p></div>
    <div class="detail-section"><h3>Not connected</h3><p class="help-text">No external corporate registry, sanctions list, court record, issuing authority, buyer network, blockchain, or cloud AI service is contacted. Seeded records are synthetic.</p></div>${formActions("Close", "Got it")}`);
}

async function handleSubmit(event) {
  event.preventDefault();
  const form = event.target;
  if (form.id === "review-form") {
    const formData = new FormData(form);
    const rating = Number(formData.get("rating"));
    if (!Number.isInteger(rating) || rating < 1 || rating > 5) {
      toast("Choose a star rating before sending your review.", true);
      return;
    }
    const reviewKey = `vendorly-review-${state.user.id}`;
    localStorage.setItem(reviewKey, String(rating));
    localStorage.setItem(`${reviewKey}-feedback`, String(formData.get("feedback") || "").trim());
    closeModal();
    toast("Thanks for helping us improve Vendorly.");
    return;
  }
  if (form.id === "register-form" || form.id === "login-form") {
    const values = Object.fromEntries(new FormData(form).entries());
    const submit = $("button[type=submit]", form);
    submit.disabled = true;
    submit.textContent = form.id === "register-form" ? "Creating account…" : "Logging in…";
    let result;
    try {
      const endpoint = form.id === "register-form" ? "/api/auth/register" : "/api/auth/login";
      result = await api(endpoint, { method: "POST", body: JSON.stringify(values) });
    } catch (error) {
      if (error.status === 401 && form.id === "login-form") showAuth("login", error.message);
      else showAuth(form.id === "register-form" ? "register" : "login", error.message);
      submit.disabled = false;
      submit.textContent = form.id === "register-form" ? "Create account" : "Log in";
      return;
    }
    state.user = result.user;
    showWorkspace();
    try {
      await reloadData();
    } catch (error) {
      $(".main-content").innerHTML = `<div class="startup-error"><h1>Could not load the supplier registry</h1><p>${escapeHtml(error.message)}</p><p>Refresh this page to try again.</p></div>`;
    }
    return;
  }
  const formData = new FormData(form);
  const values = Object.fromEntries(formData.entries());
  const submit = $("button[type=submit]", form);
  submit.disabled = true;
  const original = submit.textContent;
  submit.textContent = "Saving…";
  let endpoint = "", method = "POST", payload = values;
  try {
    if (form.id === "supplier-form") endpoint = "/api/suppliers";
    else if (form.id === "transaction-form") endpoint = "/api/transactions";
    else if (form.id === "document-form") {
      endpoint = `/api/suppliers/${encodeURIComponent(values.supplier_id)}/documents`;
      delete values.supplier_id;
      const file = formData.get("file");
      delete values.file;
      if (file?.size) {
        if (file.size > 5 * 1024 * 1024) throw new Error("Document file must be 5 MB or smaller.");
        values.file_base64 = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onerror = () => reject(new Error("Could not read the selected document."));
          reader.onload = () => resolve(String(reader.result).split(",")[1]);
          reader.readAsDataURL(file);
        });
        values.filename = file.name;
      }
      payload = values;
    } else if (form.id === "edit-supplier-form") {
      endpoint = `/api/suppliers/${encodeURIComponent(form.dataset.id)}`;
      method = "PATCH";
      delete values.sanctions_status;
      payload = { ...values, sanctions_status: $("#edit-sanctions").value };
    } else return;
    await api(endpoint, { method, body: JSON.stringify(payload) });
    closeModal();
    await reloadData();
    toast(form.id === "supplier-form" ? "Supplier added to registry." : form.id === "transaction-form" ? "Transaction recorded." : form.id === "document-form" ? "Credential recorded." : "Supplier profile updated.");
  } catch (error) {
    const prior = $(".form-error", form);
    if (prior) prior.remove();
    const message = document.createElement("div");
    message.className = "form-error";
    message.textContent = error.message;
    form.prepend(message);
    submit.disabled = false;
    submit.textContent = original;
  }
}

async function handleAction(button) {
  const action = button.dataset.action;
  const id = button.dataset.id;
  if (action === "notifications") showNotifications();
  else if (action === "profile") showProfile();
  else if (action === "open-transactions") { closeModal(); showView("transactions"); }
  else if (action === "logout") {
    button.disabled = true;
    try {
      await api("/api/auth/logout", { method: "POST", body: "{}" });
      state.user = null;
      showAuth("login");
    } catch (error) {
      toast(error.message, true);
      button.disabled = false;
    }
  } else if (action === "add-supplier") showSupplierForm();
  else if (action === "add-document") showDocumentForm(id || "");
  else if (action === "add-transaction") showTransactionForm(id || "");
  else if (action === "supplier-detail") await showSupplierDetail(id);
  else if (action === "close-modal") closeModal();
  else if (action === "edit-supplier") showEditSupplier(id);
  else if (action === "assess") {
    button.disabled = true;
    try {
      await api(`/api/suppliers/${encodeURIComponent(id)}/assess`, { method: "POST", body: "{}" });
      await reloadData();
      await showSupplierDetail(id);
      toast("Assessment refreshed using recorded demo data.");
    } catch (error) { toast(error.message, true); button.disabled = false; }
  } else if (action === "export") exportReport();
  else if (action === "about") showAbout();
}

function exportReport() {
  const rows = [["Supplier ID", "Supplier", "Category", "Location", "Trust score", "Quality indicator", "Flight-risk indicator", "Transactions", "Risk band", "Sanctions signal"]];
  for (const item of state.suppliers) rows.push([item.id, item.name, item.category, item.location, item.assessment.trust_score, item.assessment.quality_score, item.assessment.flight_risk, item.orders, item.assessment.risk_band, item.sanctions_status]);
  const csv = rows.map((row) => row.map((field) => `"${String(field ?? "").replaceAll('"', '""')}"`).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `supplier-trust-report-${new Date().toISOString().slice(0, 10)}.csv`;
  link.click();
  URL.revokeObjectURL(url);
  toast("Supplier report exported.");
}

document.addEventListener("click", (event) => {
  const authMode = event.target.closest("[data-auth-mode]");
  if (authMode) { showAuth(authMode.dataset.authMode); return; }
  const nav = event.target.closest("[data-route]");
  if (nav) { event.preventDefault(); showView(nav.dataset.route); return; }
  const action = event.target.closest("[data-action]");
  if (action) handleAction(action);
});
document.addEventListener("submit", handleSubmit);
$("#modal-close").addEventListener("click", closeModal);
$("#modal-backdrop").addEventListener("click", (event) => { if (event.target === $("#modal-backdrop")) closeModal(); });
document.addEventListener("keydown", (event) => { if (event.key === "Escape" && state.modal) closeModal(); });
$("#mobile-menu").addEventListener("click", () => $("#sidebar").classList.toggle("open"));
applyTheme(localStorage.getItem("vendorly-theme") === "dark" ? "dark" : "light");
$("#theme-toggle").addEventListener("click", () => {
  applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
});
$("#supplier-search").addEventListener("input", (event) => { state.search = event.target.value; renderSuppliers(); });
$("#risk-filter").addEventListener("change", (event) => { state.band = event.target.value; renderSuppliers(); });
$("#dismiss-banner").addEventListener("click", () => $(".demo-banner").remove());

async function initializeApp() {
  let result;
  try {
    result = await api("/api/auth/session");
  } catch (error) {
    if (error.status === 401) {
      showAuth("register");
      return;
    }
    $("#auth-screen").innerHTML = `<div class="startup-error"><h1>Could not connect to Vendorly</h1><p>${escapeHtml(error.message)}</p><p>Check that the local Python server is running, then refresh this page.</p></div>`;
    return;
  }
  state.user = result.user;
  showWorkspace();
  try {
    await reloadData();
  } catch (error) {
    $(".main-content").innerHTML = `<div class="startup-error"><h1>Could not load the supplier registry</h1><p>${escapeHtml(error.message)}</p><p>Refresh this page to try again.</p></div>`;
  }
}

initializeApp();


