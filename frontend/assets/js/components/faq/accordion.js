export function formatMarkdown(text) {
  if (!text) return "";

  if (Array.isArray(text)) {
      text = text.join('\n');
  } else {
      text = String(text);
  }

  let html = text.replace(/\[([^\]]+)\]\s*\(\s*([^)]+?)\s*\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');

  html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');

  const lines = html.split(/(?:\r?\n|<br\s*\/?>)/i);

  let inList = false;
  let inParagraph = false;
  let result = [];

  for (let line of lines) {
      let trimmedLine = line.trim();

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

export function createAccordionItem(entry) {
  const wrapper = document.createElement('div');
  wrapper.className = 'acc-item';
  wrapper.dataset.questionId = entry.id;

  const button = document.createElement('button');
  button.id = `q-${entry.id}`;
  button.className = 'acc-btn';
  button.setAttribute('aria-expanded', 'false');
  button.setAttribute('aria-controls', `p-${entry.id}`);
  button.innerHTML = `
    <span>${entry.question}</span>
    <span class="chev" aria-hidden="true">▾</span>
  `;

  const panel = document.createElement('div');
  panel.className = 'acc-panel';
  panel.id = `p-${entry.id}`;
  panel.setAttribute('role', 'region');
  panel.setAttribute('aria-labelledby', button.id);

  const body = document.createElement('div');
  body.className = 'acc-body card-surface';
  body.innerHTML = formatMarkdown(entry.answer);
  panel.appendChild(body);

  setPanelAccessibilityState(panel, false);

  wrapper.append(button, panel);
  return { wrapper, button, panel };
}

export function createStaticAccordionBlock(entry) {
  const block = document.createElement('div');
  block.className = 'acc-body card-surface acc-static';
  block.dataset.questionId = entry.id;
  block.setAttribute('tabindex', '0');
  block.setAttribute('role', 'region');
  block.innerHTML = formatMarkdown(entry.answer);
  return block;
}

export function setPanelAccessibilityState(panel, isOpen) {
  if (!panel) return;

  panel.setAttribute('aria-hidden', String(!isOpen));
  panel.dataset.open = isOpen ? 'true' : 'false';

  const body = panel.querySelector('.acc-body');
  if (body) {
    body.setAttribute('tabindex', isOpen ? '0' : '-1');
  }
}
