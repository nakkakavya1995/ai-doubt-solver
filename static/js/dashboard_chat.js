var dashChatState = {
  activeChatId: "",
  messages: [],
  savedChats: [],
  drawerOpen: false,
  sending: false,
  authRequired: false,
  resolvingQuestionId: "",
  clockTimer: null
};

function getDashChatUser() {
  if (window.state && window.state.user && window.state.user.id) {
    return window.state.user;
  }
  try {
    const saved = localStorage.getItem("user");
    if (saved) return JSON.parse(saved);
  } catch (e) { }
  return { id: "u-student-1", name: "Alex Rivera", role: "student" };
}

function getDashChatHeaders(includeJson) {
  const headers = {};
  if (includeJson) {
    headers["Content-Type"] = "application/json";
  }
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

function formatRealtimeMsgTime(ts) {
  const dateObj = typeof parseUtcDate === "function" ? parseUtcDate(ts) : new Date(ts);
  const exact = dateObj.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const diffSec = Math.max(0, Math.floor((Date.now() - dateObj.getTime()) / 1000));
  let rel = "just now";
  if (diffSec >= 5 && diffSec < 60) rel = `${diffSec}s ago`;
  else if (diffSec >= 60 && diffSec < 3600) rel = `${Math.floor(diffSec / 60)}m ago`;
  else if (diffSec >= 3600 && diffSec < 86400) rel = `${Math.floor(diffSec / 3600)}h ago`;
  else if (diffSec >= 86400) rel = dateObj.toLocaleDateString();
  return `${exact} · ${rel}`;
}

function updateLiveTimestamps() {
  document.querySelectorAll(".dash-chat-msg-time[data-ts]").forEach(el => {
    const ts = el.getAttribute("data-ts");
    if (ts) el.textContent = formatRealtimeMsgTime(ts);
  });
}

function startDashChatClock() {
  updateLiveTimestamps();
  if (dashChatState.clockTimer) clearInterval(dashChatState.clockTimer);
  dashChatState.clockTimer = setInterval(updateLiveTimestamps, 1000);
}

function formatChatBody(text) {
  const escaped = typeof escapeHtml === "function" ? escapeHtml(text || "") : String(text || "");
  if (typeof renderMath === "function") return renderMath(escaped);
  return escaped.replace(/\n/g, "<br>");
}

function normalizeResolutionStatus(status) {
  const s = String(status || "").toLowerCase().trim();
  if (s === "resolved" || s === "unresolved") return s;
  return "pending";
}

function getStatusBadgeLabel(status) {
  const norm = normalizeResolutionStatus(status);
  if (norm === "resolved") return "Resolved";
  if (norm === "unresolved") return "Unresolved";
  return "Pending";
}

function updateSavedChatsButton() {
  const btn = document.getElementById("btnDashChatSaved");
  if (!btn) return;
  const count = Array.isArray(dashChatState.savedChats) ? dashChatState.savedChats.length : 0;
  btn.textContent = count > 0 ? `Saved Chats (${count})` : "Saved Chats";
}

function renderSavedChatsDrawer() {
  const drawer = document.getElementById("dashChatSavedDrawer");
  if (!drawer) return;
  updateSavedChatsButton();

  if (!dashChatState.drawerOpen) {
    drawer.classList.add("hidden");
    return;
  }

  drawer.classList.remove("hidden");
  const sessions = Array.isArray(dashChatState.savedChats) ? dashChatState.savedChats : [];

  if (sessions.length === 0) {
    drawer.innerHTML = `<div class="dash-chat-saved-empty">No saved chats yet. Ask a question in AI Study Chat and your conversations will be saved here automatically for later use.</div>`;
    return;
  }

  drawer.innerHTML = `
    <div class="dash-chat-saved-header">
      <span>Stored Conversations for Later Use</span>
      <button type="button" class="btn btn-outline btn-sm" onclick="toggleSavedChatsDrawer()">Close</button>
    </div>
    <div class="dash-chat-saved-list">
      ${sessions.map(s => {
        const isActive = String(s.id) === String(dashChatState.activeChatId);
        const msgCount = Array.isArray(s.messages) ? s.messages.length : 0;
        const tsLabel = typeof formatLocalDateTime === "function" ? formatLocalDateTime(s.last_activity || s.updated_at || s.created_at) : "";
        const convStatus = normalizeResolutionStatus(s.status);
        const convLabel = getStatusBadgeLabel(convStatus);
        return `
          <button type="button" class="dash-chat-saved-item ${isActive ? "active" : ""}" onclick="switchSavedChat('${escapeHtml(s.id)}')">
            <div class="dash-chat-saved-item-main">
              <div class="dash-chat-saved-item-title">${escapeHtml(s.title || "Study Conversation")}</div>
              <div class="dash-chat-saved-item-meta">${msgCount} messages${tsLabel ? " · " + escapeHtml(tsLabel) : ""}</div>
            </div>
            <div class="dash-chat-saved-item-badges">
              <span class="dash-chat-status-pill status-${convStatus}">${convLabel}</span>
              <span class="dash-chat-saved-item-badge">${isActive ? "Active" : "Open"}</span>
            </div>
          </button>
        `;
      }).join("")}
    </div>
  `;
}

function toggleSavedChatsDrawer() {
  dashChatState.drawerOpen = !dashChatState.drawerOpen;
  renderSavedChatsDrawer();
}

function renderDashboardChat(messages) {
  const box = document.getElementById("dashChatMessages");
  if (!box) return;

  dashChatState.messages = Array.isArray(messages) ? messages : [];
  renderSavedChatsDrawer();

  if (dashChatState.authRequired) {
    box.innerHTML = `
      <div class="dash-chat-empty">
        <div class="dash-chat-empty-icon">🔒</div>
        <div class="dash-chat-empty-title">Sign In Required for AI Study Chat</div>
        <div class="dash-chat-empty-desc">
          Please sign in with your account so your private conversations and resolution statuses are saved securely.
        </div>
        <a href="/login" class="btn btn-primary btn-sm">Sign In to Continue</a>
      </div>
    `;
    return;
  }

  if (dashChatState.messages.length === 0 && !dashChatState.sending) {
    box.innerHTML = `
      <div class="dash-chat-empty">
        <div class="dash-chat-empty-icon">💬</div>
        <div class="dash-chat-empty-title">Start a Continuous AI Study Conversation</div>
        <div class="dash-chat-empty-desc">
          Ask any question below and follow up naturally. Your conversations are stored automatically so you can revisit them anytime.
        </div>
        <div class="dash-chat-prompts">
          <button type="button" class="dash-chat-prompt-chip" onclick="useDashChatPrompt('Explain quadratic formula with an example')">Explain quadratic formula</button>
          <button type="button" class="dash-chat-prompt-chip" onclick="useDashChatPrompt('Help me understand Newton second law')">Newton's second law</button>
          <button type="button" class="dash-chat-prompt-chip" onclick="useDashChatPrompt('Difference between for loop and while loop in Python')">Python loops guide</button>
        </div>
      </div>
    `;
    return;
  }

  let lastStudentQid = "";
  let html = dashChatState.messages.map(m => {
    const isStudent = m.sender === "student";
    const senderLabel = isStudent ? "You" : "AI Tutor";
    const ts = m.timestamp || new Date().toISOString();
    if (isStudent) {
      lastStudentQid = m.question_id || m.id || "";
    }
    const qid = m.question_id || lastStudentQid || "";
    const status = normalizeResolutionStatus(m.resolution_status);
    const statusLabel = getStatusBadgeLabel(status);
    const isErrMsg = String(m.id || "").startsWith("err-");
    const isResolving = dashChatState.resolvingQuestionId && dashChatState.resolvingQuestionId === qid;

    let videoBlock = "";
    if (!isStudent && !isErrMsg && m.youtube_video && typeof buildYoutubeVideoCardHtml === "function") {
      videoBlock = buildYoutubeVideoCardHtml(m.youtube_video, true);
    }

    let resolutionBlock = "";
    if (!isStudent && qid && !isErrMsg) {
      resolutionBlock = `
        <div class="dash-chat-resolution-bar">
          <div class="dash-chat-resolution-top">
            <span class="dash-chat-resolution-prompt">Did this answer solve your question?</span>
            <span class="dash-chat-status-pill status-${status}">${statusLabel}</span>
          </div>
          <div class="dash-chat-resolution-actions">
            <button type="button"
              class="dash-chat-res-btn resolved ${status === "resolved" ? "selected" : ""}"
              ${isResolving ? "disabled" : ""}
              onclick="markChatQuestionResolution('${escapeHtml(qid)}', 'resolved')">
              Yes, my question is resolved.
            </button>
            <button type="button"
              class="dash-chat-res-btn unresolved ${status === "unresolved" ? "selected" : ""}"
              ${isResolving ? "disabled" : ""}
              onclick="markChatQuestionResolution('${escapeHtml(qid)}', 'unresolved')">
              No, I still need help.
            </button>
          </div>
        </div>
      `;
    }

    return `
      <div class="dash-chat-msg ${isStudent ? "student" : "ai"}">
        <div class="dash-chat-msg-meta">
          <span>${senderLabel}</span>
          <span class="dash-chat-msg-time" data-ts="${escapeHtml(ts)}">${formatRealtimeMsgTime(ts)}</span>
        </div>
        <div class="dash-chat-msg-body">${formatChatBody(m.text)}</div>
        ${videoBlock}
        ${resolutionBlock}
      </div>
    `;
  }).join("");

  if (dashChatState.sending) {
    const nowTs = new Date().toISOString();
    html += `
      <div class="dash-chat-msg ai">
        <div class="dash-chat-msg-meta">
          <span>AI Tutor</span>
          <span class="dash-chat-msg-time" data-ts="${escapeHtml(nowTs)}">${formatRealtimeMsgTime(nowTs)}</span>
        </div>
        <div class="dash-chat-typing">
          <span class="dash-chat-typing-dot"></span>
          <span class="dash-chat-typing-dot"></span>
          <span class="dash-chat-typing-dot"></span>
        </div>
      </div>
    `;
  }

  box.innerHTML = html;
  box.scrollTop = box.scrollHeight;
}

function persistChatStateToStorage(user, data) {
  if (!user || !user.id || !data) return;
  const msgs = Array.isArray(data.messages) ? data.messages : [];
  const saved = Array.isArray(data.saved_chats) ? data.saved_chats : dashChatState.savedChats;
  const activeId = data.active_chat_id !== undefined ? data.active_chat_id : dashChatState.activeChatId;
  dashChatState.savedChats = saved;
  dashChatState.activeChatId = activeId;
  try {
    sessionStorage.setItem(`cached_dash_chat_${user.id}`, JSON.stringify(msgs));
    sessionStorage.setItem(`cached_dash_saved_chats_${user.id}`, JSON.stringify(saved));
  } catch (e) { }
  if (typeof saveUserArchive === "function") {
    saveUserArchive(user, {
      chat_messages: msgs,
      saved_chats: saved,
      active_chat_id: activeId,
      replaceChat: true,
      replaceSavedChats: true
    });
  }
}

async function loadDashboardChat() {
  const user = getDashChatUser();
  const cacheKey = `cached_dash_chat_${user.id}`;
  const savedKey = `cached_dash_saved_chats_${user.id}`;
  try {
    let cached = sessionStorage.getItem(cacheKey);
    let cachedSaved = sessionStorage.getItem(savedKey);
    if ((!cached || !cachedSaved) && typeof loadUserArchive === "function") {
      const archive = loadUserArchive(user);
      if (archive) {
        if (!cached && Array.isArray(archive.chat_messages)) cached = JSON.stringify(archive.chat_messages);
        if (!cachedSaved && Array.isArray(archive.saved_chats)) cachedSaved = JSON.stringify(archive.saved_chats);
        if (archive.active_chat_id) dashChatState.activeChatId = archive.active_chat_id;
      }
    }
    if (cachedSaved) {
      const parsedSaved = JSON.parse(cachedSaved);
      if (Array.isArray(parsedSaved)) dashChatState.savedChats = parsedSaved;
    }
    if (cached) {
      const parsed = JSON.parse(cached);
      if (Array.isArray(parsed)) renderDashboardChat(parsed);
    } else {
      updateSavedChatsButton();
    }
  } catch (e) { }

  if (typeof ensureUserDataSynced === "function") {
    await ensureUserDataSynced(false);
  }

  try {
    const activeUser = getDashChatUser();
    const res = await fetch("/api/dashboard-chat", {
      headers: getDashChatHeaders(false)
    });
    if (res.status === 401) {
      dashChatState.authRequired = true;
      renderDashboardChat([]);
      return;
    }
    if (!res.ok) return;
    dashChatState.authRequired = false;
    const data = await res.json();
    persistChatStateToStorage(activeUser, data);
    if (!dashChatState.sending) {
      renderDashboardChat(Array.isArray(data.messages) ? data.messages : []);
    }
  } catch (e) { }
}

async function sendDashboardChatMessage(e) {
  if (e) e.preventDefault();
  if (dashChatState.sending) return;

  const input = document.getElementById("dashChatInput");
  const btn = document.getElementById("dashChatSendBtn");
  if (!input) return;

  const text = input.value.trim();
  if (!text) return;

  const user = getDashChatUser();
  const optimisticMsg = {
    id: `temp-${Date.now()}`,
    sender: "student",
    text: text,
    timestamp: new Date().toISOString(),
    resolution_status: "pending"
  };

  dashChatState.authRequired = false;
  dashChatState.messages.push(optimisticMsg);
  dashChatState.sending = true;
  input.value = "";
  input.style.height = "";
  if (btn) btn.disabled = true;
  renderDashboardChat(dashChatState.messages);

  try {
    const res = await fetch("/api/dashboard-chat", {
      method: "POST",
      headers: getDashChatHeaders(true),
      body: JSON.stringify({
        message: text,
        chat_id: dashChatState.activeChatId || ""
      })
    });
    if (res.status === 401) {
      dashChatState.sending = false;
      dashChatState.authRequired = true;
      renderDashboardChat([]);
      return;
    }
    const data = await res.json();
    dashChatState.sending = false;
    if (res.ok && Array.isArray(data.messages)) {
      persistChatStateToStorage(user, data);
      renderDashboardChat(data.messages);
    } else {
      dashChatState.messages.push({
        id: `err-${Date.now()}`,
        sender: "ai",
        text: (data && data.error) ? data.error : "Unable to reach AI Tutor right now. Please try again.",
        timestamp: new Date().toISOString()
      });
      renderDashboardChat(dashChatState.messages);
    }
  } catch (err) {
    dashChatState.sending = false;
    dashChatState.messages.push({
      id: `err-${Date.now()}`,
      sender: "ai",
      text: "Network connection error. Please try sending your question again.",
      timestamp: new Date().toISOString()
    });
    renderDashboardChat(dashChatState.messages);
  } finally {
    if (btn) btn.disabled = false;
    input.focus();
  }
}

async function markChatQuestionResolution(questionId, status) {
  if (!questionId || !status) return;
  const user = getDashChatUser();
  dashChatState.resolvingQuestionId = questionId;
  renderDashboardChat(dashChatState.messages);

  try {
    const res = await fetch("/api/dashboard-chat/resolution", {
      method: "POST",
      headers: getDashChatHeaders(true),
      body: JSON.stringify({
        chat_id: dashChatState.activeChatId || "",
        question_id: questionId,
        status: status
      })
    });
    if (res.status === 401) {
      dashChatState.authRequired = true;
      renderDashboardChat([]);
      return;
    }
    const data = await res.json();
    if (res.ok && Array.isArray(data.messages)) {
      persistChatStateToStorage(user, data);
      renderDashboardChat(data.messages);
    }
  } catch (err) {
  } finally {
    dashChatState.resolvingQuestionId = "";
    renderDashboardChat(dashChatState.messages);
  }
}

async function clearDashboardChat() {
  const user = getDashChatUser();
  if (dashChatState.messages.length === 0) return;
  try {
    const res = await fetch("/api/dashboard-chat/new", {
      method: "POST",
      headers: getDashChatHeaders(true),
      body: JSON.stringify({})
    });
    if (res.status === 401) {
      dashChatState.authRequired = true;
      renderDashboardChat([]);
      return;
    }
    if (res.ok) {
      const data = await res.json();
      persistChatStateToStorage(user, data);
      renderDashboardChat([]);
      return;
    }
  } catch (e) { }
  renderDashboardChat([]);
}

async function switchSavedChat(chatId) {
  const user = getDashChatUser();
  if (!chatId) return;
  try {
    const res = await fetch("/api/dashboard-chat/switch", {
      method: "POST",
      headers: getDashChatHeaders(true),
      body: JSON.stringify({ chat_id: chatId })
    });
    if (res.status === 401) {
      dashChatState.authRequired = true;
      renderDashboardChat([]);
      return;
    }
    if (res.ok) {
      const data = await res.json();
      dashChatState.drawerOpen = false;
      persistChatStateToStorage(user, data);
      renderDashboardChat(Array.isArray(data.messages) ? data.messages : []);
      return;
    }
  } catch (e) { }
  const localMatch = (dashChatState.savedChats || []).find(s => String(s.id) === String(chatId));
  if (localMatch) {
    dashChatState.drawerOpen = false;
    dashChatState.activeChatId = localMatch.id;
    renderDashboardChat(localMatch.messages || []);
  }
}

function useDashChatPrompt(promptText) {
  const input = document.getElementById("dashChatInput");
  if (!input) return;
  input.value = promptText;
  sendDashboardChatMessage();
}

function handleDashChatKeydown(e) {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendDashboardChatMessage();
  }
}

function autoResizeDashChatInput(el) {
  if (!el) return;
  el.style.height = "auto";
  el.style.height = Math.min(el.scrollHeight, 130) + "px";
}

window.dashChatState = dashChatState;
window.sendDashboardChatMessage = sendDashboardChatMessage;
window.markChatQuestionResolution = markChatQuestionResolution;
window.clearDashboardChat = clearDashboardChat;
window.toggleSavedChatsDrawer = toggleSavedChatsDrawer;
window.switchSavedChat = switchSavedChat;
window.useDashChatPrompt = useDashChatPrompt;
window.handleDashChatKeydown = handleDashChatKeydown;
window.autoResizeDashChatInput = autoResizeDashChatInput;

document.addEventListener("DOMContentLoaded", () => {
  startDashChatClock();
  loadDashboardChat();
});
