export function createAnnotationView() {
  const ui = document.createElement('div');
  ui.className = 'annotations-ui';
  ui.innerHTML = `
    <div class="annotations-toolbar" role="group" aria-label="Tryb adnotacji">
      <span class="annotations-hint" role="status" hidden></span>
      <span data-list-status class="annotations-sr-only" role="status"></span>
      <div class="annotations-filter" data-filter-bar hidden>
        <label for="annotation-filter" class="annotations-sr-only">Zakres adnotacji</label>
        <select id="annotation-filter"><option value="wszystkie">Wszystkie</option><option value="moje">Moje</option></select>
      </div>
      <button type="button" data-list title="Lista uwag" hidden>Uwagi</button>
      <button type="button" data-add hidden>Zrób adnotację</button>
      <button type="button" data-toggle>Adnotacje</button>
    </div>
    <div class="annotations-region-input" hidden aria-hidden="true"></div>
    <div class="annotations-markers" hidden></div>
    <div class="annotations-outline" aria-hidden="true" hidden></div>
    <dialog class="annotations-dialog" aria-labelledby="annotations-title">
      <form method="dialog">
        <h2 id="annotations-title">Nowa adnotacja</h2>
        <p data-progress role="status"></p>
        <img data-preview alt="Wycinek zaznaczenia" hidden>
        <label for="annotations-comment">Komentarz</label>
        <textarea id="annotations-comment" rows="3" maxlength="3000"></textarea>
        <div class="annotations-actions">
          <button type="button" data-retry hidden>Ponów zrzut</button>
          <button type="button" data-save disabled>Zapisz adnotację</button>
          <button type="submit">Anuluj</button>
        </div>
      </form>
    </dialog>
    <dialog class="annotations-dialog" data-library aria-labelledby="annotation-library-title">
      <h2 id="annotation-library-title" tabindex="-1">Uwagi na stronie</h2>
      <button type="button" data-close-direct hidden aria-label="Zamknij podgląd rozmowy" title="Zamknij podgląd rozmowy">×</button>
      <div data-library-list>
        <p data-library-status role="status"></p>
        <ul class="annotations-list"></ul>
      </div>
      <section class="annotations-detail" hidden>
        <div data-discussion-view>
          <p data-author></p>
          <p data-anchor-missing hidden>Element nie jest widoczny w tym widoku. Poniżej jest zapisany wycinek.</p>
          <p data-comment></p>
          <img data-saved-preview alt="Zapisany wycinek">
          <a data-location>Przejdź do widoku</a>
          <section class="annotations-discussion" aria-labelledby="annotation-discussion-title">
            <h3 id="annotation-discussion-title">Dyskusja</h3>
            <p data-thread-status role="status"></p>
            <ol data-replies></ol>
            <form data-reply-form hidden>
              <label for="annotation-reply">Twoja odpowiedź</label>
              <textarea id="annotation-reply" rows="2" maxlength="3000" required></textarea>
              <div class="annotations-actions"><button type="submit">Odpowiedz</button></div>
            </form>
          </section>
        </div>
        <div class="annotations-export" data-export-fields hidden>
          <form aria-label="Zgłoszenie na GitHub">
            <label for="annotation-export-title">Tytuł zgłoszenia</label>
            <input id="annotation-export-title" name="title" maxlength="120" required>
            <label for="annotation-export-summary">Opis zgłoszenia</label>
            <textarea id="annotation-export-summary" name="summary" rows="4" maxlength="3000" required></textarea>
            <fieldset><legend>Odpowiedzi do opublikowania</legend><div data-export-choices></div></fieldset>
            <fieldset>
              <legend>Wycinek</legend>
              <label><input type="radio" name="image_mode" value="omit" checked> Opublikuj bez obrazka</label>
              <label><input type="radio" name="image_mode" value="include"> Dołącz publiczny wycinek</label>
            </fieldset>
            <section data-export-preview hidden aria-label="Treść publicznego zgłoszenia">
              <strong data-export-preview-title></strong>
              <pre data-export-preview-body></pre>
              <p data-export-image-note hidden>Ten wycinek po publikacji będzie widoczny bez logowania.</p>
              <img data-export-image alt="Wycinek do publicznego zgłoszenia" hidden>
            </section>
            <button type="submit" data-export-retry hidden>Sprawdź ponownie</button>
          </form>
        </div>
        <div class="annotations-thread-actions" role="group" aria-label="Działania wątku">
          <button type="button" data-close-thread hidden>Zamknij dyskusję</button>
          <section class="annotations-export" data-export hidden aria-label="Publikacja na GitHubie">
            <button type="button" data-export-open hidden>Zgłoś na GitHub</button>
            <button type="button" data-export-check hidden>Sprawdź wynik na GitHubie</button>
            <a data-export-result hidden target="_blank" rel="noopener"></a>
            <button type="button" data-export-cancel hidden>Wróć do dyskusji</button>
            <button type="button" data-export-confirm hidden disabled>Potwierdź i opublikuj</button>
            <p data-export-status role="status"></p>
          </section>
        </div>
      </section>
      <form class="annotations-actions" method="dialog" data-library-actions>
        <button type="button" data-back-to-list hidden>Wróć do listy</button>
        <button type="submit">Zamknij</button>
      </form>
    </dialog>`;
  return ui;
}
