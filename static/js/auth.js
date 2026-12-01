var state = window.state = window.state || {};

function switchRole(role) {
  const demoUsers = {
    student: {
      id: "u-student-1",
      name: "Alex Rivera",
      email: "student@doubtsolver.com",
      role: "student",
      grade: "12th Grade"
    },
    teacher: {
      id: "u-teacher-1",
      name: "Prof. Sarah Jenkins",
      email: "teacher@doubtsolver.com",
      role: "teacher",
      subject: "Mathematics"
    },
    admin: {
      id: "u-admin-1",
      name: "System Administrator",
      email: "admin@doubtsolver.com",
      role: "admin"
    }
  };

  if (demoUsers[role]) {
    state.user = demoUsers[role];
    localStorage.setItem("user", JSON.stringify(state.user));
    updateUserUI();
    if (role === "teacher") {
      window.location.href = "/teacher";
    } else if (role === "admin") {
      window.location.href = "/admin";
    } else {
      window.location.href = "/";
    }
  }
}

function updateUserUI() {
  const avatar = document.getElementById("userAvatar");
  const nameHeader = document.getElementById("userNameHeader");
  const roleHeader = document.getElementById("userRoleHeader");
  const heroName = document.getElementById("heroUserName");
  const modalName = document.getElementById("modalCurrentUserName");
  const modalRole = document.getElementById("modalCurrentUserRole");

  const initial = state.user && state.user.name ? state.user.name[0].toUpperCase() : "U";
  if (avatar) avatar.textContent = initial;
  if (nameHeader && state.user) nameHeader.textContent = state.user.name;
  if (roleHeader && state.user) roleHeader.textContent = state.user.role;
  if (heroName && state.user && state.user.name) heroName.textContent = state.user.name.split(" ")[0];
  if (modalName && state.user) modalName.textContent = state.user.name;
  if (modalRole && state.user) modalRole.textContent = state.user.role;

  document.querySelectorAll(".role-pill").forEach(pill => {
    pill.classList.toggle("active", state.user && pill.getAttribute("data-role") === state.user.role);
  });

  const isTeacher = Boolean(state.user && state.user.role === "teacher");
  const isTeacherPage = window.location.pathname.startsWith("/teacher");
  const isAdminPage = window.location.pathname.startsWith("/admin");
  const hideStudentSections = isTeacher || isTeacherPage || isAdminPage;

  const studentGroup = document.getElementById("studentNavGroup");
  const dashItem = document.getElementById("navItemDashboard");
  const askItem = document.getElementById("navItemAskDoubt");
  const histItem = document.getElementById("navItemHistory");
  const bookmarksItem = document.getElementById("navItemBookmarks");
  const quizItem = document.getElementById("navItemQuiz");
  const recsItem = document.getElementById("navItemRecommendations");

  if (studentGroup) studentGroup.style.display = hideStudentSections ? "none" : "";
  if (dashItem) dashItem.style.display = hideStudentSections ? "none" : "";
  if (askItem) askItem.style.display = hideStudentSections ? "none" : "";
  if (histItem) histItem.style.display = hideStudentSections ? "none" : "";
  if (bookmarksItem) bookmarksItem.style.display = hideStudentSections ? "none" : "";
  if (quizItem) quizItem.style.display = hideStudentSections ? "none" : "";
  if (recsItem) recsItem.style.display = hideStudentSections ? "none" : "";

  const logoBrand = document.querySelector(".logo-brand");
  if (logoBrand) {
    if (isAdminPage) {
      logoBrand.href = "/admin";
    } else if (isTeacher) {
      logoBrand.href = "/teacher";
    }
  }

  const teacherGroup = document.getElementById("teacherNavGroup");
  const adminGroup = document.getElementById("adminNavGroup");

  if (teacherGroup) {
    teacherGroup.style.display = isAdminPage ? "none" : ((hideStudentSections || (state.user && state.user.role === "admin")) ? "block" : "none");
  }
  if (adminGroup) {
    adminGroup.style.display = (isAdminPage || (state.user && state.user.role === "admin")) ? "block" : "none";
  }

  const settingsBtn = document.getElementById("btnSettingsModal");
  if (settingsBtn) {
    const isStudent = !state.user || state.user.role === "student";
    const isStudentDashboard = window.location.pathname === "/" || window.location.pathname === "/dashboard";
    if (isStudent || isStudentDashboard || (state.user && state.user.role !== "admin")) {
      if (isAdminPage || (state.user && state.user.role === "admin") || isStudent || isStudentDashboard || isTeacher || isTeacherPage) {
        settingsBtn.style.display = "none";
      } else {
        settingsBtn.style.display = "inline-flex";
      }
    }
  }
}

