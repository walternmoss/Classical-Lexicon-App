(function () {
  "use strict";

  const MODE_LABELS = {
    flashcards: "3D Flashcards",
    multiple_choice: "Multiple Choice",
    morphology_drill: "Morphology Drill",
    browse_table: "Lexicon Table"
  };

  const DATA_FILES = {
    grc: "data/greek_lexicon.json",
    la: "data/latin_lexicon.json"
  };

  const state = {
    config: null,
    lexicons: {},
    lang: "grc",
    mode: "flashcards",
    selectedTags: {}, // { groupName: Set<string> }
    logic: "AND",
    limit: 0,
    dueOnly: false,
    search: "",
    deck: [],
    fcIndex: 0,
    fcPromptSide: "lemma_to_gloss",
    mcIndex: 0,
    mcScore: 0,
    mcAnswered: 0,
    mcLocked: false,
    morphIndex: 0,
    srs: {} // { [id]: "again" | "good" | "easy" }
  };

  // --- Initialization ---
  async function init() {
    loadSrs();
    loadTheme();

    const cfgRes = await fetch("data/config.json");
    state.config = await cfgRes.json();

    document.getElementById("app-title").textContent = state.config.app_title;
    document.getElementById("app-subtitle").textContent = state.config.app_subtitle;

    state.lang = state.config.default_language || "grc";
    state.mode = state.config.enabled_modes[0] || "flashcards";
    state.limit = state.config.default_session_limit || 0;

    // Load all enabled lexicons so cross-references work immediately
    await Promise.all(
      state.config.enabled_languages.map(async (langCode) => {
        const res = await fetch(DATA_FILES[langCode]);
        state.lexicons[langCode] = await res.json();
      })
    );

    applyUrlHash();
    renderLanguageSwitcher();
    renderModeTabs();
    bindGlobalEvents();
    rebuildTagSidebar();
    rebuildDeck(false);
  }

  // --- Local Storage & URL Hash ---
  function loadSrs() {
    try {
      const saved = localStorage.getItem("classical_lexicon_srs_v1");
      if (saved) state.srs = JSON.parse(saved);
    } catch (_) {
      state.srs = {};
    }
  }

  function saveSrs() {
    if (!state.config?.enable_srs_storage) return;
    try {
      localStorage.setItem("classical_lexicon_srs_v1", JSON.stringify(state.srs));
    } catch (_) {}
  }

  function loadTheme() {
    if (localStorage.getItem("classical_lexicon_theme") === "dark") {
      document.body.classList.add("dark-theme");
      document.getElementById("theme-toggle-btn").textContent = "Light Mode";
    }
  }

  function syncUrlHash() {
    const params = new URLSearchParams();
    params.set("lang", state.lang);
    params.set("mode", state.mode);
    if (state.logic !== "AND") params.set("logic", state.logic);
    if (state.limit > 0) params.set("limit", String(state.limit));

    Object.entries(state.selectedTags).forEach(([group, set]) => {
      if (set.size > 0) {
        params.set(`tag_${group}`, Array.from(set).join(","));
      }
    });
    history.replaceState(null, "", `#${params.toString()}`);
  }

  function applyUrlHash() {
    if (!window.location.hash || window.location.hash.length < 2) return;
    const params = new URLSearchParams(window.location.hash.slice(1));
    const lang = params.get("lang");
    if (lang && state.config.enabled_languages.includes(lang)) {
      state.lang = lang;
    }
    const mode = params.get("mode");
    if (mode && state.config.enabled_modes.includes(mode)) {
      state.mode = mode;
    }
    if (params.get("logic") === "OR") state.logic = "OR";
    if (params.get("limit")) state.limit = Number(params.get("limit")) || 0;

    params.forEach((val, key) => {
      if (key.startsWith("tag_")) {
        const group = key.slice(4);
        state.selectedTags[group] = new Set(val.split(",").filter(Boolean));
      }
    });

    document.getElementById("logic-mode").value = state.logic;
    document.getElementById("session-limit").value = String(state.limit);
  }

  // --- UI Chrome ---
  function renderLanguageSwitcher() {
    const container = document.getElementById("lang-switcher");
    container.innerHTML = "";
    if (state.config.enabled_languages.length <= 1) {
      container.classList.add("hidden");
      return;
    }
    state.config.enabled_languages.forEach((code) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = state.config.language_labels[code] || code.toUpperCase();
      if (code === state.lang) btn.classList.add("active");
      btn.addEventListener("click", () => {
        if (state.lang === code) return;
        state.lang = code;
        state.selectedTags = {};
        renderLanguageSwitcher();
        rebuildTagSidebar();
        rebuildDeck(false);
      });
      container.appendChild(btn);
    });
  }

  function renderModeTabs() {
    const container = document.getElementById("mode-tabs");
    container.innerHTML = "";
    state.config.enabled_modes.forEach((modeKey) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "mode-tab" + (state.mode === modeKey ? " active" : "");
      btn.textContent = MODE_LABELS[modeKey] || modeKey;
      btn.addEventListener("click", () => {
        state.mode = modeKey;
        renderModeTabs();
        renderActiveMode();
        syncUrlHash();
      });
      container.appendChild(btn);
    });
  }

  function rebuildTagSidebar() {
    const container = document.getElementById("tag-groups-container");
    container.innerHTML = "";
    const entries = state.lexicons[state.lang] || [];

    state.config.visible_tag_groups.forEach((group) => {
      const counts = new Map();
      entries.forEach((entry) => {
        const list = entry.tags?.[group] || [];
        list.forEach((tag) => counts.set(tag, (counts.get(tag) || 0) + 1));
      });
      if (counts.size === 0) return;

      if (!state.selectedTags[group]) state.selectedTags[group] = new Set();

      const groupDiv = document.createElement("div");
      groupDiv.className = "tag-group";

      const title = document.createElement("div");
      title.className = "tag-group-title";
      title.textContent = state.config.tag_group_labels[group] || group;
      groupDiv.appendChild(title);

      const pillsDiv = document.createElement("div");
      pillsDiv.className = "tag-pills";

      Array.from(counts.entries())
        .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
        .forEach(([tag, count]) => {
          const pill = document.createElement("button");
          pill.type = "button";
          pill.className = "tag-pill" + (state.selectedTags[group].has(tag) ? " selected" : "");
          pill.textContent = `${tag} (${count})`;
          pill.addEventListener("click", () => {
            if (state.selectedTags[group].has(tag)) {
              state.selectedTags[group].delete(tag);
              pill.classList.remove("selected");
            } else {
              state.selectedTags[group].add(tag);
              pill.classList.add("selected");
            }
            rebuildDeck(false);
          });
          pillsDiv.appendChild(pill);
        });

      groupDiv.appendChild(pillsDiv);
      container.appendChild(groupDiv);
    });
  }

  // --- Filtering & Deck Building ---
  function rebuildDeck(shuffle = false) {
    const entries = state.lexicons[state.lang] || [];
    const query = state.search.trim().toLowerCase();

    const activeFilters = [];
    Object.entries(state.selectedTags).forEach(([group, set]) => {
      set.forEach((tag) => activeFilters.push({ group, tag }));
    });

    let filtered = entries.filter((item) => {
      if (state.dueOnly && state.srs[item.id] === "easy") {
        return false;
      }

      if (query) {
        const haystack = [
          item.lemma,
          item.dictionary_entry,
          item.transliteration,
          item.gloss,
          item.nuance_notes,
          item.etymology
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        if (!haystack.includes(query)) return false;
      }

      if (activeFilters.length > 0) {
        if (state.logic === "AND") {
          return activeFilters.every((f) => (item.tags?.[f.group] || []).includes(f.tag));
        } else {
          return activeFilters.some((f) => (item.tags?.[f.group] || []).includes(f.tag));
        }
      }
      return true;
    });

    if (shuffle) {
      filtered = shuffleArray(filtered);
    }

    if (state.limit > 0 && filtered.length > state.limit) {
      filtered = filtered.slice(0, state.limit);
    }

    state.deck = filtered;
    state.fcIndex = 0;
    state.mcIndex = 0;
    state.mcScore = 0;
    state.mcAnswered = 0;
    state.mcLocked = false;
    state.morphIndex = 0;

    updateStatusBadges();
    syncUrlHash();
    renderActiveMode();
  }

  function updateStatusBadges() {
    const totalLang = (state.lexicons[state.lang] || []).length;
    const masteredCount = (state.lexicons[state.lang] || []).filter(
      (item) => state.srs[item.id] === "easy"
    ).length;

    document.getElementById("active-count-badge").textContent = `${state.deck.length} terms in deck`;
    document.getElementById("mastery-summary-badge").textContent = `${masteredCount} / ${totalLang} mastered`;
  }

  function renderActiveMode() {
    const emptyEl = document.getElementById("empty-state");
    document.querySelectorAll(".mode-view").forEach((el) => el.classList.add("hidden"));

    if (state.deck.length === 0) {
      emptyEl.classList.remove("hidden");
      return;
    }
    emptyEl.classList.add("hidden");

    const view = document.getElementById(`view-${state.mode}`);
    if (view) view.classList.remove("hidden");

    if (state.mode === "flashcards") renderFlashcard();
    else if (state.mode === "multiple_choice") renderMultipleChoice();
    else if (state.mode === "morphology_drill") renderMorphologyDrill();
    else if (state.mode === "browse_table") renderLexiconTable();
  }

  // --- Mode 1: 3D Flashcards ---
  function renderFlashcard() {
    const item = state.deck[state.fcIndex];
    const cardEl = document.getElementById("fc-card");
    cardEl.classList.remove("flipped");

    document.getElementById("fc-progress-text").textContent = `Card ${state.fcIndex + 1} of ${state.deck.length}`;
    document.getElementById("fc-domain-badge").textContent = (item.tags?.domain || ["General"]).join(" · ");

    const srsState = state.srs[item.id];
    const srsBadge = document.getElementById("fc-srs-badge");
    srsBadge.textContent = srsState === "easy" ? "Mastered" : srsState === "good" ? "Reviewing" : srsState === "again" ? "Needs Practice" : "New";

    const frontMain = document.getElementById("fc-front-main");
    const frontSub = document.getElementById("fc-front-sub");
    frontMain.className = "card-headword";

    if (state.fcPromptSide === "gloss_to_lemma") {
      frontMain.textContent = item.gloss;
      frontMain.style.fontSize = "1.55rem";
      frontSub.textContent = `${item.pos} · ${(item.tags?.domain || []).join(", ")}`;
    } else if (state.fcPromptSide === "lemma_to_morph") {
      frontMain.textContent = item.lemma;
      frontMain.style.fontSize = "2.35rem";
      frontMain.classList.add(item.language === "grc" ? "grc" : "la-term");
      frontSub.textContent = "Recall full citation, gender/declension & etymology";
    } else {
      frontMain.textContent = item.lemma;
      frontMain.style.fontSize = "2.35rem";
      frontMain.classList.add(item.language === "grc" ? "grc" : "la-term");
      frontSub.textContent = item.transliteration || item.dictionary_entry;
    }

    // Back face
    const backLemma = document.getElementById("fc-back-lemma");
    backLemma.textContent = item.lemma;
    backLemma.className = "back-lemma " + (item.language === "grc" ? "grc" : "la-term");
    document.getElementById("fc-back-dict").textContent = `${item.dictionary_entry} (${item.pos})`;
    document.getElementById("fc-back-gloss").textContent = item.gloss;
    document.getElementById("fc-back-nuance").textContent = item.nuance_notes || "";

    document.getElementById("fc-back-etym").innerHTML = `<strong>Literal &amp; Etymology:</strong> ${escapeHtml(item.etymology || "—")}`;
    document.getElementById("fc-back-trap").innerHTML = `<strong>Translation Trap:</strong> ${escapeHtml(item.translation_trap || "None noted.")}`;

    const exBox = document.getElementById("fc-back-example");
    if (item.example && item.example.text) {
      exBox.classList.remove("hidden");
      exBox.innerHTML = `<strong>Source Context (${escapeHtml(item.example.source || "")}):</strong> <span class="${item.language === "grc" ? "grc" : "la-term"}">${escapeHtml(item.example.text)}</span> — <em>${escapeHtml(item.example.translation || "")}</em>`;
    } else {
      exBox.classList.add("hidden");
    }

    // Cross-language parallel button
    const crossBtn = document.getElementById("fc-crossref-btn");
    const targetLang = item.language === "grc" ? "la" : "grc";
    const refId = (item.cross_refs || [])[0];
    const refEntry = (state.lexicons[targetLang] || []).find((e) => e.id === refId);

    if (refEntry && state.config.enabled_languages.includes(targetLang)) {
      crossBtn.classList.remove("hidden");
      crossBtn.textContent = `${targetLang === "la" ? "Latin" : "Greek"} Parallel: ${refEntry.lemma}`;
      crossBtn.onclick = (e) => {
        e.stopPropagation();
        state.lang = targetLang;
        state.selectedTags = {};
        state.search = refEntry.lemma;
        document.getElementById("search-input").value = refEntry.lemma;
        renderLanguageSwitcher();
        rebuildTagSidebar();
        rebuildDeck(false);
      };
    } else {
      crossBtn.classList.add("hidden");
    }
  }

  // --- Mode 2: Multiple Choice ---
  function renderMultipleChoice() {
    const item = state.deck[state.mcIndex];
    state.mcLocked = false;

    document.getElementById("mc-counter").textContent = `Question ${state.mcIndex + 1} of ${state.deck.length}`;
    document.getElementById("mc-score").textContent = `Score: ${state.mcScore} / ${state.mcAnswered}`;

    const termEl = document.getElementById("mc-prompt-term");
    termEl.textContent = item.lemma;
    termEl.className = "quiz-term " + (item.language === "grc" ? "grc" : "la-term");
    document.getElementById("mc-prompt-sub").textContent = `${item.transliteration ? item.transliteration + " · " : ""}${item.pos}`;

    const pool = (state.lexicons[state.lang] || []).filter((e) => e.id !== item.id);
    const samePos = pool.filter((e) => e.pos === item.pos);
    const distractorSource = samePos.length >= 3 ? samePos : pool;
    const distractors = shuffleArray(distractorSource).slice(0, 3);
    const options = shuffleArray([item, ...distractors]);

    const optionsBox = document.getElementById("mc-options");
    optionsBox.innerHTML = "";
    const feedbackEl = document.getElementById("mc-feedback");
    feedbackEl.classList.add("hidden");
    const nextBtn = document.getElementById("mc-next-btn");
    nextBtn.disabled = true;

    options.forEach((opt) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "mc-option-btn";
      btn.textContent = opt.gloss;
      btn.addEventListener("click", () => {
        if (state.mcLocked) return;
        state.mcLocked = true;
        state.mcAnswered += 1;

        const isCorrect = opt.id === item.id;
        if (isCorrect) {
          state.mcScore += 1;
          btn.classList.add("correct");
        } else {
          btn.classList.add("incorrect");
          Array.from(optionsBox.children).forEach((child, idx) => {
            if (options[idx].id === item.id) child.classList.add("correct");
          });
        }

        Array.from(optionsBox.children).forEach((b) => (b.disabled = true));
        document.getElementById("mc-score").textContent = `Score: ${state.mcScore} / ${state.mcAnswered}`;
        feedbackEl.classList.remove("hidden");
        feedbackEl.innerHTML = `<strong>${isCorrect ? "Correct!" : "Review:"}</strong> ${escapeHtml(item.nuance_notes || item.gloss)}`;
        nextBtn.disabled = false;
      });
      optionsBox.appendChild(btn);
    });
  }

  // --- Mode 3: Morphology Drill ---
  function renderMorphologyDrill() {
    const item = state.deck[state.morphIndex];
    document.getElementById("morph-counter").textContent = `Item ${state.morphIndex + 1} of ${state.deck.length}`;
    document.getElementById("morph-pos-badge").textContent = item.pos;

    const lemmaEl = document.getElementById("morph-lemma");
    lemmaEl.textContent = item.lemma;
    lemmaEl.className = "quiz-term " + (item.language === "grc" ? "grc" : "la-term");
    document.getElementById("morph-gloss-hint").textContent = `Meaning: ${item.gloss}`;

    const gd = item.grammar_detail || {};
    const grammarSummary = [gd.gender, gd.declension_or_conjugation, gd.principal_parts]
      .filter(Boolean)
      .join(" · ") || item.pos;

    document.getElementById("morph-dict").textContent = item.dictionary_entry;
    document.getElementById("morph-grammar").textContent = grammarSummary;
    document.getElementById("morph-etym").textContent = item.etymology || "—";

    document.getElementById("morph-reveal-box").classList.add("hidden");
    document.getElementById("morph-reveal-btn").classList.remove("hidden");
    document.getElementById("morph-next-btn").classList.add("hidden");
  }

  // --- Mode 4: Lexicon Table ---
  function renderLexiconTable() {
    const tbody = document.getElementById("lexicon-table-body");
    tbody.innerHTML = "";

    state.deck.forEach((item) => {
      const tr = document.createElement("tr");
      const gd = item.grammar_detail || {};
      const grammarParts = [item.pos, gd.gender, gd.declension_or_conjugation, gd.principal_parts]
        .filter(Boolean)
        .join("<br>");

      const allTags = Object.values(item.tags || {}).flat();
      const tagHtml = allTags.map((t) => `<span class="table-tag">${escapeHtml(t)}</span>`).join(" ");

      tr.innerHTML = `
        <td>
          <div class="${item.language === "grc" ? "grc" : "la-term"}" style="font-size:1.15rem;font-weight:700;">${escapeHtml(item.lemma)}</div>
          <div class="muted-text">${escapeHtml(item.dictionary_entry)}</div>
          ${item.transliteration ? `<div class="muted-text"><em>${escapeHtml(item.transliteration)}</em></div>` : ""}
        </td>
        <td>${grammarParts}</td>
        <td>
          <strong>${escapeHtml(item.gloss)}</strong>
          <div style="margin-top:0.25rem;">${escapeHtml(item.nuance_notes || "")}</div>
        </td>
        <td>
          <div><strong>Etym:</strong> ${escapeHtml(item.etymology || "—")}</div>
          ${item.translation_trap ? `<div style="margin-top:0.3rem;color:var(--accent);"><strong>Trap:</strong> ${escapeHtml(item.translation_trap)}</div>` : ""}
        </td>
        <td>${tagHtml}</td>
      `;
      tbody.appendChild(tr);
    });
  }

  // --- Events & Helpers ---
  function bindGlobalEvents() {
    document.getElementById("search-input").addEventListener("input", (e) => {
      state.search = e.target.value;
      rebuildDeck(false);
    });

    document.getElementById("logic-mode").addEventListener("change", (e) => {
      state.logic = e.target.value;
      rebuildDeck(false);
    });

    document.getElementById("session-limit").addEventListener("change", (e) => {
      state.limit = Number(e.target.value) || 0;
      rebuildDeck(false);
    });

    document.getElementById("due-only-toggle").addEventListener("change", (e) => {
      state.dueOnly = e.target.checked;
      rebuildDeck(false);
    });

    const resetAll = () => {
      state.selectedTags = {};
      state.search = "";
      state.dueOnly = false;
      document.getElementById("search-input").value = "";
      document.getElementById("due-only-toggle").checked = false;
      rebuildTagSidebar();
      rebuildDeck(false);
    };

    document.getElementById("clear-filters-btn").addEventListener("click", resetAll);
    document.getElementById("empty-reset-btn").addEventListener("click", resetAll);

    document.getElementById("shuffle-deck-btn").addEventListener("click", () => {
      rebuildDeck(true);
      showToast("Deck shuffled");
    });

    document.getElementById("share-deck-btn").addEventListener("click", () => {
      navigator.clipboard?.writeText(window.location.href);
      showToast("Custom deck link copied to clipboard");
    });

    document.getElementById("theme-toggle-btn").addEventListener("click", (e) => {
      const isDark = document.body.classList.toggle("dark-theme");
      localStorage.setItem("classical_lexicon_theme", isDark ? "dark" : "light");
      e.target.textContent = isDark ? "Light Mode" : "Dark Mode";
    });

    // Flashcard controls
    const cardEl = document.getElementById("fc-card");
    cardEl.addEventListener("click", () => cardEl.classList.toggle("flipped"));

    document.getElementById("fc-prompt-side").addEventListener("change", (e) => {
      state.fcPromptSide = e.target.value;
      renderFlashcard();
    });

    document.getElementById("fc-prev-btn").addEventListener("click", () => {
      state.fcIndex = (state.fcIndex - 1 + state.deck.length) % state.deck.length;
      renderFlashcard();
    });

    document.getElementById("fc-next-btn").addEventListener("click", () => {
      state.fcIndex = (state.fcIndex + 1) % state.deck.length;
      renderFlashcard();
    });

    document.querySelectorAll(".srs-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = state.deck[state.fcIndex];
        state.srs[item.id] = btn.dataset.srs;
        saveSrs();
        updateStatusBadges();
        state.fcIndex = (state.fcIndex + 1) % state.deck.length;
        renderFlashcard();
      });
    });

    // Multiple Choice Next
    document.getElementById("mc-next-btn").addEventListener("click", () => {
      state.mcIndex = (state.mcIndex + 1) % state.deck.length;
      renderMultipleChoice();
    });

    // Morphology Drill
    document.getElementById("morph-reveal-btn").addEventListener("click", () => {
      document.getElementById("morph-reveal-box").classList.remove("hidden");
      document.getElementById("morph-reveal-btn").classList.add("hidden");
      document.getElementById("morph-next-btn").classList.remove("hidden");
    });

    document.getElementById("morph-next-btn").addEventListener("click", () => {
      state.morphIndex = (state.morphIndex + 1) % state.deck.length;
      renderMorphologyDrill();
    });

    // Keyboard shortcuts for Flashcards
    document.addEventListener("keydown", (e) => {
      if (state.mode !== "flashcards" || state.deck.length === 0) return;
      if (["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement?.tagName)) return;

      if (e.code === "Space" || e.code === "Enter") {
        e.preventDefault();
        cardEl.classList.toggle("flipped");
      } else if (e.code === "ArrowRight") {
        state.fcIndex = (state.fcIndex + 1) % state.deck.length;
        renderFlashcard();
      } else if (e.code === "ArrowLeft") {
        state.fcIndex = (state.fcIndex - 1 + state.deck.length) % state.deck.length;
        renderFlashcard();
      } else if (["1", "2", "3"].includes(e.key)) {
        const map = { "1": "again", "2": "good", "3": "easy" };
        const item = state.deck[state.fcIndex];
        state.srs[item.id] = map[e.key];
        saveSrs();
        updateStatusBadges();
        state.fcIndex = (state.fcIndex + 1) % state.deck.length;
        renderFlashcard();
      }
    });
  }

  function shuffleArray(arr) {
    const copy = [...arr];
    for (let i = copy.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [copy[i], copy[j]] = [copy[j], copy[i]];
    }
    return copy;
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showToast(msg) {
    const toast = document.getElementById("toast");
    toast.textContent = msg;
    toast.classList.remove("hidden");
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => toast.classList.add("hidden"), 2200);
  }


  // --- Mobile Focus Mode, Touch Swipes & Offline PWA ---
  (function setupMobileAndPwa() {
    const focusBtn = document.getElementById("focus-mode-btn");
    const cardEl = document.getElementById("fc-card");

    if (focusBtn) {
      focusBtn.addEventListener("click", () => {
        const active = document.body.classList.toggle("focus-mode");
        focusBtn.textContent = active ? "Full View" : "Card Only";
      });
    }

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && document.body.classList.contains("focus-mode")) {
        document.body.classList.remove("focus-mode");
        if (focusBtn) focusBtn.textContent = "Card Only";
      }
    });

    if (cardEl) {
      let startX = 0;
      let startY = 0;
      let didSwipe = false;

      cardEl.addEventListener("touchstart", (e) => {
        if (e.touches.length !== 1) return;
        startX = e.touches[0].clientX;
        startY = e.touches[0].clientY;
        didSwipe = false;
      }, { passive: true });

      cardEl.addEventListener("touchend", (e) => {
        if (!e.changedTouches.length || state.deck.length === 0) return;
        const dx = e.changedTouches[0].clientX - startX;
        const dy = e.changedTouches[0].clientY - startY;

        if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.2) {
          didSwipe = true;
          if (dx < 0) {
            state.fcIndex = (state.fcIndex + 1) % state.deck.length;
          } else {
            state.fcIndex = (state.fcIndex - 1 + state.deck.length) % state.deck.length;
          }
          renderFlashcard();
        }
      }, { passive: true });

      // Prevent a horizontal swipe from also firing a click-flip
      cardEl.addEventListener("click", (e) => {
        if (didSwipe) {
          e.stopImmediatePropagation();
          didSwipe = false;
        }
      }, true);
    }

    if ("serviceWorker" in navigator) {
      window.addEventListener("load", () => {
        navigator.serviceWorker.register("./sw.js").catch(() => {});
      });
    }
  })();


  // --- Compact Card Toggle (Hide verbose details below definition) ---
  (function setupCompactCard() {
    const compactBtn = document.getElementById("compact-card-btn");
    if (!compactBtn) return;

    if (localStorage.getItem("classical_lexicon_compact") === "1") {
      document.body.classList.add("compact-card");
      compactBtn.textContent = "Full Details";
    }

    compactBtn.addEventListener("click", () => {
      const isCompact = document.body.classList.toggle("compact-card");
      compactBtn.textContent = isCompact ? "Full Details" : "Compact";
      try {
        localStorage.setItem("classical_lexicon_compact", isCompact ? "1" : "0");
      } catch (_) {}
    });
  })();

  init();
})();

document.addEventListener("DOMContentLoaded", () => {
  const openBtn = document.getElementById("install-help-btn");
  const closeBtn = document.getElementById("install-close-btn");
  const modal = document.getElementById("install-modal");
  if (openBtn && modal) {
    openBtn.addEventListener("click", () => modal.showModal());
  }
  if (closeBtn && modal) {
    closeBtn.addEventListener("click", () => modal.close());
  }
  if (modal) {
    modal.addEventListener("click", (e) => {
      if (e.target === modal) modal.close();
    });
  }
});
