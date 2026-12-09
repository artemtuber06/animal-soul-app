import "./style.css";

const RECORD_KEY = "crocogame_predator_record_v3";
const SOUND_KEY = "crocogame_sound_enabled_v1";
const WINS_KEY = "crocogame_wins_v1";
const LOSSES_KEY = "crocogame_losses_v1";
const NICK_PREFIX = "crocogame_nick_v1_";
const LB_LOCAL_KEY = "crocogame_local_leaderboard_v1";
const ZIRKA_URL = "https://praiz.com.ua/u/crypto_soul";

const API_BASE_URL = (import.meta.env.VITE_API_URL || "").trim().replace(/\/+$/, "");

const tg = window.Telegram?.WebApp;
if (tg) {
  tg.ready();
  tg.expand();
  // щоб свайп пальцем не тягнув і не закривав застосунок на iPhone
  if (tg.isVersionAtLeast?.("7.7")) tg.disableVerticalSwipes();
  // на телефоні відкриваємо на весь екран, без верхньої смуги Telegram
  if (tg.isVersionAtLeast?.("8.0") && ["ios", "android"].includes(tg.platform)) {
    tg.requestFullscreen();
  }
}

const tgUser = tg?.initDataUnsafe?.user || null;
const tgId = tgUser?.id ? String(tgUser.id) : "guest_local";
const tgUsername = tgUser?.username ? String(tgUser.username) : "";

const crocoArena = document.getElementById("crocoArena");
const predatorHead = document.getElementById("predatorHead");
const topRow = document.getElementById("topRow");
const bottomRow = document.getElementById("bottomRow");
const scoreVal = document.getElementById("scoreVal");
const leftVal = document.getElementById("leftVal");
const winsVal = document.getElementById("winsVal");
const lossesVal = document.getElementById("lossesVal");
const recordBadge = document.getElementById("recordBadge");
const statusText = document.getElementById("statusText");
const newRoundBtn = document.getElementById("newRoundBtn");
const soundToggleBtn = document.getElementById("soundToggleBtn");
const modeBtns = document.querySelectorAll(".mode-btn");
const navItems = document.querySelectorAll(".nav-item");
const panelCroco = document.getElementById("panelCroco");
const panelRating = document.getElementById("panelRating");
const panelZirka = document.getElementById("panelZirka");
const copyZirkaBtn = document.getElementById("copyZirkaBtn");

const playerTgIdText = document.getElementById("playerTgIdText");
const playerNickText = document.getElementById("playerNickText");
const nickInput = document.getElementById("nickInput");
const saveNickBtn = document.getElementById("saveNickBtn");
const nickStatusNote = document.getElementById("nickStatusNote");
const leaderboardList = document.getElementById("leaderboardList");
const refreshRatingBtn = document.getElementById("refreshRatingBtn");
const periodBtns = document.querySelectorAll(".period-btn");
const supportMessageInput = document.getElementById("supportMessageInput");
const sendSupportBtn = document.getElementById("sendSupportBtn");
const supportFeedback = document.getElementById("supportFeedback");

const nickModal = document.getElementById("nickModal");
const goEnterNickBtn = document.getElementById("goEnterNickBtn");
const closeNickModalBtn = document.getElementById("closeNickModalBtn");

let totalTeeth = 10;
let trapIndex = 0;
let score = 0;
let clicked = new Set();
let gameOver = false;
let attemptRecorded = false;
let record = Number(localStorage.getItem(RECORD_KEY) || 0);
let wins = Number(localStorage.getItem(WINS_KEY) || 0);
let losses = Number(localStorage.getItem(LOSSES_KEY) || 0);
let soundEnabled = localStorage.getItem(SOUND_KEY) !== "0";
let ratingPeriod = "all";
let audioCtx = null;

function getNickStorageKey() {
  return `${NICK_PREFIX}${tgId}`;
}

function getSavedNick() {
  const saved = localStorage.getItem(getNickStorageKey());
  if (saved && saved.trim()) return saved.trim();
  return "";
}

let playerNick = getSavedNick();