function openForgotPassword() {
  closeModal("loginModal");
  openModal("forgotModal");
}

async function handleUserLogin(e) {
  e.preventDefault();
  const email = document.getElementById("loginEmail").value.trim().toLowerCase();
  const password = document.getElementById("loginPassword").value;

  try {
    let data = null;
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password })
    });
    if (res.ok) {
      data = await res.json();
    } else {
      const archive = typeof loadUserArchive === "function" ? loadUserArchive({ email }) : null;
      const pwHash = typeof computeCredCheck === "function" ? await computeCredCheck(email, password) : "";
      if (archive && archive.pw_check && pwHash && archive.pw_check === pwHash) {
        const resRestore = await fetch("/api/auth/restore-login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            email,
            password,
            user: archive.user || { email },
            doubts: archive.doubts || [],
            quizzes: archive.quizzes || [],
            chat_messages: archive.chat_messages || [],
            saved_chats: archive.saved_chats || [],
            active_chat_id: archive.active_chat_id || ""
          })
        });
        if (resRestore.ok) {
          data = await resRestore.json();
        }
      }
      if (!data) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.error || "Login failed");
      }
    }

    state.user = data.user;
    localStorage.setItem("user", JSON.stringify(data.user));
    if (data.token) localStorage.setItem("token", data.token);
    if (typeof computeCredCheck === "function" && typeof saveUserArchive === "function") {
      const pwHash = await computeCredCheck(email, password);
      saveUserArchive(data.user, { user: data.user, pw_check: pwHash });
    }
    if (typeof ensureUserDataSynced === "function") {
      await ensureUserDataSynced(true);
    }
    updateUserUI();
    const modal = document.getElementById("loginModal");
    if (modal) closeModal("loginModal");
    window.location.href = data.user.role === "teacher" ? "/teacher" : (data.user.role === "admin" ? "/admin" : "/");
  } catch (err) {
    alert(err.message || "Invalid credentials");
  }
}

async function handleForgotPassword(e) {
  e.preventDefault();
  const email = document.getElementById("forgotEmail").value.trim();
  const new_password = document.getElementById("forgotNewPassword").value;

  try {
    const res = await fetch("/api/auth/forgot-password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, new_password })
    });
    const data = await res.json();
    alert(data.message);
    closeModal("forgotModal");
    openModal("loginModal");
  } catch (err) {
    alert(err.message || "Failed to reset password");
  }
}

function handleLogout() {
  if (typeof saveUserArchive === "function" && state && state.user) {
    const patch = { user: state.user };
    if (Array.isArray(state.doubts) && state.doubts.length > 0) patch.doubts = state.doubts;
    if (window.dashChatState && Array.isArray(window.dashChatState.messages) && window.dashChatState.messages.length > 0) {
      patch.chat_messages = window.dashChatState.messages;
    }
    if (window.dashChatState && Array.isArray(window.dashChatState.savedChats) && window.dashChatState.savedChats.length > 0) {
      patch.saved_chats = window.dashChatState.savedChats;
    }
    if (window.dashChatState && window.dashChatState.activeChatId) {
      patch.active_chat_id = window.dashChatState.activeChatId;
    }
    saveUserArchive(state.user, patch);
  }
  localStorage.removeItem("user");
  localStorage.removeItem("token");
  try {
    sessionStorage.clear();
  } catch (e) { }
  window.location.href = "/login";
}

function fillCredentials(role) {
  const creds = {
    student: { email: "student@doubtsolver.com", pass: "StudentPass@123" },
    teacher: { email: "teacher@doubtsolver.com", pass: "TeacherPass@123" },
    admin: { email: "admin@doubtsolver.com", pass: "AdminPass@123" }
  };
  const target = creds[role];
  if (target) {
    const emailInput = document.getElementById("loginEmail");
    const passInput = document.getElementById("loginPassword");
    if (emailInput) emailInput.value = target.email;
    if (passInput) passInput.value = target.pass;
    const tabLogin = document.getElementById("tabBtnLogin");
    if (tabLogin && typeof showAuthTab === "function") showAuthTab("login");
  }
}

