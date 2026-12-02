var adminChatMonitorState = {
  items: [],
  counts: { all: 0, pending: 0, resolved: 0, unresolved: 0, conversations: 0 },
  statusFilter: "all",
  searchQuery: "",
  loading: false,
  error: "",
  authRequired: false,
  selectedQuestionId: "",
  activeConversation: null
};

function getAdminMonitorHeaders() {
  const headers = {};
  try {
    const token = localStorage.getItem("token");
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    } else {
      headers["X-Client-Auth"] = "none";
    }
  } catch (e) { }
  return headers;
}

function normalizeMonitorStatus(val) {
  const s = String(val || "").toLowerCase().trim();
  if (s === "resolved" || s === "unresolved") return s;
  return "pending";
}

function getMonitorStatusLabel(status) {
  const s = normalizeMonitorStatus(status);
  if (s === "resolved") return "Resolved";
  if (s === "unresolved") return "Unresolved";
  return "Pending";
}

function formatMonitorDate(ts) {
  if (!ts) return "—";
  if (typeof formatLocalDateTime === "function") {
    return formatLocalDateTime(ts) || "—";
  }
  const d = new Date(ts);
  return Number.isNaN(d.getTime()) ? String(ts) : d.toLocaleString();
}

function formatMonitorBody(text) {
  const escaped = typeof escapeHtml === "function" ? escapeHtml(text || "") : String(text || "");
  if (typeof renderMath === "function") return renderMath(escaped);
  return escaped.replace(/\n/g, "<br>");
}

function updateAdminChatCountsUI() {
  const counts = adminChatMonitorState.counts || {};
  const map = {
    adminChatCountAll: counts.all || 0,
    adminChatCountPending: counts.pending || 0,
    adminChatCountResolved: counts.resolved || 0,
    adminChatCountUnresolved: counts.unresolved || 0
  };
  Object.keys(map).forEach(id => {
    const el = document.getElementById(id);
    if (el) el.textContent = String(map[id]);
  });

  const convBadge = document.getElementById("adminChatSummaryLabel");
  if (convBadge) {
    convBadge.textContent = `${counts.conversations || 0} student sessions • ${counts.all || 0} questions`;
  }

  document.querySelectorAll(".admin-chat-filter-btn[data-status]").forEach(btn => {
    const s = btn.getAttribute("data-status");
    btn.classList.toggle("active", s === adminChatMonitorState.statusFilter);
  });
}

function setAdminAiChatStatusFilter(status) {
  adminChatMonitorState.statusFilter = status || "all";
  updateAdminChatCountsUI();
  loadAdminAiChats();
}

function filterAdminAiChats() {
  const input = document.getElementById("adminAiChatSearchInput");
  adminChatMonitorState.searchQuery = input ? input.value.trim() : "";
  loadAdminAiChats();
}

function renderAdminAiChatsTable() {
  const tbody = document.getElementById("adminAiChatsTableBody");
  if (!tbody) return;
  updateAdminChatCountsUI();

  if (adminChatMonitorState.loading) {
    tbody.innerHTML = `<tr><td colspan="7"><div class="admin-chat-state-box">Loading student AI chat conversations...</div></td></tr>`;
    return;
  }

  if (adminChatMonitorState.authRequired) {
    tbody.innerHTML = `
      <tr>
        <td colspan="7">
          <div class="admin-chat-state-box error">
            <div>${escapeHtml(adminChatMonitorState.error || "Administrator authentication required.")}</div>
            <div class="admin-chat-state-actions">
              <a href="/login" class="btn btn-primary btn-sm">Sign In as Admin</a>
            </div>
          </div>
        </td>
      </tr>
    `;
    return;
  }

  if (adminChatMonitorState.error) {
    tbody.innerHTML = `
      <tr>
        <td colspan="7">
          <div class="admin-chat-state-box error">
            <div>${escapeHtml(adminChatMonitorState.error)}</div>
            <div class="admin-chat-state-actions">
              <button type="button" class="btn btn-outline btn-sm" onclick="loadAdminAiChats()">Retry</button>
            </div>
          </div>
        </td>
      </tr>
    `;
    return;
  }

  const items = Array.isArray(adminChatMonitorState.items) ? adminChatMonitorState.items : [];
  if (items.length === 0) {
    const emptyMsg = adminChatMonitorState.searchQuery || adminChatMonitorState.statusFilter !== "all"
      ? "No AI chat questions match the selected filter or search query."
      : "No student AI chat conversations have been recorded yet.";
    tbody.innerHTML = `<tr><td colspan="7"><div class="admin-chat-state-box">${escapeHtml(emptyMsg)}</div></td></tr>`;
    return;
  }

  tbody.innerHTML = items.map(item => {
    const status = normalizeMonitorStatus(item.resolution_status);
    const label = getMonitorStatusLabel(status);
    const qText = String(item.question || "").trim();
    const shortQuestion = qText.length > 90 ? qText.slice(0, 90) + "..." : (qText || "—");
    const dateStr = formatMonitorDate(item.date);
    const lastActStr = formatMonitorDate(item.last_activity);
    return `
      <tr>
        <td class="admin-chat-student-cell">${escapeHtml(item.student_name || "Student")}</td>
        <td class="admin-chat-id-cell">${escapeHtml(item.student_id || "—")}</td>
        <td class="admin-chat-question-cell">${escapeHtml(shortQuestion)}</td>
        <td class="admin-chat-preview-cell">${escapeHtml(item.ai_preview || "—")}</td>
        <td class="admin-chat-date-cell">
          <div>${escapeHtml(dateStr)}</div>
          <div class="admin-chat-last-act">Last: ${escapeHtml(lastActStr)}</div>
        </td>
        <td>
          <span class="admin-chat-status-badge status-${status}">${label}</span>
        </td>
        <td class="text-right">
          <button type="button" class="btn btn-outline btn-sm"
            onclick="viewAdminAiConversation('${escapeHtml(item.chat_id)}', '${escapeHtml(item.student_id)}', '${escapeHtml(item.question_id || "")}')">
            View Conversation
          </button>
        </td>
      </tr>
    `;
  }).join("");
}

