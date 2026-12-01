var dashChatState = {
  messages: [],
  sending: false,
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

function renderDashboardChat(messages) {
  const box = document.getElementById("dashChatMessages");
  if (!box) return;

  dashChatState.messages = Array.isArray(messages) ? messages : [];

  if (dashChatState.messages.length === 0 && !dashChatState.sending) {
    box.innerHTML = `
      <div class="dash-chat-empty">
        <div class="dash-chat-empty-icon">💬</div>
        <div class="dash-chat-empty-title">Start a Continuous AI Study Conversation</div>
        <div class="dash-chat-empty-desc">
          Ask any question below and follow up naturally. The AI remembers your conversation context in real time.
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

  let html = dashChatState.messages.map(m => {
    const senderLabel = m.sender === "student" ? "You" : "AI Tutor";
    const ts = m.timestamp || new Date().toISOString();
    return `
      <div class="dash-chat-msg ${m.sender === "student" ? "student" : "ai"}">
        <div class="dash-chat-msg-meta">
          <span>${senderLabel}</span>
          <span class="dash-chat-msg-time" data-ts="${escapeHtml(ts)}">${formatRealtimeMsgTime(ts)}</span>
        </div>
        <div class="dash-chat-msg-body">${formatChatBody(m.text)}</div>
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

async function loadDashboardChat() {
  const user = getDashChatUser();
  const cacheKey = `cached_dash_chat_${user.id}`;
  try {
    let cached = sessionStorage.getItem(cacheKey);
    if (!cached && typeof loadUserArchive === "function") {
      const archive = loadUserArchive(user);
      if (archive && Array.isArray(archive.chat_messages) && archive.chat_messages.length > 0) {
        cached = JSON.stringify(archive.chat_messages);
      }
    }
    if (cached) {
      const parsed = JSON.parse(cached);
      if (Array.isArray(parsed)) renderDashboardChat(parsed);
    }
  } catch (e) { }

  if (typeof ensureUserDataSynced === "function") {
    await ensureUserDataSynced(false);
  }

  try {
    const activeUser = getDashChatUser();
    const res = await fetch(`/api/dashboard-chat?user_id=${encodeURIComponent(activeUser.id)}`);
    if (!res.ok) return;
    const data = await res.json();
    const msgs = Array.isArray(data.messages) ? data.messages : [];
    sessionStorage.setItem(`cached_dash_chat_${activeUser.id}`, JSON.stringify(msgs));
    if (typeof saveUserArchive === "function") {
      saveUserArchive(activeUser, { chat_messages: msgs });
    }
    if (!dashChatState.sending) {
      renderDashboardChat(msgs);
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
    timestamp: new Date().toISOString()
  };

  dashChatState.messages.push(optimisticMsg);
  dashChatState.sending = true;
  input.value = "";
  input.style.height = "";
  if (btn) btn.disabled = true;
  renderDashboardChat(dashChatState.messages);

  try {
    const res = await fetch("/api/dashboard-chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: user.id,
        user_name: user.name || "Student",
        message: text
      })
    });
    const data = await res.json();
    dashChatState.sending = false;
    if (res.ok && Array.isArray(data.messages)) {
      sessionStorage.setItem(`cached_dash_chat_${user.id}`, JSON.stringify(data.messages));
      if (typeof saveUserArchive === "function") {
        saveUserArchive(user, { chat_messages: data.messages });
      }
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

async function clearDashboardChat() {
  const user = getDashChatUser();
  if (dashChatState.messages.length === 0) return;
  try {
    await fetch(`/api/dashboard-chat?user_id=${encodeURIComponent(user.id)}`, {
      method: "DELETE"
    });
  } catch (e) { }
  sessionStorage.removeItem(`cached_dash_chat_${user.id}`);
  if (typeof saveUserArchive === "function") {
    saveUserArchive(user, { clearChat: true });
  }
  renderDashboardChat([]);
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

window.sendDashboardChatMessage = sendDashboardChatMessage;
window.clearDashboardChat = clearDashboardChat;
window.useDashChatPrompt = useDashChatPrompt;
window.handleDashChatKeydown = handleDashChatKeydown;
window.autoResizeDashChatInput = autoResizeDashChatInput;

document.addEventListener("DOMContentLoaded", () => {
  startDashChatClock();
  loadDashboardChat();
});
