function getInitialStoredUser() {
  try {
    const raw = localStorage.getItem("user");
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && parsed.id) return parsed;
    }
  } catch (e) { }
  return {
    id: "u-student-1",
    name: "Alex Rivera",
    email: "student@doubtsolver.com",
    role: "student",
    grade: "12th Grade"
  };
}

var state = window.state = window.state || {
  user: getInitialStoredUser(),
  theme: localStorage.getItem("theme") || "light",
  currentView: "dashboard",
  currentDoubt: null,
  activeInputType: "text",
  activeExplanationLevel: "intermediate",
  selectedFile: null,
  quizData: null,
  quizIndex: 0,
  quizAnswers: {},
  quizTopicMode: "solved",
  feedbackRating: 5
};

function initTheme() {
  document.documentElement.setAttribute("data-theme", state.theme);
  const btn = document.getElementById("btnThemeToggle");
  if (btn) btn.textContent = state.theme === "dark" ? "☼" : "☾";
}

function toggleTheme() {
  state.theme = state.theme === "light" ? "dark" : "light";
  localStorage.setItem("theme", state.theme);
  initTheme();
}

function toggleSidebar() {
  const sidebar = document.getElementById("appSidebar");
  if (sidebar) sidebar.classList.toggle("open");
}

function navigateTo(viewName, params = {}) {
  if (viewName === "dashboard") window.location.href = (state.user && state.user.role === "teacher") ? "/teacher" : "/";
  else if (viewName === "ask") window.location.href = "/ask";
  else if (viewName === "doubt-detail" && params.id) window.location.href = `/doubt/${params.id}`;
  else if (viewName === "history") window.location.href = "/history";
  else if (viewName === "bookmarks") window.location.href = "/bookmarks";
  else if (viewName === "quiz") window.location.href = "/quiz";
  else if (viewName === "recommendations") window.location.href = "/recommendations";
  else if (viewName === "teacher") window.location.href = "/teacher";
  else if (viewName === "admin") window.location.href = "/admin";
}

function openModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.add("open");
}

function closeModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.remove("open");
}

function setRating(r) {
  state.feedbackRating = r;
  const group = document.getElementById("starRatingGroup");
  const stars = (group && group.children) ? group.children : [];
  for (let i = 0; i < stars.length; i++) {
    stars[i].style.color = (i < r) ? "#fbbf24" : "var(--border)";
  }
}

