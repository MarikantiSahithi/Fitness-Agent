/* ─────────────────────────────────────────────────────────────
   FitCoach AI — Frontend Application Logic
   ───────────────────────────────────────────────────────────── */

"use strict";

// ── Markdown renderer setup ────────────────────────────────────
if (typeof marked !== "undefined") {
  marked.setOptions({ breaks: true, gfm: true });
}

function renderMarkdown(text) {
  if (typeof marked !== "undefined") {
    return marked.parse(text);
  }
  // Fallback: escape HTML and respect newlines
  return text
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/\n/g, "<br>");
}

// ── Render history markdown on page load ──────────────────────
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".markdown-body[data-raw]").forEach((el) => {
    el.innerHTML = renderMarkdown(el.dataset.raw);
  });
  scrollToBottom();
  initChat();
  initAutoResize();
});

// ── Scroll helper ──────────────────────────────────────────────
function scrollToBottom() {
  const msgs = document.getElementById("chatMessages");
  if (msgs) msgs.scrollTop = msgs.scrollHeight;
}

// ── Auto-resize textarea ───────────────────────────────────────
function initAutoResize() {
  const ta = document.getElementById("messageInput");
  if (!ta) return;
  ta.addEventListener("input", () => {
    ta.style.height = "auto";
    ta.style.height = Math.min(ta.scrollHeight, 150) + "px";
  });
}

// ═══════════════════════════════════════════════════════════════
// Chat
// ═══════════════════════════════════════════════════════════════

let pendingImagePath = null;   // server-side path after upload
let pendingPreviewUrl = null;  // data-url for display
let isLoading = false;

function initChat() {
  const form = document.getElementById("chatForm");
  const input = document.getElementById("messageInput");
  const fileInput = document.getElementById("foodImageInput");
  const removeBtn = document.getElementById("removeImageBtn");
  const clearBtn = document.getElementById("clearHistoryBtn");

  if (!form) return; // not on chat page

  // Submit on Enter (Shift+Enter for newline)
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      form.requestSubmit();
    }
  });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    sendMessage();
  });

  fileInput && fileInput.addEventListener("change", handleFileSelected);
  removeBtn && removeBtn.addEventListener("click", clearImage);
  clearBtn && clearBtn.addEventListener("click", clearChatHistory);
}

async function sendMessage() {
  if (isLoading) return;

  const input = document.getElementById("messageInput");
  const message = (input.value || "").trim();

  if (!message && !pendingImagePath) return;

  isLoading = true;
  setInputDisabled(true);

  // Append user bubble immediately
  appendUserMessage(message, pendingPreviewUrl);
  const userMessage = message;
  const imagePath = pendingImagePath;

  // Clear input
  input.value = "";
  input.style.height = "auto";
  clearImage();

  // Show typing indicator
  showTyping();

  try {
    const resp = await fetch(window.FITCOACH.apiChatUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: userMessage, image_path: imagePath }),
    });

    const data = await resp.json();

    hideTyping();

    if (!resp.ok) {
      appendAiError(data.error || "Something went wrong. Please try again.");
    } else {
      appendAiMessage(data.response, data.videos || []);
    }
  } catch (err) {
    hideTyping();
    appendAiError("Network error. Please check your connection.");
  } finally {
    isLoading = false;
    setInputDisabled(false);
    document.getElementById("messageInput").focus();
  }
}

// ── DOM builders ──────────────────────────────────────────────
function createTime() {
  const now = new Date();
  return now.getHours().toString().padStart(2, "0") + ":" + now.getMinutes().toString().padStart(2, "0");
}

function appendUserMessage(text, previewUrl) {
  const wrap = document.createElement("div");
  wrap.className = "user-message-wrap";
  wrap.innerHTML = `
    <div class="message-bubble user-bubble">
      ${previewUrl ? `<img src="${previewUrl}" class="chat-food-img mb-2" alt="Uploaded food" />` : ""}
      <div class="message-content">${escapeHtml(text)}</div>
    </div>
    <div class="user-avatar-sm"><i class="fa-solid fa-user"></i></div>
  `;
  document.getElementById("chatMessages").appendChild(wrap);
  scrollToBottom();
}

function appendAiMessage(text, videos) {
  const wrap = document.createElement("div");
  wrap.className = "ai-message-wrap";

  let videosHtml = "";
  if (videos && videos.length > 0) {
    const cards = videos.map((v) => `
      <a href="${escapeAttr(v.url)}" target="_blank" rel="noopener noreferrer" class="video-card">
        <div class="video-thumb-wrap">
          <img src="${escapeAttr(v.thumbnail)}" alt="${escapeAttr(v.title)}" class="video-thumb" loading="lazy"
               onerror="this.src='https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg'" />
          <div class="play-overlay"><i class="fa-solid fa-play"></i></div>
          <span class="video-duration">${escapeHtml(v.duration || "")}</span>
        </div>
        <div class="video-info">
          <div class="video-title">${escapeHtml(v.title || "")}</div>
          <div class="video-channel"><i class="fa-solid fa-circle-play me-1"></i>${escapeHtml(v.channel || "")}</div>
        </div>
      </a>
    `).join("");

    videosHtml = `
      <div class="videos-section mt-3">
        <div class="videos-label"><i class="fa-brands fa-youtube text-red me-1"></i>Recommended Videos</div>
        <div class="video-cards-row">${cards}</div>
      </div>
    `;
  }

  wrap.innerHTML = `
    <div class="ai-avatar"><i class="fa-solid fa-robot"></i></div>
    <div class="message-bubble ai-bubble">
      <div class="message-content markdown-body">${renderMarkdown(text)}</div>
      ${videosHtml}
      <div class="message-time">${createTime()}</div>
    </div>
  `;
  document.getElementById("chatMessages").appendChild(wrap);
  scrollToBottom();
}

