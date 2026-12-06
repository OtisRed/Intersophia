// ===== DAKR/LIGHT =====

const toggleBtn = document.getElementById('theme-toggle');
const body = document.body;

if (localStorage.getItem('theme') === 'light') {
  body.classList.add('light-theme');
}

toggleBtn?.addEventListener('click', () => {
  body.classList.toggle('light-theme');
  localStorage.setItem('theme', body.classList.contains('light-theme') ? 'light' : 'dark');
});

// ===== FAQ APP =====

(() => {
  // ===== CONFIGURATION =====
  const CONFIG = {
    // Data source
    DATA_URL: '../assets/faq-data.json',

    // Animation & timing
    FADE_OUT_DURATION: 150,
    FADE_IN_DURATION: 300,
    LOADING_DELAY_MS: 100,

    // UX Enhancement flags
    KEYBOARD_NAVIGATION_ENABLED: true,
    LOADING_SKELETON_ITEMS: 3,
  };

  const reduceMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)');

  const dom = {
    viewer: document.getElementById('question-display'),
    sidebar: document.getElementById('question-sidebar'),
  };

  const state = {
    questions: new Map(),     // Single source of truth - O(1) lookup by question ID
    sections: [],            // Processed sections with cached valid items
    activeId: null,
    elements: {
      sidebar: new Map(),    // Cached references to rendered sidebar <button> elements
    },
    bound: {
      sidebar: false,        // Event delegation binding flag
    },
  };

  init();

  /**
   * Initializes the FAQ application
   * Sets up global listeners, shows loading state, fetches JSON data, and hydrates UI
   * @async
   * @function init
   */
  async function init() {
    if (!dom.sidebar || !dom.viewer) return;

    bindGlobalListeners();
    showLoadingState();

    try {
      await new Promise((resolve) => setTimeout(resolve, CONFIG.LOADING_DELAY_MS));

      const sections = await loadFaqData();
      hydrate(sections);
    } catch (error) {
      showErrorState(error);
      handleDataLoadError(error);
    }
  }

  /**
   * Loads FAQ data from external JSON file
   * @async
   * @function loadFaqData
   * @returns {Promise<Array>} Array of FAQ sections with items
   * @throws {Error} When fetch fails or data format is invalid
   */
  async function loadFaqData() {
    const response = await fetch(CONFIG.DATA_URL, { cache: 'no-store' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    if (!Array.isArray(data)) throw new Error('FAQ musi być tablicą sekcji');
    return data;
  }

  /**
   * Converts Markdown links, bold text, and bullet points to semantic HTML
   * @function formatMarkdown
   * @param {string|Array} text - Text content containing Markdown syntax
   * @returns {string} HTML string with <p>, <a>, <strong>, <ul>, and <li> elements
   */
  function formatMarkdown(text) {
    if (!text) return '';

    if (Array.isArray(text)) {
      text = text.join('\n');
    } else {
      text = String(text);
    }

    let html = text.replace(
      /\[([^\]]+)\]\s*\(\s*([^)]+?)\s*\)/g,
      '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>'
    );

    html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');

    const lines = html.split(/(?:\r?\n|<br\s*\/?>)/i);

    let inList = false;
    let inParagraph = false;
    const result = [];

    for (const line of lines) {
      const trimmedLine = line.trim();

      if (/^[-*]\s+(.*)/.test(trimmedLine)) {
        if (inParagraph) {
          result[result.length - 1] += '</p>';
          inParagraph = false;
        }
        if (!inList) {
          result.push('<ul>');
          inList = true;
        }
        result.push(trimmedLine.replace(/^[-*]\s+(.*)/, '<li>$1</li>'));
      } else if (trimmedLine === '') {
        if (inList) {
          result.push('</ul>');
          inList = false;
        }
        if (inParagraph) {
          result[result.length - 1] += '</p>';
          inParagraph = false;
        }
      } else {
        if (inList) {
          result.push('</ul>');
          inList = false;
        }

        if (!inParagraph) {
          result.push('<p>' + trimmedLine);
          inParagraph = true;
        } else {
          result[result.length - 1] += ' ' + trimmedLine;
        }
      }
    }

    if (inList) {
      result.push('</ul>');
    }
    if (inParagraph) {
      result[result.length - 1] += '</p>';
    }

    return result.join('\n');
  }

  /**
   * Hydrates the application state with FAQ data and renders initial content
   * @function hydrate
   * @param {Array} sections - Raw FAQ sections from loadFaqData
   */
  function hydrate(sections) {
    const rawSections = Array.isArray(sections) ? sections : [];
    const { questions, processedSections } = buildQuestionIndex(rawSections);

    state.sections = processedSections;
    state.questions = questions;

    const hashCandidate = resolveQuestionId(extractHashId());
    if (hashCandidate) {
      state.activeId = hashCandidate;
    } else if (!state.activeId || !state.questions.has(state.activeId)) {
      const firstQuestion = Array.from(state.questions.values()).sort((a, b) => a.order - b.order)[0];
      state.activeId = firstQuestion?.id || null;
    }

    renderSidebar();

    if (state.activeId && state.questions.has(state.activeId)) {
      renderQuestion(state.activeId);
      updateSidebarActive(state.activeId);
      setHashQuestionId(state.activeId);
    } else if (dom.viewer) {
      dom.viewer.innerHTML = '<p class="question-empty">Brak pytań do wyświetlenia.</p>';
    }
  }

  /**
   * Builds question index and processes sections for optimal rendering
   * Creates a Map for O(1) question lookups and caches valid items per section
   * @function buildQuestionIndex
   * @param {Array} sections - Raw FAQ sections from JSON
   * @returns {Object} Object containing questions Map and processed sections
   */
  function buildQuestionIndex(sections) {
    const questions = new Map();

    const processedSections = sections.map((section) => {
      const items = Array.isArray(section?.items) ? section.items : [];
      const validItems = [];

      items.forEach((item) => {
        if (!item || !item.id) return;
        const id = String(item.id);
        if (questions.has(id)) return;

        const entry = {
          id,
          section: section?.section || '',
          question: item.q || '',
          answer: item.a || '',
          order: questions.size,
        };

        questions.set(id, entry);
        validItems.push(entry);
      });

      return {
        ...section,
        validItems,
      };
    });

    return { questions, processedSections };
  }

  /**
   * Renders the desktop sidebar with section headers and question buttons
   * Matches structure: .question-section-header + button.side-link
   * @function renderSidebar
   */
  function renderSidebar() {
    if (!dom.sidebar) return;

    state.elements.sidebar.clear();
    const fragment = document.createDocumentFragment();

    state.sections.forEach((section) => {
      const validItems = section?.validItems || [];
      if (!validItems.length) return;

      if (!section.hideHeading && section.section) {
        const header = document.createElement('div');
        header.className = 'question-section-header';
        header.textContent = section.section;
        fragment.appendChild(header);
      }

      validItems.forEach((entry) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'side-link';
        button.dataset.questionId = entry.id;
        button.setAttribute('aria-controls', 'question-display');
        button.innerHTML = `<span>${entry.question}</span>`;

        fragment.appendChild(button);
        state.elements.sidebar.set(entry.id, button);
      });
    });

    dom.sidebar.replaceChildren(fragment);

    if (!state.bound.sidebar) {
      dom.sidebar.addEventListener('click', handleSidebarClick);
      state.bound.sidebar = true;
    }
  }

  /**
   * Renders a specific question answer in the #question-display container
   * @function renderQuestion
   * @param {string} id - Question ID to render
   */
  function renderQuestion(id) {
    if (!dom.viewer) return;
    const entry = state.questions.get(id);
    if (!entry) return;

    const hasExistingContent =
      dom.viewer.children.length > 0 && !dom.viewer.querySelector('.loading-skeleton');

    if (hasExistingContent && !prefersReducedMotion()) {
      dom.viewer.classList.add('content-fade-out');

      setTimeout(() => {
        updateQuestionContent(entry);
      }, CONFIG.FADE_OUT_DURATION);
    } else {
      updateQuestionContent(entry);
    }
  }

  /**
   * Updates #question-display inner HTML with formatted Markdown and triggers transitions
   * @function updateQuestionContent
   * @param {Object} entry - Question entry object from state.questions
   */
  function updateQuestionContent(entry) {
    dom.viewer.setAttribute('tabindex', '0');
    dom.viewer.dataset.questionId = entry.id;
    dom.viewer.setAttribute('aria-label', entry.question);
    
    dom.viewer.innerHTML = `<div class="question-answer">${formatMarkdown(entry.answer)}</div>`;

    dom.viewer.classList.remove('content-fade-out');
    if (!prefersReducedMotion()) {
      dom.viewer.classList.add('content-fade-in');
      setTimeout(() => dom.viewer.classList.remove('content-fade-in'), CONFIG.FADE_IN_DURATION);
    }

    scrollQuestionToTop();
  }

  /**
   * Updates active states and ARIA attributes on sidebar buttons
   * @function updateSidebarActive
   * @param {string} id - Active question ID
   */
  function updateSidebarActive(id) {
    state.elements.sidebar.forEach((button, questionId) => {
      const isActive = questionId === id;
      button.classList.toggle('active', isActive);
      button.classList.toggle('is-active', isActive);
      button.setAttribute('aria-current', isActive ? 'true' : 'false');
    });
  }

  /**
   * Applies a question as active, updates display, sidebar, and URL hash
   * @function applyActiveQuestion
   * @param {string} id - Question ID to activate
   * @param {Object} [options] - Configuration options
   * @param {boolean} [options.syncHash=true] - Whether to update URL hash
   */
  function applyActiveQuestion(id, { syncHash = true } = {}) {
    if (!id || !state.questions.has(id)) return;

    state.activeId = id;
    renderQuestion(id);
    updateSidebarActive(id);
    if (syncHash) setHashQuestionId(id);
  }

  /**
   * Handles delegated clicks on sidebar navigation buttons
   * @function handleSidebarClick
   * @param {MouseEvent} event - Click event from sidebar container
   */
  function handleSidebarClick(event) {
    const button = event.target.closest('.side-link');
    if (!button) return;

    const id = button.dataset.questionId;
    if (!id || !state.questions.has(id)) return;

    if (id === state.activeId) {
      scrollQuestionToTop();
      return;
    }

    applyActiveQuestion(id, { syncHash: true });
  }

  /**
   * Smoothly scrolls the #question-display container back to the top
   * @function scrollQuestionToTop
   */
  function scrollQuestionToTop() {
    if (!dom.viewer) return;
    const behavior = prefersReducedMotion() ? 'auto' : 'smooth';

    if (typeof dom.viewer.scrollTo === 'function') {
      dom.viewer.scrollTo({ top: 0, behavior });
    } else {
      dom.viewer.scrollTop = 0;
    }
  }

  /**
   * Updates the browser URL hash without triggering page jump
   * @function setHashQuestionId
   * @param {string} id - Question ID to write to URL hash
   */
  function setHashQuestionId(id) {
    if (!id) return;
    const encoded = encodeURIComponent(id);
    const current = window.location.hash.replace(/^#/, '');
    if (current === encoded) return;

    if (typeof history.replaceState === 'function') {
      history.replaceState(null, '', `#${encoded}`);
    } else {
      window.location.hash = `#${encoded}`;
    }
  }

  /**
   * Extracts and decodes the current question ID from window.location.hash
   * @function extractHashId
   * @returns {string|null} Decoded hash string or null
   */
  function extractHashId() {
    if (!window.location.hash) return null;
    let hash = window.location.hash.slice(1);
    if (!hash) return null;
    try {
      hash = decodeURIComponent(hash);
    } catch (error) {
      console.warn('Failed to decode URL hash:', error.message);
    }
    return hash.trim() || null;
  }

  /**
   * Validates and resolves a candidate ID against loaded questions
   * @function resolveQuestionId
   * @param {string|null} candidate - Raw ID from URL hash
   * @returns {string|null} Validated question ID or null
   */
  function resolveQuestionId(candidate) {
    if (!candidate || !state.questions.size) return null;
    if (state.questions.has(candidate)) return candidate;

    if (candidate.startsWith('q-')) {
      const trimmed = candidate.slice(2);
      if (state.questions.has(trimmed)) return trimmed;
    } else {
      const prefixed = `q-${candidate}`;
      if (state.questions.has(prefixed)) return prefixed;
    }

    return null;
  }

  /**
   * Syncs active question when URL hash changes externally
   * @function handleHashChange
   */
  function handleHashChange() {
    const candidate = resolveQuestionId(extractHashId());
    if (!candidate || candidate === state.activeId) return;

    applyActiveQuestion(candidate, { syncHash: false });
  }

  /**
   * Keyboard navigation handler (Arrow keys, Home, End, Enter/Space)
   * @function handleKeyboardNavigation
   * @param {KeyboardEvent} event - The keyboard event
   */
  function handleKeyboardNavigation(event) {
    if (!CONFIG.KEYBOARD_NAVIGATION_ENABLED) return;

    const { key, target, ctrlKey, metaKey } = event;

    if (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || ctrlKey || metaKey) {
      return;
    }

    const questionIds = Array.from(state.questions.keys());
    if (!questionIds.length) return;

    const currentIndex = questionIds.indexOf(state.activeId);

    switch (key) {
      case 'ArrowDown':
      case 'ArrowRight':
        event.preventDefault();
        navigateToQuestion(currentIndex + 1, questionIds);
        break;

      case 'ArrowUp':
      case 'ArrowLeft':
        event.preventDefault();
        navigateToQuestion(currentIndex - 1, questionIds);
        break;

      case 'Home':
        event.preventDefault();
        navigateToQuestion(0, questionIds);
        break;

      case 'End':
        event.preventDefault();
        navigateToQuestion(questionIds.length - 1, questionIds);
        break;

      case 'Enter':
      case ' ':
        if (target.classList.contains('side-link')) {
          event.preventDefault();
          target.click();
        }
        break;
    }
  }

/**
* Navigates to a specific question by index with wrap-around and sets focus
* @function navigateToQuestion
* @param {number} targetIndex - Target index in questionIds array
* @param {string[]} questionIds - Ordered array of question IDs
*/
  function navigateToQuestion(targetIndex, questionIds) {
    let wrappedIndex = targetIndex;
    if (targetIndex >= questionIds.length) {
      wrappedIndex = 0;
    } else if (targetIndex < 0) {
      wrappedIndex = questionIds.length - 1;
    }

    const targetId = questionIds[wrappedIndex];
    applyActiveQuestion(targetId, { syncHash: true });

    const sidebarButton = state.elements.sidebar.get(targetId);
    if (sidebarButton && typeof sidebarButton.focus === 'function') {
      sidebarButton.focus({ preventScroll: true });
    }
  }

  /**
   * Renders loading skeletons while FAQ data is being fetched
   * @function showLoadingState
   */
  function showLoadingState() {
    const skeletonItems = Array.from({ length: CONFIG.LOADING_SKELETON_ITEMS }, (_, i) => `
      <div class="skeleton-item" style="animation-delay: ${i * 0.1}s">
        <div class="skeleton-title"></div>
        <div class="skeleton-content"></div>
        <div class="skeleton-content short"></div>
      </div>
    `).join('');

    if (dom.viewer) {
      dom.viewer.innerHTML = `
        <div class="loading-skeleton" aria-label="Ładowanie treści">
          ${skeletonItems}
        </div>
      `;
    }

    if (dom.sidebar) {
      const sidebarSkeleton = Array.from({ length: 6 }, (_, i) => `
        <div class="skeleton-sidebar-item" style="animation-delay: ${i * 0.05}s"></div>
      `).join('');
      dom.sidebar.innerHTML = `<div class="loading-skeleton">${sidebarSkeleton}</div>`;
    }
  }

  /**
   * Renders error state UI when FAQ data fails to load
   * @function showErrorState
   * @param {Error} error - The error that occurred
   */
  function showErrorState(error) {
    if (dom.viewer) {
      dom.viewer.innerHTML = `
        <div class="error-state" role="alert" aria-live="assertive">
          <div class="error-icon">⚠️</div>
          <h2>Nie udało się załadować treści</h2>
          <p>Wystąpił problem podczas pobierania danych FAQ. Sprawdź połączenie i spróbuj ponownie.</p>
          <button class="error-retry-btn" onclick="location.reload()">Odśwież</button>
          <details class="error-details">
            <summary>Szczegóły techniczne</summary>
            <pre>${error.message}</pre>
          </details>
        </div>
      `;
    }

    if (dom.sidebar) {
      dom.sidebar.innerHTML = '';
    }
  }

  /**
   * Binds global window and document event listeners
   * @function bindGlobalListeners
   */
  function bindGlobalListeners() {
    window.addEventListener('hashchange', handleHashChange);
    document.addEventListener('keydown', handleKeyboardNavigation);
  }

  /**
   * Checks if user prefers reduced motion for accessibility
   * @function prefersReducedMotion
   * @returns {boolean} True if reduced motion is preferred
   */
  function prefersReducedMotion() {
    return reduceMotionQuery?.matches ?? false;
  }

  /**
   * Logs data load errors to the console
   * @function handleDataLoadError
   * @param {Error} error - The error that occurred
   */
  function handleDataLoadError(error) {
    console.error('Failed to load FAQ data from faq-data.json:', error);
  }
})();

