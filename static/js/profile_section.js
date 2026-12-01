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

function applyAvatarElement(el, photoUrl, displayName, initial, imgClass) {
  if (!el) return;
  if (photoUrl) {
    const img = document.createElement("img");
    img.src = photoUrl;
    img.alt = displayName;
    img.className = imgClass;
    img.onerror = function () {
      el.textContent = initial;
    };
    el.innerHTML = "";
    el.appendChild(img);
  } else {
    el.textContent = initial;
  }
}

function renderDashboardProfileSection() {
  const section = document.getElementById("dashboardProfileSection");
  if (!section) return;

  const user = getActiveProfileUser();
  const role = String(user.role || "student").toLowerCase();
  const displayName = user.name || (user.email ? user.email.split("@")[0] : "User");
  const initial = displayName ? displayName.charAt(0).toUpperCase() : "U";

  applyAvatarElement(document.getElementById("profileSectionAvatar"), user.photo_url, displayName, initial, "profile-section-avatar-img");
  applyAvatarElement(document.getElementById("userAvatar"), user.photo_url, displayName, initial, "header-avatar-img");

  const removeBtn = document.getElementById("btnRemoveProfileImg");
  if (removeBtn) {
    removeBtn.classList.toggle("hidden", !user.photo_url);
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

function triggerProfileImageUpload() {
  const input = document.getElementById("profileImageInput");
  if (input) input.click();
}

function resizeProfileImageFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = function (ev) {
      const img = new Image();
      img.onload = function () {
        const maxSide = 240;
        let w = img.width;
        let h = img.height;
        if (w > maxSide || h > maxSide) {
          if (w >= h) {
            h = Math.round((h * maxSide) / w);
            w = maxSide;
          } else {
            w = Math.round((w * maxSide) / h);
            h = maxSide;
          }
        }
        const canvas = document.createElement("canvas");
        canvas.width = w;
        canvas.height = h;
        const ctx = canvas.getContext("2d");
        ctx.drawImage(img, 0, 0, w, h);
        resolve(canvas.toDataURL("image/jpeg", 0.85));
      };
      img.onerror = reject;
      img.src = ev.target.result;
    };
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

async function persistProfilePhoto(photoUrl) {
  const user = getActiveProfileUser();
  user.photo_url = photoUrl;
  if (window.state) window.state.user = user;
  try {
    if (localStorage.getItem("user") || photoUrl) {
      localStorage.setItem("user", JSON.stringify(user));
    }
  } catch (e) { }
  if (typeof saveUserArchive === "function") {
    saveUserArchive(user, { user });
  }
  renderDashboardProfileSection();

  try {
    const res = await fetch("/api/profile/photo", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: user.id || "",
        email: user.email || "",
        photo_url: photoUrl
      })
    });
    if (res.ok) {
      const data = await res.json();
      if (data && data.user) {
        if (window.state) window.state.user = data.user;
        localStorage.setItem("user", JSON.stringify(data.user));
        if (typeof saveUserArchive === "function") {
          saveUserArchive(data.user, { user: data.user });
        }
        renderDashboardProfileSection();
      }
    }
  } catch (e) { }
}

async function handleProfileImageUpload(event) {
  const file = event && event.target && event.target.files ? event.target.files[0] : null;
  if (!file) return;
  if (!file.type || !file.type.startsWith("image/")) {
    alert("Please choose a valid image file (PNG, JPG, WEBP, GIF).");
    return;
  }
  try {
    const dataUrl = await resizeProfileImageFile(file);
    await persistProfilePhoto(dataUrl);
  } catch (err) {
    alert("Failed to process selected image.");
  } finally {
    if (event && event.target) event.target.value = "";
  }
}

async function removeProfileImage() {
  await persistProfilePhoto("");
}

function focusDashboardProfile(e) {
  const section = document.getElementById("dashboardProfileSection");
  if (!section) return;
  if (e) e.preventDefault();
  section.scrollIntoView({ behavior: "smooth", block: "start" });
  section.classList.add("profile-highlight");
  setTimeout(() => section.classList.remove("profile-highlight"), 1600);
}

window.renderDashboardProfileSection = renderDashboardProfileSection;
window.triggerProfileImageUpload = triggerProfileImageUpload;
window.handleProfileImageUpload = handleProfileImageUpload;
window.removeProfileImage = removeProfileImage;
window.focusDashboardProfile = focusDashboardProfile;

document.addEventListener("DOMContentLoaded", () => {
  renderDashboardProfileSection();
});