function openNickModalIfMissing() {
  if (!playerNick && nickModal) {
    nickModal.classList.add("open");
    nickModal.setAttribute("aria-hidden", "false");
  }
}

function closeNickModal() {
  if (nickModal) {
    nickModal.classList.remove("open");
    nickModal.setAttribute("aria-hidden", "true");
  }
}

function syncAttemptStats() {
  if (winsVal) winsVal.textContent = String(wins);
  if (lossesVal) lossesVal.textContent = String(losses);
}

function recordAttempt(outcome) {
  if (attemptRecorded) return;
  attemptRecorded = true;

  if (outcome === "win") {
    wins += 1;
    localStorage.setItem(WINS_KEY, String(wins));
  } else if (outcome === "loss") {
    losses += 1;
    localStorage.setItem(LOSSES_KEY, String(losses));
  }
  syncAttemptStats();
  pushPlayerStats();
}

function getAudioContext() {
  if (!soundEnabled) return null;
  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextClass) return null;
  if (!audioCtx) {
    audioCtx = new AudioContextClass();
  }
  if (audioCtx.state === "suspended") {
    audioCtx.resume().catch(() => {});
  }
  return audioCtx;
}

function playSound(kind) {
  const ctx = getAudioContext();
  if (!ctx) return;

  const now = ctx.currentTime;

  if (kind === "safe") {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "triangle";
    osc.frequency.setValueAtTime(520, now);
    osc.frequency.exponentialRampToValueAtTime(780, now + 0.09);
    gain.gain.setValueAtTime(0.09, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.1);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.11);
  } else if (kind === "bite") {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sawtooth";
    osc.frequency.setValueAtTime(230, now);
    osc.frequency.exponentialRampToValueAtTime(56, now + 0.25);
    gain.gain.setValueAtTime(0.16, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.27);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.28);
  } else if (kind === "win") {
    const notes = [523.25, 659.25, 783.99, 1046.5];
    notes.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      const start = now + idx * 0.07;
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq, start);
      gain.gain.setValueAtTime(0.09, start);
      gain.gain.exponentialRampToValueAtTime(0.001, start + 0.16);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(start);
      osc.stop(start + 0.17);
    });
  }
}

function syncSoundButton() {
  if (!soundToggleBtn) return;
  soundToggleBtn.classList.toggle("active", soundEnabled);
  soundToggleBtn.textContent = soundEnabled ? "🔊 Звук" : "🔇 Тиша";
}

function syncRecord(val) {
  if (val > record) {
    record = val;
    localStorage.setItem(RECORD_KEY, String(record));
  }
  recordBadge.textContent = `Рекорд: ${record}`;
}

function buildFang(index) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "fang";
  btn.textContent = String(index + 1);

  if (clicked.has(index)) {
    btn.disabled = true;
    if (index === trapIndex) {
      btn.classList.add("trap");
      btn.textContent = "💥";
    } else {
      btn.classList.add("safe");
      btn.textContent = "✓";
    }
  } else if (gameOver) {
    btn.disabled = true;
    if (index === trapIndex) {
      btn.classList.add("trap");
      btn.textContent = "💥";
    }
  }

  btn.addEventListener("click", () => onFangClick(index));
  return btn;
}

function renderFangs() {
  const half = Math.ceil(totalTeeth / 2);
  const bottomCount = totalTeeth - half;
  predatorHead.classList.toggle("dense-teeth", totalTeeth >= 20);
  topRow.style.gridTemplateColumns = `repeat(${half}, 1fr)`;
  bottomRow.style.gridTemplateColumns = `repeat(${bottomCount}, 1fr)`;

  topRow.innerHTML = "";
  bottomRow.innerHTML = "";

  for (let i = 0; i < half; i++) topRow.appendChild(buildFang(i));
  for (let i = half; i < totalTeeth; i++) bottomRow.appendChild(buildFang(i));
}