/**
- Initializes the mobile hamburger menu toggle and close listeners (link click, Escape key, outside click)
- @function initMobileMenu
 */
function initMobileMenu() {
  const menuToggle = document.getElementById('menu-toggle') || document.querySelector('.menu-toggle');
  const mainMenu = document.getElementById('main-menu') || document.querySelector('.menu');

  if (!menuToggle || !mainMenu || menuToggle.dataset.menuInit === 'true') return;
  menuToggle.dataset.menuInit = 'true';

  /**
  - Toggles the mobile navigation menu state and updates ARIA attributes
  - @function toggleMenu
  - @param {boolean} [forceState] - Optional explicit state (`true` to open, `false` to close)
   */
  const toggleMenu = (forceState) => {
    const isOpen = typeof forceState === 'boolean'
      ? forceState
      : menuToggle.getAttribute('aria-expanded') !== 'true';

    menuToggle.setAttribute('aria-expanded', String(isOpen));
    menuToggle.setAttribute('aria-label', isOpen ? 'Zamknij menu' : 'Otwórz menu');
    mainMenu.classList.toggle('is-open', isOpen);
  };

  menuToggle.addEventListener('click', (e) => {
    e.stopPropagation();
    toggleMenu();
  });

  mainMenu.querySelectorAll('a').forEach((link) => {
    link.addEventListener('click', () => toggleMenu(false));
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') toggleMenu(false);
  });

  document.addEventListener('click', (e) => {
    if (!e.target.closest('header')) toggleMenu(false);
  });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initMobileMenu);
} else {
  initMobileMenu();
}