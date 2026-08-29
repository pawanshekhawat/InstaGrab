// -----------------------------------------------------------------------------
// State & Global Variables
// -----------------------------------------------------------------------------
let currentMediaData = null;
let currentSlideIndex = 0;
let lastProcessedUrl = "";
let isProcessing = false;

// DOM Elements
const instaUrlInput = document.getElementById("instaUrlInput");
const clearInputBtn = document.getElementById("clearInputBtn");
const pasteBtn = document.getElementById("pasteBtn");
const downloadBtn = document.getElementById("downloadBtn");
const downloadSpinner = document.getElementById("downloadSpinner");

const loadingState = document.getElementById("loadingState");
const loadingHeading = document.getElementById("loadingHeading");
const loadingSubtext = document.getElementById("loadingSubtext");
const errorBanner = document.getElementById("errorBanner");
const errorText = document.getElementById("errorText");
const errorCloseBtn = document.getElementById("errorCloseBtn");

const resultSection = document.getElementById("resultSection");
const autoDownloadNotice = document.getElementById("autoDownloadNotice");
const authorAvatar = document.getElementById("authorAvatar");
const authorUsername = document.getElementById("authorUsername");
const postTypeTag = document.getElementById("postTypeTag");
const mediaCountBadge = document.getElementById("mediaCountBadge");

const videoContainer = document.getElementById("videoContainer");
const previewVideo = document.getElementById("previewVideo");
const carouselContainer = document.getElementById("carouselContainer");
const carouselSlide = document.getElementById("carouselSlide");
const carouselCounter = document.getElementById("carouselCounter");
const carouselPrevBtn = document.getElementById("carouselPrevBtn");
const carouselNextBtn = document.getElementById("carouselNextBtn");
const carouselThumbnails = document.getElementById("carouselThumbnails");
const singleImageContainer = document.getElementById("singleImageContainer");
const previewImage = document.getElementById("previewImage");

const primaryDownloadBtn = document.getElementById("primaryDownloadBtn");
const primaryDownloadText = document.getElementById("primaryDownloadText");
const secondaryActionsRow = document.getElementById("secondaryActionsRow");
const downloadCurrentSlideBtn = document.getElementById("downloadCurrentSlideBtn");
const downloadAllSlidesBtn = document.getElementById("downloadAllSlidesBtn");

const copyCaptionBtn = document.getElementById("copyCaptionBtn");
const copyCaptionText = document.getElementById("copyCaptionText");
const captionTextContent = document.getElementById("captionTextContent");
const charCount = document.getElementById("charCount");
const wordCount = document.getElementById("wordCount");
const hashtagsWrap = document.getElementById("hashtagsWrap");
const hashtagsChips = document.getElementById("hashtagsChips");
const copyHashtagsBtn = document.getElementById("copyHashtagsBtn");
const toastContainer = document.getElementById("toastContainer");

// -----------------------------------------------------------------------------
// Toast Notification Utility
// -----------------------------------------------------------------------------
function showToast(message, type = "info") {
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.innerHTML = `
    <span>${type === "success" ? "✓" : "⚡"}</span>
    <span>${message}</span>
  `;
  toastContainer.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = "0";
    toast.style.transform = "translateY(10px) scale(0.95)";
    setTimeout(() => toast.remove(), 250);
  }, 3200);
}

// -----------------------------------------------------------------------------
// URL Validation
// -----------------------------------------------------------------------------
function isValidInstagramUrl(url) {
  if (!url || typeof url !== "string") return false;
  const pattern = /(?:https?:\/\/)?(?:www\.)?instagram\.com\/(?:reel|p|tv)\/([A-Za-z0-9_-]+)/i;
  return pattern.test(url.trim());
}