function onFangClick(index) {
  if (gameOver || clicked.has(index)) return;
  clicked.add(index);

  if (index === trapIndex) {
    gameOver = true;
    recordAttempt("loss");
    predatorHead.classList.add("jaw-shut");
    crocoArena.classList.remove("bite-shake");
    void crocoArena.offsetWidth;
    crocoArena.classList.add("bite-shake");
    playSound("bite");
    statusText.textContent = `ХРУСЬ! Крокодил клацнув на зубі #${index + 1}. Рахунок: ${score}.`;
    renderFangs();
    return;
  }

  score += 1;
  syncRecord(score);
  const left = Math.max(0, totalTeeth - 1 - clicked.size);
  scoreVal.textContent = String(score);
  leftVal.textContent = String(left);

  if (left === 0) {
    gameOver = true;
    recordAttempt("win");
    playSound("win");
    statusText.textContent = `Перемога! Усі ${totalTeeth - 1} безпечних зубів натиснуто!`;
  } else {
    playSound("safe");
    statusText.textContent = `Зуб #${index + 1} безпечний! Лишилось: ${left}.`;
  }

  renderFangs();
}

function resetRound() {
  trapIndex = Math.floor(Math.random() * totalTeeth);
  score = 0;
  clicked = new Set();
  gameOver = false;
  attemptRecorded = false;

  predatorHead.classList.remove("jaw-shut");
  crocoArena.classList.remove("bite-shake");

  scoreVal.textContent = "0";
  leftVal.textContent = String(totalTeeth - 1);
  statusText.textContent = "Натисни будь-який зуб у пащі!";
  syncRecord(0);
  syncAttemptStats();
  renderFangs();
}

function syncProfileUi() {
  if (playerTgIdText) {
    playerTgIdText.textContent = tgId === "guest_local" ? "Гість (локально)" : tgId;
  }

  if (playerNick) {
    if (playerNickText) playerNickText.textContent = playerNick;
    if (nickInput) {
      nickInput.value = playerNick;
      nickInput.disabled = true;
    }
    if (saveNickBtn) saveNickBtn.disabled = true;
    if (nickStatusNote) {
      nickStatusNote.textContent =
        "Нік закріплено за цим акаунтом. Щоб змінити нік — напиши у зворотний зв'язок адміну.";
    }
  } else {
    if (playerNickText) playerNickText.textContent = "Не задано";
    if (nickInput) {
      nickInput.value = "";
      nickInput.disabled = false;
    }
    if (saveNickBtn) saveNickBtn.disabled = false;
    if (nickStatusNote) {
      nickStatusNote.textContent =
        "У тебе немає ніка в профілі — введи його вручну (можна як у Зірці). Після збереження змінити зможе лише адмін.";
    }
  }
}

function loadLocalLeaderboard() {
  try {
    const raw = localStorage.getItem(LB_LOCAL_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function saveLocalPlayerEntry() {
  if (!playerNick) return;
  const list = loadLocalLeaderboard();
  const existingIdx = list.findIndex((item) => String(item.tg_id) === tgId);
  const entry = {
    tg_id: tgId,
    nickname: playerNick,
    username: tgUsername,
    record,
    wins,
    losses,
  };

  if (existingIdx >= 0) {
    list[existingIdx] = entry;
  } else {
    list.push(entry);
  }
  localStorage.setItem(LB_LOCAL_KEY, JSON.stringify(list));
}

function renderLeaderboard(items, isGlobal = false) {
  if (!leaderboardList) return;
  const sorted = [...items].sort((a, b) => {
    if ((b.record || 0) !== (a.record || 0)) return (b.record || 0) - (a.record || 0);
    return (b.wins || 0) - (a.wins || 0);
  });

  if (!sorted.length) {
    leaderboardList.innerHTML =
      '<div class="leaderboard-empty">Поки немає гравців у рейтингу. Задай нік та зіграй раунд!</div>';
    return;
  }

  const badgeHtml = isGlobal
    ? ""
    : '<div class="leaderboard-empty">Локальний режим (вкажіть VITE_API_URL для спільного рейтингу всіх гравців)</div>';

  leaderboardList.innerHTML =
    sorted
      .map((p, idx) => {
        const isMe = String(p.tg_id) === tgId;
        const safeNick = String(p.nickname || "Гравець").replace(/</g, "&lt;");
        return `
          <div class="leaderboard-row ${isMe ? "is-me" : ""}">
            <div class="leaderboard-left">
              <span class="leaderboard-rank">#${idx + 1}</span>
              <span class="leaderboard-nick">${safeNick}</span>
            </div>
            <span class="leaderboard-stats">Рекорд: <b>${p.record || 0}</b> • В/П: ${p.wins || 0}/${p.losses || 0}</span>
          </div>
        `;
      })
      .join("") + badgeHtml;
}

async function pushPlayerStats() {
  saveLocalPlayerEntry();
  if (!API_BASE_URL || !playerNick) return;

  try {
    await fetch(`${API_BASE_URL}/api/player/stats`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tg_id: tgId,
        nickname: playerNick,
        username: tgUsername,
        record,
        wins,
        losses,
      }),
    });
  } catch {
    // Локальна копія вже збережена
  }
}

