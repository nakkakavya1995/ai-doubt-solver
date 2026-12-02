function escapeYtHtml(val) {
  if (typeof escapeHtml === "function") return escapeHtml(val || "");
  return String(val || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function isValidYtVideo(video) {
  return Boolean(video && video.video_id && /^[A-Za-z0-9_-]{11}$/.test(String(video.video_id)));
}

function buildYoutubeVideoCardHtml(video, compact) {
  if (!isValidYtVideo(video)) return "";
  const vid = String(video.video_id).trim();
  const title = escapeYtHtml(video.title || "Recommended Video Tutorial");
  const channel = escapeYtHtml(video.channel || "YouTube");
  const duration = video.duration ? ` • ${escapeYtHtml(video.duration)}` : "";
  const watchUrl = escapeYtHtml(video.watch_url || `https://www.youtube.com/watch?v=${vid}`);
  const embedUrl = escapeYtHtml(video.embed_url || `https://www.youtube.com/embed/${vid}?rel=0`);
  const cardClass = compact ? "yt-video-card compact" : "yt-video-card";

  return `
    <div class="${cardClass}">
      <div class="yt-video-head">
        <span class="yt-video-badge">▶ Related YouTube Video</span>
        <a class="yt-video-ext-link" href="${watchUrl}" target="_blank" rel="noopener noreferrer">Watch on YouTube ↗</a>
      </div>
      <div class="yt-video-title">${title}</div>
      <div class="yt-video-meta">${channel}${duration}</div>
      <div class="yt-video-frame-wrap">
        <iframe
          class="yt-video-iframe"
          src="${embedUrl}"
          title="${title}"
          loading="lazy"
          referrerpolicy="strict-origin-when-cross-origin"
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
          allowfullscreen></iframe>
      </div>
    </div>
  `;
}

async function renderDoubtSolutionVideo(doubt) {
  const container = document.getElementById("solutionVideoSection");
  if (!container || !doubt) return;

  let video = doubt.youtube_video || (doubt.solution && doubt.solution.youtube_video) || null;

  if (!isValidYtVideo(video)) {
    try {
      const params = new URLSearchParams();
      if (doubt.question) params.set("q", doubt.question);
      else if (doubt.title) params.set("q", doubt.title);
      if (doubt.subject) params.set("subject", doubt.subject);
      if (doubt.code_language) params.set("code_language", doubt.code_language);
      if (doubt.solution && (doubt.solution.key_takeaway || doubt.solution.summary)) {
        params.set("hint", doubt.solution.key_takeaway || doubt.solution.summary);
      }
      const res = await fetch(`/api/youtube/recommend?${params.toString()}`);
      if (res.ok) {
        const data = await res.json();
        if (data && isValidYtVideo(data.youtube_video)) {
          video = data.youtube_video;
          doubt.youtube_video = video;
        }
      }
    } catch (e) { }
  }

  if (!isValidYtVideo(video)) {
    container.classList.add("hidden");
    container.innerHTML = "";
    return;
  }

  container.innerHTML = buildYoutubeVideoCardHtml(video, false);
  container.classList.remove("hidden");
}

(function hookDoubtDetailYoutube() {
  if (typeof window.loadDoubtDetail === "function") {
    const origLoadDoubtDetail = window.loadDoubtDetail;
    window.loadDoubtDetail = async function (id) {
      await origLoadDoubtDetail.apply(this, arguments);
      if (window.state && window.state.currentDoubt) {
        await renderDoubtSolutionVideo(window.state.currentDoubt);
      }
    };
  }
})();

window.buildYoutubeVideoCardHtml = buildYoutubeVideoCardHtml;
window.renderDoubtSolutionVideo = renderDoubtSolutionVideo;