// -----------------------------------------------------------------------------
// Universal Cross-Platform Copy Helper (Supports HTTPS, HTTP, iOS, Android, WebViews)
// -----------------------------------------------------------------------------
async function copyTextToClipboard(text) {
  if (!text) return false;

  // 1. Try modern navigator.clipboard if available (HTTPS or localhost)
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (err) {
      console.warn("navigator.clipboard.writeText failed, using fallback:", err);
    }
  }

  // 2. Reliable Fallback using execCommand (works on HTTP, Local Wi-Fi IP, iOS Safari, WebViews)
  try {
    const textArea = document.createElement("textarea");
    textArea.value = text;
    textArea.style.position = "fixed";
    textArea.style.top = "0";
    textArea.style.left = "0";
    textArea.style.width = "2em";
    textArea.style.height = "2em";
    textArea.style.padding = "0";
    textArea.style.border = "none";
    textArea.style.outline = "none";
    textArea.style.boxShadow = "none";
    textArea.style.background = "transparent";
    textArea.setAttribute("readonly", "");

    document.body.appendChild(textArea);
    textArea.focus();
    textArea.select();
    textArea.setSelectionRange(0, 999999); // Essential for iOS Safari

    const successful = document.execCommand("copy");
    document.body.removeChild(textArea);
    return successful;
  } catch (err) {
    console.error("execCommand fallback failed:", err);
    return false;
  }
}

// -----------------------------------------------------------------------------
// Input Handling
// -----------------------------------------------------------------------------
instaUrlInput.addEventListener("input", () => {
  clearInputBtn.style.display = instaUrlInput.value.length > 0 ? "flex" : "none";
});

clearInputBtn.addEventListener("click", () => {
  instaUrlInput.value = "";
  clearInputBtn.style.display = "none";
  instaUrlInput.focus();
});

errorCloseBtn.addEventListener("click", () => {
  errorBanner.style.display = "none";
});

pasteBtn.addEventListener("click", async () => {
  try {
    const text = await navigator.clipboard.readText();
    if (text) {
      instaUrlInput.value = text.trim();
      clearInputBtn.style.display = "flex";
      if (isValidInstagramUrl(text)) {
        handleDownload(text.trim());
      } else {
        showToast("Pasted text is not an Instagram post/reel link", "info");
      }
    }
  } catch (err) {
    showToast("Please grant clipboard permission to paste", "info");
    instaUrlInput.focus();
  }
});

downloadBtn.addEventListener("click", () => {
  const url = instaUrlInput.value.trim();
  if (isValidInstagramUrl(url)) {
    handleDownload(url);
  } else {
    showError("Please enter a valid Instagram Reel, Post, or Carousel link.");
  }
});

// -----------------------------------------------------------------------------
// Download Flow & API Handler
// -----------------------------------------------------------------------------
async function handleDownload(url) {
  if (isProcessing) return;
  isProcessing = true;
  lastProcessedUrl = url;

  // UI loading state
  errorBanner.style.display = "none";
  resultSection.style.display = "none";
  loadingState.style.display = "flex";
  downloadBtn.disabled = true;
  downloadSpinner.style.display = "inline-block";
  document.querySelector(".btn-icon").style.display = "none";

  loadingHeading.textContent = "Fetching Instagram Media...";
  loadingSubtext.textContent = "Connecting to Instagram, extracting high-res streams and exact post caption...";

  try {
    const response = await fetch("/api/extract", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: url })
    });

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      throw new Error(errorData.detail || "Unable to extract Instagram post.");
    }

    const data = await response.json();
    currentMediaData = data;

    // Render result (media preview, caption, and download buttons)
    renderResult(data);

    showToast("Media ready! Tap 'Save to Phone' to download.", "success");
  } catch (err) {
    console.error("Extraction error:", err);
    showError(err.message || "Failed to download media. Please verify the Instagram link is public.");
  } finally {
    isProcessing = false;
    loadingState.style.display = "none";
    downloadBtn.disabled = false;
    downloadSpinner.style.display = "none";
    document.querySelector(".btn-icon").style.display = "inline-block";
  }
}

function showError(msg) {
  errorText.textContent = msg;
  errorBanner.style.display = "flex";
  errorBanner.scrollIntoView({ behavior: "smooth", block: "center" });
}