async function refreshLeaderboard() {
  if (!API_BASE_URL) {
    renderLeaderboard(loadLocalLeaderboard(), false);
    return;
  }

  try {
    const params = new URLSearchParams();
    if (tgId !== "guest_local") params.set("tg_id", tgId);
    params.set("period", ratingPeriod);

    const res = await fetch(`${API_BASE_URL}/api/leaderboard?${params.toString()}`);
    if (!res.ok) throw new Error("Network response was not ok");
    const data = await res.json();
    if (Array.isArray(data.players)) {
      if (data.me?.nickname) {
        playerNick = String(data.me.nickname).trim();
        localStorage.setItem(getNickStorageKey(), playerNick);
        syncProfileUi();
      }
      renderLeaderboard(data.players, true);
      return;
    }
  } catch {
    // Fallback на локальний список
  }
  renderLeaderboard(loadLocalLeaderboard(), false);
}

periodBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    periodBtns.forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    ratingPeriod = btn.dataset.period || "all";
    refreshLeaderboard();
  });
});

saveNickBtn?.addEventListener("click", async () => {
  if (playerNick) return;
  const rawNick = (nickInput?.value || "").trim().replace(/^@+/, "");
  if (rawNick.length < 2) {
    if (nickStatusNote) {
      nickStatusNote.textContent = "Нік має містити мінімум 2 символи.";
    }
    return;
  }

  playerNick = rawNick;
  localStorage.setItem(getNickStorageKey(), playerNick);
  closeNickModal();
  syncProfileUi();
  await pushPlayerStats();
  await refreshLeaderboard();
});

sendSupportBtn?.addEventListener("click", async () => {
  const text = (supportMessageInput?.value || "").trim();
  if (!text) {
    if (supportFeedback) supportFeedback.textContent = "Напиши повідомлення перед відправкою.";
    return;
  }

  if (!API_BASE_URL) {
    if (supportFeedback) {
      supportFeedback.textContent =
        "Не налаштовано VITE_API_URL. Також можна написати /support у боті.";
    }
    return;
  }

  try {
    const res = await fetch(`${API_BASE_URL}/api/support`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tg_id: tgId,
        nickname: playerNick || "",
        username: tgUsername,
        message: text,
      }),
    });
    if (!res.ok) throw new Error("Failed");
  } catch {
    if (supportFeedback) {
      supportFeedback.textContent = "Не вдалося надіслати на сервер, спробуй ще раз.";
    }
    return;
  }

  if (supportMessageInput) supportMessageInput.value = "";
  if (supportFeedback) {
    supportFeedback.textContent = "Надіслано адміну! Відповідь прийде тобі в Telegram.";
  }
});

refreshRatingBtn?.addEventListener("click", refreshLeaderboard);