function showAuthTab(tab) {
  const loginForm = document.getElementById("authLoginForm");
  const regForm = document.getElementById("authRegisterForm");
  const tabLogin = document.getElementById("tabBtnLogin");
  const tabReg = document.getElementById("tabBtnRegister");
  const heading = document.getElementById("authMainHeading");
  const subtitle = document.getElementById("authMainSubtitle");
  const switchText = document.getElementById("authSwitchPromptText");
  const switchLink = document.getElementById("authSwitchLink");

  if (tab === "register") {
    if (loginForm) { loginForm.classList.add("hidden"); loginForm.style.display = "none"; }
    if (regForm) { regForm.classList.remove("hidden"); regForm.style.display = "block"; }
    if (tabLogin) tabLogin.classList.remove("active");
    if (tabReg) tabReg.classList.add("active");
    if (heading) heading.textContent = "Sign Up";
    if (subtitle) subtitle.textContent = "Create an account to start solving doubts and practicing quizzes.";
    if (switchText) switchText.textContent = "Already have an account?";
    if (switchLink) {
      switchLink.textContent = "Sign in";
      switchLink.onclick = () => showAuthTab("login");
    }
  } else {
    if (loginForm) { loginForm.classList.remove("hidden"); loginForm.style.display = "block"; }
    if (regForm) { regForm.classList.add("hidden"); regForm.style.display = "none"; }
    if (tabLogin) tabLogin.classList.add("active");
    if (tabReg) tabReg.classList.remove("active");
    if (heading) heading.textContent = "Login";
    if (subtitle) subtitle.textContent = "Welcome! Login to access your personalized learning dashboard.";
    if (switchText) switchText.textContent = "New User?";
    if (switchLink) {
      switchLink.textContent = "Signup";
      switchLink.onclick = () => showAuthTab("register");
    }
  }
}

async function handleUserRegister(e) {
  if (e) e.preventDefault();
  const name = document.getElementById("regName") ? document.getElementById("regName").value.trim() : "";
  const email = document.getElementById("regEmail") ? document.getElementById("regEmail").value.trim() : "";
  const password = document.getElementById("regPassword") ? document.getElementById("regPassword").value : "";
  const role = document.getElementById("regRole") ? document.getElementById("regRole").value : "student";

  try {
    const res = await fetch("/api/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, email, password, role })
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || "Registration failed");
    }
    const data = await res.json();
    if (typeof state !== "undefined" && state) {
      state.user = data.user;
    } else if (typeof window !== "undefined" && window.state) {
      window.state.user = data.user;
    }
    localStorage.setItem("user", JSON.stringify(data.user));
    if (data.token) localStorage.setItem("token", data.token);
    if (typeof computeCredCheck === "function" && typeof saveUserArchive === "function") {
      const pwHash = await computeCredCheck(email, password);
      saveUserArchive(data.user, { user: data.user, pw_check: pwHash });
    }
    if (typeof ensureUserDataSynced === "function") {
      await ensureUserDataSynced(true);
    }
    alert("Account created successfully!");
    window.location.href = role === "teacher" ? "/teacher" : (role === "admin" ? "/admin" : "/");
  } catch (err) {
    alert(err.message || "Failed to register");
  }
}

const defaultFirebaseConfig = {
  apiKey: "AIzaSyDbmYlDvjIHtrHBovHq4pKmMY93tFrh4Xg",
  authDomain: "ai-doubt-solver-9798f.firebaseapp.com",
  projectId: "ai-doubt-solver-9798f",
  storageBucket: "ai-doubt-solver-9798f.firebasestorage.app",
  messagingSenderId: "465922307559",
  appId: "1:465922307559:web:78830d128d1389646cb942",
  measurementId: "G-Q36EW23QWS"
};

function getFirebaseAuth() {
  try {
    if (typeof firebase !== "undefined" && firebase.apps) {
      if (!firebase.apps.length) {
        firebase.initializeApp(defaultFirebaseConfig);
      }
      return firebase.auth();
    }
  } catch (e) { }
  return null;
}