// -----------------------------------------------------------------------------
// Result Renderer
// -----------------------------------------------------------------------------
function renderResult(data) {
  // Author Header
  authorUsername.textContent = `@${data.author}`;
  authorAvatar.textContent = data.author ? data.author.substring(0, 2).toUpperCase() : "IG";
  postTypeTag.textContent = data.post_type ? data.post_type.toUpperCase() : "POST";
  mediaCountBadge.textContent = `${data.media_count} ${data.media_count === 1 ? "item" : "items"}`;

  // Render Caption
  renderCaption(data.caption, data.hashtags);

  // Render Media Preview
  currentSlideIndex = 0;
  if (data.media_count > 1) {
    // Carousel
    videoContainer.style.display = "none";
    singleImageContainer.style.display = "none";
    carouselContainer.style.display = "flex";
    secondaryActionsRow.style.display = "grid";
    renderCarousel(data.media);
  } else if (data.media && data.media.length === 1) {
    // Single item
    carouselContainer.style.display = "none";
    secondaryActionsRow.style.display = "none";
    carouselThumbnails.style.display = "none";

    const item = data.media[0];
    if (item.type === "video") {
      singleImageContainer.style.display = "none";
      videoContainer.style.display = "flex";
      previewVideo.src = item.url;
      previewVideo.load();
    } else {
      videoContainer.style.display = "none";
      singleImageContainer.style.display = "flex";
      previewImage.src = item.url;
    }
  }

  // Primary Download Button
  if (data.auto_download_url) {
    primaryDownloadBtn.href = data.auto_download_url;
    primaryDownloadBtn.setAttribute("download", data.media[0]?.filename || "instagram_media.mp4");
    primaryDownloadText.textContent = `Save to Phone (${data.media[0]?.resolution || "HD"})`;
  }

  // Show result section with smooth scroll
  resultSection.style.display = "flex";
  resultSection.scrollIntoView({ behavior: "smooth", block: "start" });
}

// -----------------------------------------------------------------------------
// Carousel Handler
// -----------------------------------------------------------------------------
function renderCarousel(mediaList) {
  carouselThumbnails.innerHTML = "";
  carouselThumbnails.style.display = "flex";

  mediaList.forEach((item, idx) => {
    const thumb = document.createElement("div");
    thumb.className = `thumb-item ${idx === 0 ? "active" : ""}`;
    thumb.innerHTML = `<img src="${item.thumbnail || item.url}" alt="Slide ${idx + 1}" />`;
    thumb.addEventListener("click", () => switchSlide(idx));
    carouselThumbnails.appendChild(thumb);
  });

  updateSlideView();
}

function switchSlide(index) {
  if (!currentMediaData || !currentMediaData.media) return;
  const list = currentMediaData.media;
  if (index < 0) index = list.length - 1;
  if (index >= list.length) index = 0;
  currentSlideIndex = index;
  updateSlideView();
}

function updateSlideView() {
  if (!currentMediaData || !currentMediaData.media) return;
  const list = currentMediaData.media;
  const item = list[currentSlideIndex];

  // Update counter
  carouselCounter.textContent = `${currentSlideIndex + 1} / ${list.length}`;

  // Update slide view
  if (item.type === "video") {
    carouselSlide.innerHTML = `
      <video playsinline controls loop src="${item.url}" style="width:100%;height:100%;object-fit:contain;">
      </video>
    `;
  } else {
    carouselSlide.innerHTML = `
      <img src="${item.url}" alt="Slide ${currentSlideIndex + 1}" style="width:100%;height:100%;object-fit:contain;" />
    `;
  }

  // Update active thumbnail
  const thumbs = carouselThumbnails.querySelectorAll(".thumb-item");
  thumbs.forEach((t, i) => {
    t.classList.toggle("active", i === currentSlideIndex);
  });

  // Update Primary & Secondary button download links for current slide
  const downloadUrl = `/api/download?url=${encodeURIComponent(item.url)}&filename=${encodeURIComponent(item.filename)}`;
  primaryDownloadBtn.href = downloadUrl;
  primaryDownloadBtn.setAttribute("download", item.filename);
  primaryDownloadText.textContent = `Save Slide #${currentSlideIndex + 1} to Phone`;
}

carouselPrevBtn.addEventListener("click", () => switchSlide(currentSlideIndex - 1));
carouselNextBtn.addEventListener("click", () => switchSlide(currentSlideIndex + 1));