goEnterNickBtn?.addEventListener("click", () => {
  closeNickModal();
  switchTab("rating");
  setTimeout(() => {
    nickInput?.focus();
    nickInput?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, 60);
});

closeNickModalBtn?.addEventListener("click", closeNickModal);

nickModal?.addEventListener("click", (event) => {
  if (event.target === nickModal) {
    closeNickModal();
  }
});

function switchTab(tab) {
  const validTab = tab === "zirka" ? "zirka" : tab === "rating" ? "rating" : "croco";
  navItems.forEach((item) => {
    item.classList.toggle("active", item.dataset.tab === validTab);
  });
  panelCroco?.classList.toggle("active", validTab === "croco");
  panelRating?.classList.toggle("active", validTab === "rating");
  panelZirka?.classList.toggle("active", validTab === "zirka");

  if (validTab === "rating") {
    refreshLeaderboard();
  }
}

soundToggleBtn?.addEventListener("click", () => {
  soundEnabled = !soundEnabled;
  localStorage.setItem(SOUND_KEY, soundEnabled ? "1" : "0");
  syncSoundButton();
  if (soundEnabled) {
    playSound("safe");
  }
});

navItems.forEach((item) => {
  item.addEventListener("click", () => switchTab(item.dataset.tab));
});

copyZirkaBtn?.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(ZIRKA_URL);
    const prev = copyZirkaBtn.textContent;
    copyZirkaBtn.textContent = "Скопійовано!";
    setTimeout(() => {
      copyZirkaBtn.textContent = prev;
    }, 1400);
  } catch {
    copyZirkaBtn.textContent = ZIRKA_URL;
  }
});

modeBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    modeBtns.forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    totalTeeth = Number(btn.dataset.count);
    resetRound();
  });
});

// Масштабуємо крокодила під вільне місце на екрані
const crocoStage = document.getElementById("crocoStage");

function fitCroco() {
  if (!crocoStage.clientHeight || predatorHead.classList.contains("jaw-shut")) return;
  const scale = Math.min(1.15, crocoStage.clientHeight / (predatorHead.offsetHeight + 8),
    crocoStage.clientWidth / (predatorHead.offsetWidth * 1.04));
  predatorHead.style.setProperty("--fit", scale.toFixed(3));
}

new ResizeObserver(fitCroco).observe(crocoStage);
new ResizeObserver(fitCroco).observe(predatorHead);

newRoundBtn?.addEventListener("click", resetRound);

syncSoundButton();
syncProfileUi();
resetRound();
refreshLeaderboard();
openNickModalIfMissing();
// ================================================================
// ПОВНИЙ ЕКРАН: відступ під годинник і кнопки Telegram + лого вгорі
// ================================================================
const screenStyle = document.createElement("style");
screenStyle.textContent = `
  .top-brand { display: none !important; }
  .app {
    padding-top: calc(6px + var(--top-safe, 0px) + var(--top-bar, 0px)) !important;
    padding-bottom: calc(6px + var(--bottom-safe, 0px)) !important;
  }
  .app::before {
    content: "ANIMAL SOUL";
    position: fixed;
    top: var(--top-safe, 0px);
    height: var(--top-bar, 0px);
    left: 50%;
    transform: translateX(-50%);
    overflow: hidden;
    display: flex;
    align-items: center;
    white-space: nowrap;
    font-size: 1.15rem;
    font-weight: 900;
    letter-spacing: 0.5px;
    background: linear-gradient(180deg, #ffd27a, #ff8a1c 55%, #ff4d0a);
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
    pointer-events: none;
  }
`;
document.head.appendChild(screenStyle);

function syncSafeArea() {
  let top = tg?.safeAreaInset?.top || 0;
  let bar = tg?.contentSafeAreaInset?.top || 0;
  // деякі телефони повідомляють 0 навіть у повному екрані, тоді беремо запас
  if (tg?.isFullscreen) {
    top = top || 36;
    bar = bar || 48;
  }
  const root = document.documentElement.style;
  root.setProperty("--top-safe", `${top}px`);
  root.setProperty("--top-bar", `${bar}px`);
  root.setProperty("--bottom-safe", `${tg?.safeAreaInset?.bottom || 0}px`);
}

["safeAreaChanged", "contentSafeAreaChanged", "fullscreenChanged", "viewportChanged"].forEach(
  (name) => tg?.onEvent?.(name, syncSafeArea)
);
syncSafeArea();
