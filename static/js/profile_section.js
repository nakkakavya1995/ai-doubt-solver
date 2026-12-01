function getActiveProfileUser() {
  try {
    const saved = localStorage.getItem("user");
    if (saved) {
      const parsed = JSON.parse(saved);
      if (parsed && (parsed.id || parsed.email || parsed.name)) return parsed;
    }
  } catch (e) { }
  if (window.state && window.state.user) return window.state.user;
  const path = window.location.pathname || "";
  if (path.startsWith("/teacher")) {
    return { id: "u-teacher-1", name: "Prof. Sarah Jenkins", email: "teacher@doubtsolver.com", role: "teacher", subject: "Mathematics" };
  }
  if (path.startsWith("/admin")) {
    return { id: "u-admin-1", name: "System Administrator", email: "admin@doubtsolver.com", role: "admin" };
  }
  return { id: "u-student-1", name: "Alex Rivera", email: "student@doubtsolver.com", role: "student", grade: "12th Grade" };
}

function renderDashboardProfileSection() {
  const section = document.getElementById("dashboardProfileSection");
  if (!section) return;

  const user = getActiveProfileUser();
  const role = String(user.role || "student").toLowerCase();
  const displayName = user.name || (user.email ? user.email.split("@")[0] : "User");
  const initial = displayName ? displayName.charAt(0).toUpperCase() : "U";

  const avatarEl = document.getElementById("profileSectionAvatar");
  if (avatarEl) {
    if (user.photo_url) {
      const img = document.createElement("img");
      img.src = user.photo_url;
      img.alt = displayName;
      img.className = "profile-section-avatar-img";
      img.onerror = function () {
        avatarEl.textContent = initial;
      };
      avatarEl.innerHTML = "";
      avatarEl.appendChild(img);
    } else {
      avatarEl.textContent = initial;
    }
  }

  const nameEl = document.getElementById("profileSectionName");
  if (nameEl) nameEl.textContent = displayName;

  const emailEl = document.getElementById("profileSectionEmail");
  if (emailEl) emailEl.textContent = user.email || "Not provided";

  const roleBadgeEl = document.getElementById("profileSectionRoleBadge");
  if (roleBadgeEl) {
    roleBadgeEl.textContent = role.charAt(0).toUpperCase() + role.slice(1);
    roleBadgeEl.classList.remove("role-student", "role-teacher", "role-admin");
    roleBadgeEl.classList.add(`role-${role}`);
  }

  const idEl = document.getElementById("profileSectionId");
  if (idEl) idEl.textContent = user.id || "-";

  const roleTextEl = document.getElementById("profileSectionRoleText");
  if (roleTextEl) roleTextEl.textContent = role.charAt(0).toUpperCase() + role.slice(1);

  const extraLabelEl = document.getElementById("profileSectionExtraLabel");
  const extraValEl = document.getElementById("profileSectionExtraValue");
  if (extraLabelEl && extraValEl) {
    if (role === "teacher") {
      extraLabelEl.textContent = "Assigned Subject";
      extraValEl.textContent = user.subject || "General";
    } else if (role === "admin") {
      extraLabelEl.textContent = "Access Level";
      extraValEl.textContent = "Full System Access";
    } else {
      extraLabelEl.textContent = "Grade / Level";
      extraValEl.textContent = user.grade || "General";
    }
  }

  const providerEl = document.getElementById("profileSectionProvider");
  if (providerEl) {
    const isGoogle = user.auth_provider === "google" || Boolean(user.firebase_uid);
    providerEl.textContent = isGoogle ? "Google Account" : "Email & Password";
  }
}

window.renderDashboardProfileSection = renderDashboardProfileSection;

document.addEventListener("DOMContentLoaded", () => {
  renderDashboardProfileSection();
});