function appendAiError(errorText) {
  const wrap = document.createElement("div");
  wrap.className = "ai-message-wrap";
  wrap.innerHTML = `
    <div class="ai-avatar"><i class="fa-solid fa-robot"></i></div>
    <div class="message-bubble ai-bubble">
      <div class="message-content text-danger">
        <i class="fa-solid fa-circle-exclamation me-2"></i>${escapeHtml(errorText)}
      </div>
    </div>
  `;
  document.getElementById("chatMessages").appendChild(wrap);
  scrollToBottom();
}

// ── Typing indicator ─────────────────────────────────────────
function showTyping() {
  const el = document.getElementById("typingIndicator");
  if (el) { el.classList.remove("d-none"); scrollToBottom(); }
}
function hideTyping() {
  const el = document.getElementById("typingIndicator");
  if (el) el.classList.add("d-none");
}

// ── Input state ───────────────────────────────────────────────
function setInputDisabled(disabled) {
  const el = document.getElementById("messageInput");
  const btn = document.getElementById("sendBtn");
  if (el) el.disabled = disabled;
  if (btn) btn.disabled = disabled;
}

// ── Suggestion buttons ────────────────────────────────────────
function insertSuggestion(btn) {
  const input = document.getElementById("messageInput");
  if (!input) return;
  input.value = btn.dataset.text;
  input.focus();
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 150) + "px";
}

// ── Food image upload ─────────────────────────────────────────
async function handleFileSelected(e) {
  const file = e.target.files[0];
  if (!file) return;

  // Show preview immediately
  const reader = new FileReader();
  reader.onload = (ev) => {
    pendingPreviewUrl = ev.target.result;
    showImagePreview(file.name, ev.target.result);
  };
  reader.readAsDataURL(file);

  // Upload to server
  const formData = new FormData();
  formData.append("image", file);

  try {
    const resp = await fetch(window.FITCOACH.apiUploadUrl, {
      method: "POST",
      body: formData,
    });
    const data = await resp.json();
    if (resp.ok) {
      pendingImagePath = data.image_path;
    } else {
      alert(data.error || "Upload failed.");
      clearImage();
    }
  } catch {
    alert("Upload failed. Please try again.");
    clearImage();
  }

  // Reset file input so same file can be reselected
  e.target.value = "";
}

function showImagePreview(fileName, dataUrl) {
  const bar = document.getElementById("imagePreviewBar");
  const thumb = document.getElementById("previewThumb");
  const nameEl = document.getElementById("previewFileName");
  if (!bar) return;
  thumb.src = dataUrl;
  nameEl.textContent = fileName;
  bar.classList.remove("d-none");
}

function clearImage() {
  pendingImagePath = null;
  pendingPreviewUrl = null;
  const bar = document.getElementById("imagePreviewBar");
  if (bar) bar.classList.add("d-none");
  const fi = document.getElementById("foodImageInput");
  if (fi) fi.value = "";
}

// ── Clear history ─────────────────────────────────────────────
async function clearChatHistory() {
  if (!confirm("Clear all chat history? This cannot be undone.")) return;
  try {
    const resp = await fetch(window.FITCOACH.clearHistoryUrl, { method: "POST" });
    if (resp.ok) {
      const msgs = document.getElementById("chatMessages");
      // Remove all messages except welcome
      while (msgs.children.length > 0) {
        msgs.removeChild(msgs.lastChild);
      }
      // Re-add welcome
      msgs.innerHTML = `
        <div class="ai-message-wrap" id="welcomeMsg">
          <div class="ai-avatar"><i class="fa-solid fa-robot"></i></div>
          <div class="message-bubble ai-bubble">
            <div class="message-content">
              <p>Chat cleared! Ask me anything about fitness or nutrition. 💪</p>
            </div>
          </div>
        </div>
      `;
    }
  } catch {
    alert("Failed to clear history.");
  }
}

// ── Security helpers ──────────────────────────────────────────
function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#039;");
}

function escapeAttr(str) {
  return String(str).replace(/"/g, "&quot;");
}

// ── Flash message auto-dismiss ────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
  const alerts = document.querySelectorAll(".alert-dismissible");
  alerts.forEach((a) => {
    setTimeout(() => {
      const bsAlert = bootstrap.Alert.getOrCreateInstance(a);
      if (bsAlert) bsAlert.close();
    }, 5000);
  });
});