async function handleSubmitFeedback(e) {
  e.preventDefault();
  if (!state.currentDoubt) return;

  const comment = document.getElementById("feedbackComment").value.trim();
  const reportIssue = document.getElementById("checkReportIssue").checked;

  try {
    const res = await fetch(`/api/doubts/${state.currentDoubt.id}/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        rating: state.feedbackRating,
        comment,
        helpful: state.feedbackRating >= 4,
        report_issue: reportIssue
      })
    });
    const fbData = await res.json().catch(() => ({}));
    if (fbData && fbData.feedback && state.currentDoubt) {
      state.currentDoubt.feedback = fbData.feedback;
      saveUserArchive(state.user, { doubts: [state.currentDoubt] });
    }
    alert("Feedback submitted successfully. Thank you!");
    setTimeout(loadNotifications, 300);
  } catch (err) {
    alert("Failed to submit feedback");
  }
}

function renderMath(text) {
  if (!text) return "";
  let out = text;

  out = out.replace(/\\\[([\s\S]*?)\\\]/g, (match, formula) => {
    try {
      if (typeof katex !== "undefined") {
        return `<div class="katex-display my-2">${katex.renderToString(formula.trim(), { displayMode: true, throwOnError: false })}</div>`;
      }
    } catch (e) { }
    return match;
  });

  out = out.replace(/\\\(([\s\S]*?)\\\)/g, (match, formula) => {
    try {
      if (typeof katex !== "undefined") {
        return `<span class="katex-inline">${katex.renderToString(formula.trim(), { displayMode: false, throwOnError: false })}</span>`;
      }
    } catch (e) { }
    return match;
  });

  out = out.replace(/\$\$([\s\S]*?)\$\$/g, (match, formula) => {
    try {
      if (typeof katex !== "undefined") {
        return `<div class="katex-display my-2">${katex.renderToString(formula.trim(), { displayMode: true, throwOnError: false })}</div>`;
      }
    } catch (e) { }
    return match;
  });

  out = out.replace(/\$([^\$\n]+?)\$/g, (match, formula) => {
    try {
      if (typeof katex !== "undefined") {
        return `<span class="katex-inline">${katex.renderToString(formula.trim(), { displayMode: false, throwOnError: false })}</span>`;
      }
    } catch (e) { }
    return match;
  });

  out = out.replace(/\n/g, "<br>");
  return out;
}

function copyCode(elementId) {
  const el = document.getElementById(elementId);
  if (!el) return;
  navigator.clipboard.writeText(el.textContent);
  alert("Code copied to clipboard!");
}

function escapeHtml(str) {
  if (!str) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function parseUtcDate(ts) {
  if (!ts) return new Date();
  if (ts instanceof Date) return ts;
  const str = String(ts).trim();
  if (!str) return new Date();
  const isoStr = (str.endsWith("Z") || str.includes("+") || (str.length > 10 && str.lastIndexOf("-") > 10)) ? str : str + "Z";
  const d = new Date(isoStr);
  return isNaN(d.getTime()) ? new Date(ts) : d;
}

function formatLocalTime(ts) {
  if (!ts) return "";
  return parseUtcDate(ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function formatLocalDate(ts) {
  if (!ts) return "";
  return parseUtcDate(ts).toLocaleDateString();
}

function formatLocalDateTime(ts) {
  if (!ts) return "";
  return parseUtcDate(ts).toLocaleString([], { dateStyle: "short", timeStyle: "short" });
}


function getUserArchiveKey(user) {
  const u = user || (window.state && window.state.user);
  if (!u) return null;
  const key = (u.email || u.id || "").toString().trim().toLowerCase();
  return key ? `ds_persist_v1:${key}` : null;
}

function loadUserArchive(user) {
  const key = getUserArchiveKey(user);
  const empty = { user: null, pw_check: "", doubts: [], quizzes: [], chat_messages: [], saved_chats: [], active_chat_id: "" };
  if (!key) return empty;
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return empty;
    const parsed = JSON.parse(raw);
    return {
      user: parsed.user || null,
      pw_check: parsed.pw_check || "",
      doubts: Array.isArray(parsed.doubts) ? parsed.doubts : [],
      quizzes: Array.isArray(parsed.quizzes) ? parsed.quizzes : [],
      chat_messages: Array.isArray(parsed.chat_messages) ? parsed.chat_messages : [],
      saved_chats: Array.isArray(parsed.saved_chats) ? parsed.saved_chats : [],
      active_chat_id: parsed.active_chat_id || ""
    };
  } catch (e) {
    return empty;
  }
}

function _mergeItemsById(existing, incoming, isQuiz) {
  const map = new Map();
  (existing || []).forEach(item => {
    if (item && item.id) map.set(String(item.id), item);
  });
  (incoming || []).forEach(item => {
    if (!item || !item.id) return;
    const id = String(item.id);
    const prev = map.get(id);
    if (!prev) {
      map.set(id, item);
    } else if (isQuiz) {
      if (prev.status === "Completed" && item.status !== "Completed") {
        map.set(id, prev);
      } else {
        map.set(id, item);
      }
    } else {
      const prevFups = Array.isArray(prev.follow_ups) ? prev.follow_ups.length : 0;
      const newFups = Array.isArray(item.follow_ups) ? item.follow_ups.length : 0;
      const merged = Object.assign({}, prev, item);
      if (prevFups > newFups) merged.follow_ups = prev.follow_ups;
      if (prev.bookmarked && item.bookmarked === undefined) merged.bookmarked = true;
      if (prev.feedback && !item.feedback) merged.feedback = prev.feedback;
      map.set(id, merged);
    }
  });
  return Array.from(map.values());
}

function _mergeMessagesById(existing, incoming) {
  const map = new Map();
  (existing || []).concat(incoming || []).forEach(m => {
    if (!m) return;
    const id = String(m.id || `${m.sender || ""}-${m.timestamp || ""}-${(m.text || "").slice(0, 20)}`);
    if (!map.has(id)) map.set(id, m);
  });
  return Array.from(map.values()).sort((a, b) => String(a.timestamp || "").localeCompare(String(b.timestamp || "")));
}

function _mergeSavedChats(existing, incoming) {
  const map = new Map();
  (existing || []).concat(incoming || []).forEach(s => {
    if (!s || !s.id) return;
    const id = String(s.id);
    const prev = map.get(id);
    if (!prev) {
      map.set(id, Object.assign({}, s));
    } else {
      const mergedMsgs = _mergeMessagesById(prev.messages, s.messages);
      const prevTs = String(prev.updated_at || "");
      const newTs = String(s.updated_at || "");
      map.set(id, {
        id,
        title: s.title || prev.title || "Study Conversation",
        messages: mergedMsgs,
        created_at: prev.created_at || s.created_at || "",
        updated_at: newTs > prevTs ? newTs : prevTs
      });
    }
  });
  return Array.from(map.values()).sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")));
}

function saveUserArchive(user, patch) {
  const u = user || (window.state && window.state.user);
  const key = getUserArchiveKey(u);
  if (!key || !patch) return;
  const current = loadUserArchive(u);
  const next = {
    user: patch.user || current.user || u,
    pw_check: patch.pw_check || current.pw_check || "",
    doubts: patch.replaceDoubts ? (patch.doubts || []) : _mergeItemsById(current.doubts, patch.doubts || [], false),
    quizzes: patch.replaceQuizzes ? (patch.quizzes || []) : _mergeItemsById(current.quizzes, patch.quizzes || [], true),
    chat_messages: patch.clearChat ? [] : (patch.replaceChat ? (patch.chat_messages || []) : _mergeMessagesById(current.chat_messages, patch.chat_messages || [])),
    saved_chats: patch.replaceSavedChats ? (patch.saved_chats || []) : _mergeSavedChats(current.saved_chats, patch.saved_chats || []),
    active_chat_id: patch.active_chat_id !== undefined ? patch.active_chat_id : (current.active_chat_id || "")
  };
  try {
    localStorage.setItem(key, JSON.stringify(next));
  } catch (e) { }
}

async function computeCredCheck(email, password) {
  const raw = `${String(email || "").trim().toLowerCase()}:${String(password || "")}`;
  try {
    if (window.crypto && window.crypto.subtle) {
      const buf = new TextEncoder().encode(raw);
      const hashBuf = await window.crypto.subtle.digest("SHA-256", buf);
      return Array.from(new Uint8Array(hashBuf)).map(b => b.toString(16).padStart(2, "0")).join("");
    }
  } catch (e) { }
  let h = 2166136261;
  for (let i = 0; i < raw.length; i++) {
    h ^= raw.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return `fnv-${(h >>> 0).toString(16)}`;
}

async function ensureUserDataSynced(force) {
  const u = (window.state && window.state.user) || getInitialStoredUser();
  if (!u || !u.id) return null;
  if (!localStorage.getItem("user")) return null;
  if (!force && window.__userSyncPromise) {
    return window.__userSyncPromise;
  }
  const runSync = async () => {
    const archive = loadUserArchive(u);
    try {
      const res = await fetch("/api/user-data/sync", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          user_id: u.id,
          email: u.email || "",
          user: archive.user || u,
          doubts: archive.doubts || [],
          quizzes: archive.quizzes || [],
          chat_messages: archive.chat_messages || [],
          saved_chats: archive.saved_chats || [],
          active_chat_id: archive.active_chat_id || ""
        })
      });
      if (!res.ok) return null;
      const synced = await res.json();
      if (synced.user && synced.user.id) {
        if (window.state) window.state.user = synced.user;
        localStorage.setItem("user", JSON.stringify(synced.user));
      }
      saveUserArchive(synced.user || u, {
        user: synced.user || u,
        doubts: Array.isArray(synced.doubts) ? synced.doubts : [],
        quizzes: Array.isArray(synced.quizzes) ? synced.quizzes : [],
        chat_messages: Array.isArray(synced.chat_messages) ? synced.chat_messages : [],
        saved_chats: Array.isArray(synced.saved_chats) ? synced.saved_chats : [],
        active_chat_id: synced.active_chat_id || "",
        replaceDoubts: true,
        replaceQuizzes: true,
        replaceChat: true,
        replaceSavedChats: true
      });
      try {
        const activeId = (synced.user && synced.user.id) || u.id;
        if (Array.isArray(synced.doubts)) {
          sessionStorage.setItem(`cached_dash_doubts_${activeId}`, JSON.stringify(synced.doubts));
        }
        if (Array.isArray(synced.chat_messages)) {
          sessionStorage.setItem(`cached_dash_chat_${activeId}`, JSON.stringify(synced.chat_messages));
        }
      } catch (e) { }
      return synced;
    } catch (e) {
      return null;
    }
  };
  window.__userSyncPromise = runSync();
  return window.__userSyncPromise;
}

window.getInitialStoredUser = getInitialStoredUser;
window.getUserArchiveKey = getUserArchiveKey;
window.loadUserArchive = loadUserArchive;
window.saveUserArchive = saveUserArchive;
window.computeCredCheck = computeCredCheck;
window.ensureUserDataSynced = ensureUserDataSynced;
window.initTheme = initTheme;
window.toggleTheme = toggleTheme;
window.toggleSidebar = toggleSidebar;
window.navigateTo = navigateTo;
window.openModal = openModal;
window.closeModal = closeModal;
window.setRating = setRating;
window.handleSubmitFeedback = handleSubmitFeedback;
window.renderMath = renderMath;
window.copyCode = copyCode;
window.escapeHtml = escapeHtml;
window.parseUtcDate = parseUtcDate;
window.formatLocalTime = formatLocalTime;
window.formatLocalDate = formatLocalDate;
window.formatLocalDateTime = formatLocalDateTime;

document.addEventListener("mouseover", (e) => {
  const a = e.target.closest("a");
  if (a && a.href && a.origin === window.location.origin && !a.getAttribute("data-prefetched")) {
    a.setAttribute("data-prefetched", "true");
    const link = document.createElement("link");
    link.rel = "prefetch";
    link.href = a.href;
    document.head.appendChild(link);
  }
});

document.addEventListener("touchstart", (e) => {
  const a = e.target.closest("a");
  if (a && a.href && a.origin === window.location.origin && !a.getAttribute("data-prefetched")) {
    a.setAttribute("data-prefetched", "true");
    const link = document.createElement("link");
    link.rel = "prefetch";
    link.href = a.href;
    document.head.appendChild(link);
  }
}, { passive: true });