async function loadAdminAiChats() {
  const tbody = document.getElementById("adminAiChatsTableBody");
  if (!tbody) return;

  adminChatMonitorState.loading = true;
  adminChatMonitorState.error = "";
  adminChatMonitorState.authRequired = false;
  renderAdminAiChatsTable();

  const params = new URLSearchParams();
  if (adminChatMonitorState.statusFilter && adminChatMonitorState.statusFilter !== "all") {
    params.set("status", adminChatMonitorState.statusFilter);
  }
  if (adminChatMonitorState.searchQuery) {
    params.set("q", adminChatMonitorState.searchQuery);
  }

  try {
    const qs = params.toString();
    const res = await fetch(`/api/admin/ai-chats${qs ? "?" + qs : ""}`, {
      headers: getAdminMonitorHeaders()
    });
    if (res.status === 401 || res.status === 403) {
      const errData = await res.json().catch(() => ({}));
      adminChatMonitorState.loading = false;
      adminChatMonitorState.authRequired = true;
      adminChatMonitorState.error = errData.error || "Administrator sign-in is required to view student AI chats.";
      renderAdminAiChatsTable();
      return;
    }
    const data = await res.json();
    if (!res.ok) {
      throw new Error((data && data.error) || "Failed to load AI chat conversations.");
    }
    adminChatMonitorState.loading = false;
    adminChatMonitorState.items = Array.isArray(data.items) ? data.items : [];
    adminChatMonitorState.counts = data.counts || { all: 0, pending: 0, resolved: 0, unresolved: 0, conversations: 0 };
    renderAdminAiChatsTable();
  } catch (err) {
    adminChatMonitorState.loading = false;
    adminChatMonitorState.error = (err && err.message) || "Unable to fetch AI chat monitoring data.";
    renderAdminAiChatsTable();
  }
}

function renderAdminAiChatModalContent(conv, targetQuestionId) {
  const titleEl = document.getElementById("adminAiChatModalTitle");
  const metaEl = document.getElementById("adminAiChatModalMeta");
  const threadEl = document.getElementById("adminAiChatModalThread");
  if (!titleEl || !metaEl || !threadEl) return;

  const convStatus = normalizeMonitorStatus(conv.status);
  titleEl.textContent = conv.title || "Student AI Chat Conversation";

  metaEl.innerHTML = `
    <div>
      <div class="admin-chat-meta-label">Student Name</div>
      <div class="admin-chat-meta-value">${escapeHtml(conv.student_name || "Student")}</div>
    </div>
    <div>
      <div class="admin-chat-meta-label">Student ID</div>
      <div class="admin-chat-meta-value">${escapeHtml(conv.student_id || "—")}</div>
    </div>
    <div>
      <div class="admin-chat-meta-label">Chat ID</div>
      <div class="admin-chat-meta-value">${escapeHtml(conv.chat_id || "—")}</div>
    </div>
    <div>
      <div class="admin-chat-meta-label">Conversation Date</div>
      <div class="admin-chat-meta-value">${escapeHtml(formatMonitorDate(conv.created_at))}</div>
    </div>
    <div>
      <div class="admin-chat-meta-label">Last Activity</div>
      <div class="admin-chat-meta-value">${escapeHtml(formatMonitorDate(conv.last_activity || conv.updated_at))}</div>
    </div>
    <div>
      <div class="admin-chat-meta-label">Conversation Status</div>
      <div class="admin-chat-meta-value">
        <span class="admin-chat-status-badge status-${convStatus}">${getMonitorStatusLabel(convStatus)}</span>
      </div>
    </div>
  `;

  const messages = Array.isArray(conv.messages) ? conv.messages : [];
  if (messages.length === 0) {
    threadEl.innerHTML = `<div class="admin-chat-state-box">No messages in this conversation.</div>`;
    return;
  }

  threadEl.innerHTML = messages.map(m => {
    const isStudent = m.sender === "student";
    const msgQid = String(m.question_id || m.id || "");
    const status = normalizeMonitorStatus(m.resolution_status);
    const isTarget = Boolean(targetQuestionId && msgQid === String(targetQuestionId));
    const senderName = isStudent ? (conv.student_name || "Student") : "AI Tutor";
    return `
      <div class="admin-chat-bubble ${isStudent ? "student" : "ai"} ${isTarget ? "highlighted" : ""}">
        <div class="admin-chat-bubble-head">
          <span>${escapeHtml(senderName)}</span>
          <span>${escapeHtml(formatMonitorDate(m.timestamp))}</span>
        </div>
        <div>${formatMonitorBody(m.text)}</div>
        ${!isStudent && m.youtube_video && m.youtube_video.watch_url ? `
          <a class="admin-chat-yt-link" href="${escapeHtml(m.youtube_video.watch_url)}" target="_blank" rel="noopener noreferrer">
            ▶ Video: ${escapeHtml(m.youtube_video.title || "Watch on YouTube")} ↗
          </a>
        ` : ""}
        ${!isStudent ? `
          <div class="admin-chat-bubble-foot">
            <span class="admin-chat-meta-label">Student Resolution Status</span>
            <span class="admin-chat-status-badge status-${status}">${getMonitorStatusLabel(status)}</span>
          </div>
        ` : ""}
      </div>
    `;
  }).join("");
}