async function completeGoogleLogin(googleUser) {
  const selectedRole = document.getElementById("regRole") ? document.getElementById("regRole").value : "student";
  const userRole = (selectedRole === "teacher" || selectedRole === "admin") ? selectedRole : (googleUser.role || "student");
  googleUser.role = userRole;

  const localUser = {
    id: "u-" + btoa(googleUser.email).replace(/=/g, "").slice(0, 8),
    name: googleUser.name,
    email: googleUser.email,
    role: userRole,
    grade: "12th Grade",
    photo_url: googleUser.photo_url || ""
  };
  if (typeof state !== "undefined" && state) {
    state.user = localUser;
  } else if (typeof window !== "undefined" && window.state) {
    window.state.user = localUser;
  }
  localStorage.setItem("user", JSON.stringify(localUser));

  try {
    const res = await fetch("/api/auth/google", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(googleUser)
    });
    if (res.ok) {
      const data = await res.json();
      if (data && data.user) {
        if (typeof state !== "undefined" && state) {
          state.user = data.user;
        } else if (typeof window !== "undefined" && window.state) {
          window.state.user = data.user;
        }
        localStorage.setItem("user", JSON.stringify(data.user));
        if (data.token) localStorage.setItem("token", data.token);
      }
    }
  } catch (err) { }

  if (typeof ensureUserDataSynced === "function") {
    await ensureUserDataSynced(true);
  }
  window.location.href = userRole === "teacher" ? "/teacher" : (userRole === "admin" ? "/admin" : "/");
}

async function handleGoogleSignIn() {
  const btn = document.getElementById("btnGoogleSignIn");
  const origHtml = btn ? btn.innerHTML : "";
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = "<span>Connecting to Firebase Google...</span>";
  }

  const auth = getFirebaseAuth();
  if (auth) {
    try {
      const provider = new firebase.auth.GoogleAuthProvider();
      provider.addScope("profile");
      provider.addScope("email");
      provider.setCustomParameters({ prompt: "select_account" });

      const result = await auth.signInWithPopup(provider);
      if (result && result.user) {
        const u = result.user;
        const googleUser = {
          email: u.email,
          name: u.displayName || u.email.split("@")[0],
          photo_url: u.photoURL || ("https:/" + "/lh3.googleusercontent.com/a/default-user"),
          firebase_uid: u.uid
        };
        await completeGoogleLogin(googleUser);
        return;
      }
    } catch (popupErr) {
      if (popupErr.code === "auth/popup-closed-by-user" || popupErr.code === "auth/cancelled-popup-request") {
        if (btn) {
          btn.disabled = false;
          btn.innerHTML = origHtml;
        }
        return;
      }
      if (popupErr.code === "auth/popup-blocked") {
        try {
          const provider = new firebase.auth.GoogleAuthProvider();
          provider.addScope("profile");
          provider.addScope("email");
          provider.setCustomParameters({ prompt: "select_account" });
          await auth.signInWithRedirect(provider);
          return;
        } catch (redirErr) { }
      }
    }
  }

  if (btn) {
    btn.disabled = false;
    btn.innerHTML = origHtml;
  }
  const emailInput = document.getElementById("loginEmail");
  const modalInput = document.getElementById("googleAccountEmail");
  if (modalInput) {
    if (emailInput && emailInput.value && emailInput.value.includes("@")) {
      modalInput.value = emailInput.value.trim();
    } else {
      modalInput.value = "";
    }
  }
  openModal("googleAuthModal");
  if (modalInput) setTimeout(() => modalInput.focus(), 150);
}

async function handleGoogleModalSubmit(e) {
  if (e) e.preventDefault();
  const input = document.getElementById("googleAccountEmail");
  const email = input ? input.value.trim().toLowerCase() : "";
  if (!email || !email.includes("@")) {
    alert("Please enter a valid Google mail id");
    return;
  }

  const btn = document.getElementById("btnGoogleModalSubmit");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Signing in...";
  }

  const name = email.split("@")[0].replace(/[._]/g, " ").replace(/\b\w/g, c => c.toUpperCase());
  const selectedRole = document.getElementById("regRole") ? document.getElementById("regRole").value : "student";
  const userRole = (selectedRole === "teacher" || selectedRole === "admin") ? selectedRole : "student";

  const googleUser = {
    email: email,
    name: name,
    photo_url: "https:/" + "/lh3.googleusercontent.com/a/default-user",
    role: userRole,
    firebase_uid: "firebase-" + btoa(email).replace(/=/g, "").slice(0, 12)
  };

  closeModal("googleAuthModal");
  await completeGoogleLogin(googleUser);
}

window.switchRole = switchRole;
window.updateUserUI = updateUserUI;
window.openForgotPassword = openForgotPassword;
window.handleUserLogin = handleUserLogin;
window.handleForgotPassword = handleForgotPassword;
window.handleLogout = handleLogout;
window.fillCredentials = fillCredentials;
window.showAuthTab = showAuthTab;
window.handleUserRegister = handleUserRegister;
window.handleGoogleSignIn = handleGoogleSignIn;
window.handleGoogleModalSubmit = handleGoogleModalSubmit;