downloadCurrentSlideBtn.addEventListener("click", () => {
  if (!currentMediaData || !currentMediaData.media) return;
  const item = currentMediaData.media[currentSlideIndex];
  const downloadUrl = `/api/download?url=${encodeURIComponent(item.url)}&filename=${encodeURIComponent(item.filename)}`;
  triggerDirectDownload(downloadUrl, item.filename);
});

downloadAllSlidesBtn.addEventListener("click", () => {
  if (!currentMediaData || !currentMediaData.media) return;
  showToast(`Starting download of all ${currentMediaData.media.length} slides...`, "info");
  currentMediaData.media.forEach((item, idx) => {
    setTimeout(() => {
      const downloadUrl = `/api/download?url=${encodeURIComponent(item.url)}&filename=${encodeURIComponent(item.filename)}`;
      triggerDirectDownload(downloadUrl, item.filename);
    }, idx * 600);
  });
});

primaryDownloadBtn.addEventListener("click", () => {
  showToast("Downloading media to your device...", "success");
});

function triggerDirectDownload(url, filename) {
  const link = document.createElement("a");
  link.href = url;
  link.setAttribute("download", filename);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  showToast("Download started! Saving to your device...", "success");
}

// -----------------------------------------------------------------------------
// Caption Renderer & 1-Click Copy
// -----------------------------------------------------------------------------
function renderCaption(rawCaption, hashtags = []) {
  // Format text with clickable/styled tags and mentions
  const formattedHtml = escapeHtml(rawCaption)
    .replace(/(#\w+)/g, '<span class="hashtag-link">$1</span>')
    .replace(/(@[a-zA-Z0-9_.]+)/g, '<span class="mention-link">$1</span>');

  captionTextContent.innerHTML = formattedHtml;

  // Update character and word count
  charCount.textContent = `${rawCaption.length} characters`;
  const words = rawCaption.trim().split(/\s+/).filter(Boolean);
  wordCount.textContent = `${words.length} words`;

  // Render Hashtags Chips
  if (hashtags && hashtags.length > 0) {
    hashtagsWrap.style.display = "flex";
    hashtagsChips.innerHTML = "";
    hashtags.forEach((tag) => {
      const chip = document.createElement("span");
      chip.className = "hashtag-chip";
      chip.textContent = tag;
      chip.title = `Click to copy ${tag}`;
      chip.addEventListener("click", () => {
        navigator.clipboard.writeText(tag);
        showToast(`Copied ${tag}!`, "success");
      });
      hashtagsChips.appendChild(chip);
    });
  } else {
    hashtagsWrap.style.display = "none";
  }
}

// HERO Caption Copy Button
copyCaptionBtn.addEventListener("click", async () => {
  if (!currentMediaData || !currentMediaData.caption) {
    showToast("No caption available to copy", "info");
    return;
  }

  const copied = await copyTextToClipboard(currentMediaData.caption);
  if (copied) {
    // Visual feedback
    copyCaptionBtn.classList.add("copied");
    copyCaptionText.textContent = "Copied to Clipboard! ✓";
    document.querySelector(".copy-icon").style.display = "none";
    document.querySelector(".check-icon").style.display = "inline-block";

    showToast("Caption copied to clipboard!", "success");

    setTimeout(() => {
      copyCaptionBtn.classList.remove("copied");
      copyCaptionText.textContent = "Copy Caption";
      document.querySelector(".copy-icon").style.display = "inline-block";
      document.querySelector(".check-icon").style.display = "none";
    }, 2400);
  } else {
    showToast("Unable to copy automatically. Please select text manually.", "info");
  }
});

copyHashtagsBtn.addEventListener("click", async () => {
  if (!currentMediaData || !currentMediaData.hashtags || currentMediaData.hashtags.length === 0) return;
  const allTags = currentMediaData.hashtags.join(" ");
  const copied = await copyTextToClipboard(allTags);
  if (copied) {
    showToast("All hashtags copied to clipboard!", "success");
  } else {
    showToast("Failed to copy hashtags", "info");
  }
});

function escapeHtml(str) {
  if (!str) return "";
  return str
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}