async function viewAdminAiConversation(chatId, studentId, questionId) {
  const threadEl = document.getElementById("adminAiChatModalThread");
  const metaEl = document.getElementById("adminAiChatModalMeta");
  const titleEl = document.getElementById("adminAiChatModalTitle");
  if (!chatId || !threadEl || !metaEl || !titleEl) return;

  titleEl.textContent = "Loading Conversation...";
  metaEl.innerHTML = "";
  threadEl.innerHTML = `<div class="admin-chat-state-box">Loading full conversation...</div>`;
  openModal("adminAiChatModal");

  try {
    const params = new URLSearchParams();
    if (studentId) params.set("student_id", studentId);
    const qs = params.toString();
    const res = await fetch(`/api/admin/ai-chats/${encodeURIComponent(chatId)}${qs ? "?" + qs : ""}`, {
      headers: getAdminMonitorHeaders()
    });
    const data = await res.json();
    if (!res.ok || !data.conversation) {
      throw new Error((data && data.error) || "Conversation could not be loaded.");
    }
    adminChatMonitorState.activeConversation = data.conversation;
    adminChatMonitorState.selectedQuestionId = questionId || "";
    renderAdminAiChatModalContent(data.conversation, questionId || "");
  } catch (err) {
    threadEl.innerHTML = `<div class="admin-chat-state-box error">${escapeHtml((err && err.message) || "Failed to load conversation.")}</div>`;
  }
}

(function hookAdminMonitorTab() {
  const origShowAdminTab = window.showAdminTab;
  window.showAdminTab = function (tabName) {
    const aiSec = document.getElementById("adminSectionAiChats");
    const aiBtn = document.getElementById("adminSidebarTabAiChats");
    if (tabName === "aiChats") {
      if (typeof origShowAdminTab === "function") {
        origShowAdminTab("__none__");
      }
      if (aiSec) {
        aiSec.classList.remove("hidden");
        aiSec.style.display = "block";
      }
      if (aiBtn) aiBtn.classList.add("active");
      if (window.location.pathname !== "/admin/ai-chats" && window.history && window.history.replaceState) {
        window.history.replaceState(null, "", "/admin/ai-chats");
      }
      loadAdminAiChats();
      return;
    }
    if (aiSec) {
      aiSec.classList.add("hidden");
      aiSec.style.display = "none";
    }
    if (aiBtn) aiBtn.classList.remove("active");
    if (tabName && tabName !== "__none__" && window.location.pathname === "/admin/ai-chats" && window.history && window.history.replaceState) {
      window.history.replaceState(null, "", "/admin");
    }
    if (typeof origShowAdminTab === "function") {
      origShowAdminTab(tabName);
    }
  };
})();

document.addEventListener("DOMContentLoaded", () => {
  const path = window.location.pathname.replace(/\/+$/, "");
  const hash = window.location.hash;
  const tabParam = new URLSearchParams(window.location.search).get("tab");
  if (path === "/admin/ai-chats" || hash === "#ai-chats" || tabParam === "aiChats") {
    window.showAdminTab("aiChats");
  }
});

window.loadAdminAiChats = loadAdminAiChats;
window.setAdminAiChatStatusFilter = setAdminAiChatStatusFilter;
window.filterAdminAiChats = filterAdminAiChats;
window.viewAdminAiConversation = viewAdminAiConversation;
